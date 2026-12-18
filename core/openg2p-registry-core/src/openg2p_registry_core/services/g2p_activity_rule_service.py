"""Configured rules for activities: payload schema, dates, period locks, sequence, uniqueness."""

import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional, Sequence

from jsonschema import Draft202012Validator, FormatChecker
from openg2p_fastapi_common.service import BaseService
from sqlalchemy import and_, or_, select

from ..errors import G2PRegistryErrorCodes, G2PRegistryException
from ..models import ActivityVerificationStatusEnum, G2PActivityPeriodLock

_logger = logging.getLogger("g2p-activity-rule-service")

BLOCK = "BLOCK"
# A prior activity counts as verified when it was verified or needs no verification.
_TRUSTED = {ActivityVerificationStatusEnum.VERIFIED.value, ActivityVerificationStatusEnum.NOT_REQUIRED.value}
# A uniqueness field that is not in the payload: the day the activity happened (UTC).
OCCURRED_ON = "occurred_on"


def _raise(code: G2PRegistryErrorCodes, message: str):
    raise G2PRegistryException(code=code.value[1], message=message)


class G2PActivityRuleService(BaseService):
    # ----------------------------------------------------------------- schema

    @staticmethod
    def validate_payload(payload_schema: Optional[dict], payload: dict[str, Any]) -> None:
        if not payload_schema:
            return
        validator = Draft202012Validator(payload_schema, format_checker=FormatChecker())
        errors = sorted(validator.iter_errors(payload), key=lambda error: list(error.absolute_path))
        if errors:
            details = "; ".join(
                f"{'.'.join(str(part) for part in error.absolute_path) or 'payload'}: {error.message}"
                for error in errors[:10]
            )
            _raise(G2PRegistryErrorCodes.ACTIVITY_PAYLOAD_INVALID, details)

    # ------------------------------------------------------------------ dates

    @staticmethod
    def check_dates(activity_type_row, occurred_at: datetime, now: datetime) -> None:
        if occurred_at > now + timedelta(minutes=5) and not activity_type_row.allow_future_dated:
            _raise(G2PRegistryErrorCodes.ACTIVITY_FUTURE_DATED, "occurred_at is in the future")
        max_days = activity_type_row.max_backdate_days
        if max_days is not None and occurred_at < now - timedelta(days=max_days):
            _raise(
                G2PRegistryErrorCodes.ACTIVITY_BACKDATED_TOO_FAR,
                f"{activity_type_row.activity_type} may be recorded at most {max_days} days after it happened",
            )

    @staticmethod
    async def check_period_lock(session, register_id: str, activity_type: str, occurred_at: datetime) -> None:
        day = occurred_at.date()
        lock = (
            await session.execute(
                select(G2PActivityPeriodLock).where(
                    G2PActivityPeriodLock.register_id == register_id,
                    G2PActivityPeriodLock.is_active.is_(True),
                    G2PActivityPeriodLock.period_start <= day,
                    G2PActivityPeriodLock.period_end >= day,
                    or_(
                        G2PActivityPeriodLock.activity_type.is_(None),
                        G2PActivityPeriodLock.activity_type == activity_type,
                    ),
                )
            )
        ).scalar()
        if lock is not None:
            _raise(
                G2PRegistryErrorCodes.ACTIVITY_PERIOD_LOCKED,
                f"Period {lock.period_start} – {lock.period_end} is closed"
                + (f": {lock.reason}" if lock.reason else ""),
            )

    # ---------------------------------------------------------- context rules

    @staticmethod
    def check_context_rules(
        activity_type_row,
        payload: dict[str, Any],
        context_activities: list,
        occurred_at: datetime,
        rejected_activities: Sequence = (),
        type_names: Optional[dict[str, str]] = None,
        context_type: Optional[str] = None,
    ) -> list[str]:
        """Rules against the context's current (ACTIVE, not rejected) activities. Returns warnings.

        ``rejected_activities`` are the context's ACTIVE but rejected activities
        of this type: a once-only type cannot be recorded again while one is
        waiting to be corrected or voided. ``type_names`` (activity type →
        display name) and ``context_type`` only word the messages.
        """
        names = type_names or {}

        def name(activity_type: str) -> str:
            return names.get(activity_type) or activity_type

        here = f"this {context_type.replace('_', ' ').lower()}" if context_type else "this context"
        this_type = name(activity_type_row.activity_type)
        warnings: list[str] = []
        same_type = [a for a in context_activities if a.activity_type == activity_type_row.activity_type]

        if not activity_type_row.is_repeatable and same_type:
            _raise(
                G2PRegistryErrorCodes.ACTIVITY_NOT_REPEATABLE,
                f"{this_type} is already recorded for {here} (activity {same_type[0].activity_id}): "
                "correct that activity to change it",
            )
        if not activity_type_row.is_repeatable and rejected_activities:
            _raise(
                G2PRegistryErrorCodes.ACTIVITY_NOT_REPEATABLE,
                f"{this_type} was rejected for {here} (activity {rejected_activities[0].activity_id}): "
                "correct it or void it before recording it again",
            )

        fields = activity_type_row.uniqueness_fields or []
        if fields:
            _require_reserved_day_field(activity_type_row, fields)
            key = _uniqueness_key(fields, payload, occurred_at)
            for existing in same_type:
                if _uniqueness_key(fields, existing.payload or {}, existing.occurred_at) == key:
                    _raise(
                        G2PRegistryErrorCodes.ACTIVITY_DUPLICATE,
                        f"{this_type} with the same {_field_labels(activity_type_row, fields)} is already "
                        f"recorded for {here} (activity {existing.activity_id}): correct that activity to change it",
                    )

        prior = activity_type_row.requires_prior_types or []
        if prior:
            earlier = [a for a in context_activities if a.occurred_at <= occurred_at]
            present = {a.activity_type for a in earlier}
            verified = {a.activity_type for a in earlier if a.verification_status in _TRUSTED}
            missing = [t for t in prior if t not in present]
            unverified = [t for t in prior if t in present and t not in verified]
            message = None
            if missing:
                message = f"{this_type} recorded before {', '.join(name(t) for t in missing)} for {here}"
            elif unverified and activity_type_row.requires_verified_prior:
                message = (
                    f"{this_type} needs {', '.join(name(t) for t in unverified)} to be verified first"
                )
            if message:
                if (activity_type_row.sequence_enforcement or "").upper() == BLOCK:
                    _raise(G2PRegistryErrorCodes.ACTIVITY_OUT_OF_SEQUENCE, message)
                warnings.append(message)
            elif unverified:
                warnings.append(f"{', '.join(name(t) for t in unverified)} is awaiting verification")
        return warnings

    # --------------------------------------------------------------- due work

    @staticmethod
    def due_window(due_rule: Optional[dict], after_occurred_at: datetime) -> Optional[tuple[datetime, Optional[datetime]]]:
        if not due_rule or not due_rule.get("after_type"):
            return None
        due_from = after_occurred_at + timedelta(days=int(due_rule.get("min_days") or 0))
        max_days = due_rule.get("max_days")
        due_by = after_occurred_at + timedelta(days=int(max_days)) if max_days is not None else None
        return due_from, due_by

    @staticmethod
    def due_status(due_from: datetime, due_by: Optional[datetime], now: datetime) -> str:
        if due_by is not None and now > due_by:
            return "OVERDUE"
        if now >= due_from:
            return "DUE"
        return "NOT_YET_DUE"


def _normalise(value):
    if isinstance(value, str):
        return value.strip().lower()
    if isinstance(value, list):
        return tuple(sorted(_normalise(v) for v in value))
    return value


def _day(value: Optional[datetime]) -> Optional[date]:
    if value is None:
        return None
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc)
    return value.date()


def _require_reserved_day_field(activity_type_row, fields: list) -> None:
    """``occurred_on`` in uniqueness fields is the activity's day; a payload field of that name would be ignored."""
    properties = (activity_type_row.payload_schema or {}).get("properties") or {}
    if OCCURRED_ON in fields and OCCURRED_ON in properties:
        _raise(
            G2PRegistryErrorCodes.ACTIVITY_REGISTER_CONFIG_INVALID,
            f"Activity type {activity_type_row.activity_type}: the uniqueness field {OCCURRED_ON} is the day the "
            f"activity happened, but its payload schema also has a field {OCCURRED_ON}: rename that field",
        )


def _uniqueness_key(fields: list, payload: dict[str, Any], occurred_at: Optional[datetime]) -> tuple:
    """The values two activities of a type may not share: payload fields, and the day for ``occurred_on``."""
    return tuple(_day(occurred_at) if field == OCCURRED_ON else _normalise(payload.get(field)) for field in fields)


def _field_labels(activity_type_row, fields: list) -> str:
    """Word the uniqueness fields for a message: payload schema titles, "date" for ``occurred_on``."""
    properties = (activity_type_row.payload_schema or {}).get("properties") or {}
    labels = []
    for field in fields:
        title = "date" if field == OCCURRED_ON else (properties.get(field) or {}).get("title") or field
        labels.append(title[:1].lower() + title[1:])
    return labels[0] if len(labels) == 1 else f"{', '.join(labels[:-1])} and {labels[-1]}"


# Kept for callers that combine SQL-side filters with Python-side rules.
def active_filter(model):
    from ..models import ActivityStatusEnum, ActivityVerificationStatusEnum

    return and_(
        model.status == ActivityStatusEnum.ACTIVE.value,
        model.verification_status != ActivityVerificationStatusEnum.REJECTED.value,
    )
