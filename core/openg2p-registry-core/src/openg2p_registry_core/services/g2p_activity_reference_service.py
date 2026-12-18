"""Reference checks for activity payloads, and display labels when reading them.

Each activity type declares ``reference_rules`` per payload field::

    {"crop":     {"kind": "ATTRIBUTE", "attribute": "CROP_COMMODITY", "mode": "STRICT"},
     "woreda":   {"kind": "GEO", "mode": "STRICT"},
     "cluster_id": {"kind": "LOCAL_RECORD", "register": "Cluster", "match": "functional_record_id"},
     "plot_id":  {"kind": "EXTERNAL", "system": "land-registry.parcel", "mode": "LENIENT",
                  "pattern": "^[A-Z0-9-]+$", "temporary_prefix": "TMP-", "lookup": false}}

An EXTERNAL rule with ``"lookup": false`` checks the format only and never asks
the other system (status FORMAT_CHECKED, no warning).

Two options apply to LOCAL_RECORD rules, for an activity register that sits in
the same registry as the records it is about (e.g. crop seasons inside a
registry that also holds the plots):

* ``"subject": true`` — the referenced record is the activity's subject; the
  platform fills the subject fields, including the record's ancestors, so the
  record's profile (and its parents' profiles) list the activity;
* ``"belongs_to": "<field>"`` — the referenced record must be a child of the
  record in ``<field>`` (e.g. the plot must belong to the person). STRICT
  rejects a mismatch, LENIENT warns.

Modes: STRICT rejects an unresolved value, LENIENT accepts it with a warning,
NONE skips the check. A value starting with ``temporary_prefix`` is an ID
created offline; it is recorded, replaced by its resolution once one exists,
and never rejected.

Text values of the fields with a rule are trimmed of leading and trailing
spaces before the check, and kept trimmed in the payload: an ID pasted with a
stray space resolves, and is stored, as the ID itself.
"""

import importlib
import logging
import re
import time
import uuid
from datetime import datetime
from typing import Any, Awaitable, Callable, Optional

from openg2p_fastapi_common.service import BaseService
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import async_sessionmaker

from ..config import Settings
from ..engine import get_engines
from ..errors import G2PRegistryErrorCodes, G2PRegistryException
from ..helpers.master_data_client import (
    MasterDataError,
    MasterDataNotFound,
    get_master_data_client,
    master_data_read_mode,
)
from ..models import (
    G2PActivityTemporaryReference,
    G2PRegisterDefinition,
    ReferenceKindEnum,
    ReferenceValidationModeEnum,
)
from .g2p_activity_domain_service import G2PActivityDomainService

_config = Settings.get_config(strict=False)
_logger = logging.getLogger("g2p-activity-reference-service")

RESOLVED = "RESOLVED"
UNRESOLVED = "UNRESOLVED"
UNVERIFIED = "UNVERIFIED"  # the other system could not be asked
FORMAT_CHECKED = "FORMAT_CHECKED"  # "lookup": false — only the format was checked
TEMPORARY = "TEMPORARY"
SKIPPED = "SKIPPED"


def _trimmed(value):
    """A text value, or each text item of a list, without leading and trailing spaces."""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        return [item.strip() if isinstance(item, str) else item for item in value]
    return value


class _TtlCache:
    def __init__(self, ttl_seconds: int):
        self._ttl = ttl_seconds
        self._values: dict[Any, tuple[float, Any]] = {}

    def get(self, key):
        hit = self._values.get(key)
        if hit and hit[0] > time.monotonic():
            return hit[1]
        return None

    def put(self, key, value):
        self._values[key] = (time.monotonic() + self._ttl, value)
        return value


class CatalogueVersions:
    """Which catalogue versions an activity's references were checked against.

    Filled while an activity is written and stored on it as ``catalogue_versions``:
    ``{"lists": {"CROP": 4}, "geo": 3}`` — so a code can later be resolved
    exactly as it was meant (the list at that version), and a unit mapped to
    today's geography through MDS's crosswalk, which needs the from-version.
    Only known when reading through the catalogue API (``master_data_read_mode
    = "api"``); in ``db`` mode nothing is recorded.
    """

    def __init__(self):
        self.lists: dict[str, int] = {}
        self.geo_version: Optional[int] = None

    def list(self, list_code: str, version_no: Optional[int]) -> None:
        if list_code and version_no is not None:
            self.lists[list_code] = int(version_no)

    def geo(self, version_no: Optional[int]) -> None:
        if version_no is not None:
            self.geo_version = int(version_no)

    def as_json(self) -> Optional[dict]:
        if not self.lists and self.geo_version is None:
            return None
        return {"lists": dict(sorted(self.lists.items())), "geo": self.geo_version}


class G2PActivityReferenceService(BaseService):
    def __init__(self, name="", geo_lookup: Optional[Callable[[str], Awaitable[Optional[dict]]]] = None):
        super().__init__(name)
        self._geo_lookup = geo_lookup
        self._cache = _TtlCache(int(_config.activity_reference_cache_seconds))

    # ------------------------------------------------------------------ write

    async def check_references(
        self,
        session,
        register_id: str,
        activity_type_row,
        payload: dict[str, Any],
        domain_service: G2PActivityDomainService,
        versions: Optional[CatalogueVersions] = None,
    ) -> tuple[dict[str, Any], dict[str, dict], list[str]]:
        """Check every rule; return (payload with temporary IDs resolved, checks, warnings).

        Raises ACTIVITY_REFERENCE_UNRESOLVED for an unresolved STRICT reference.
        ``versions``, when given, records the list and geography versions the
        ATTRIBUTE and GEO references were checked against.
        """
        rules: dict = activity_type_row.reference_rules or {}
        checks: dict[str, dict] = {}
        warnings: list[str] = []
        payload = dict(payload)

        for field, rule in rules.items():
            if "." in field:
                # A rule on rows of a list, e.g. "fertilizers.fertilizer_type".
                warnings += await self._check_rows(
                    session, register_id, field, rule, payload, checks, domain_service, versions
                )
                continue
            if field in payload:
                payload[field] = _trimmed(payload[field])
            if field not in payload or payload[field] in (None, "", []):
                continue
            mode = str(rule.get("mode") or ReferenceValidationModeEnum.STRICT.value).upper()
            kind = str(rule.get("kind") or "").upper()
            if mode == ReferenceValidationModeEnum.NONE.value:
                checks[field] = {"kind": kind, "mode": mode, "status": SKIPPED}
                continue

            values = payload[field] if isinstance(payload[field], list) else [payload[field]]
            resolved_values = []
            statuses = []
            messages = []
            for value in values:
                value, status, message = await self._check_one(
                    session, register_id, field, rule, kind, str(value), domain_service, versions
                )
                resolved_values.append(value)
                statuses.append(status)
                if message:
                    messages.append(message)
            payload[field] = resolved_values if isinstance(payload[field], list) else resolved_values[0]

            overall = self._worst(statuses)
            checks[field] = {"kind": kind, "mode": mode, "status": overall}
            if messages:
                checks[field]["message"] = "; ".join(messages)

            if overall in (UNRESOLVED, UNVERIFIED):
                text = f"{field}: {checks[field].get('message') or overall.lower()}"
                if mode == ReferenceValidationModeEnum.STRICT.value:
                    raise G2PRegistryException(
                        code=G2PRegistryErrorCodes.ACTIVITY_REFERENCE_UNRESOLVED.value[1],
                        message=text,
                    )
                warnings.append(text)
            elif overall == TEMPORARY:
                warnings.append(f"{field}: temporary identifier awaiting resolution")

        warnings += await self._check_ownership(session, rules, payload, checks)
        return payload, checks, warnings

    async def _check_ownership(self, session, rules: dict, payload: dict, checks: dict) -> list[str]:
        """``belongs_to``: a referenced record must be a child of another referenced record."""
        warnings = []
        for field, rule in rules.items():
            parent_field = rule.get("belongs_to")
            if not parent_field or str(rule.get("kind") or "").upper() != ReferenceKindEnum.LOCAL_RECORD.value:
                continue
            if checks.get(field, {}).get("status") != RESOLVED or checks.get(parent_field, {}).get("status") != RESOLVED:
                continue
            child = await self._local_record(session, rule, str(payload[field]))
            parent = await self._local_record(session, rules.get(parent_field) or {}, str(payload[parent_field]))
            if child is None or parent is None:
                continue
            if getattr(child, "link_internal_record_id", None) == parent.internal_record_id:
                continue
            text = f"{field}: '{payload[field]}' does not belong to {parent_field} '{payload[parent_field]}'"
            checks[field]["status"] = UNRESOLVED
            checks[field]["message"] = text
            mode = str(rule.get("mode") or ReferenceValidationModeEnum.STRICT.value).upper()
            if mode == ReferenceValidationModeEnum.STRICT.value:
                raise G2PRegistryException(
                    code=G2PRegistryErrorCodes.ACTIVITY_REFERENCE_UNRESOLVED.value[1], message=text
                )
            warnings.append(text)
        return warnings

    async def subject_from_rules(self, session, activity_type_row, payload: dict) -> Optional[dict]:
        """The subject named by a LOCAL_RECORD rule marked ``"subject": true``, if the payload has one."""
        for field, rule in (activity_type_row.reference_rules or {}).items():
            if not rule.get("subject") or str(rule.get("kind") or "").upper() != ReferenceKindEnum.LOCAL_RECORD.value:
                continue
            value = payload.get(field)
            if value in (None, ""):
                continue
            record = await self._local_record(session, rule, str(value))
            if record is None:
                continue
            return {
                "subject_type": ReferenceKindEnum.LOCAL_RECORD.value,
                "subject_id": str(value),
                "subject_internal_record_id": record.internal_record_id,
                "subject_register_mnemonic": rule.get("register"),
            }
        return None

    async def ancestor_record_ids(self, session, register_mnemonic: Optional[str], internal_record_id: str) -> list:
        """The internal_record_ids of a record's parents, nearest first (a plot's owner, and so on)."""
        if not register_mnemonic or not internal_record_id:
            return []
        try:
            models = importlib.import_module("openg2p_registry_extensions.register_domain.models")
        except ModuleNotFoundError:
            return []
        ancestors: list[str] = []
        mnemonic, record_id = register_mnemonic, internal_record_id
        for _ in range(10):  # registers nest a few levels at most; never loop on bad data
            definition = (
                await session.execute(
                    select(G2PRegisterDefinition).where(G2PRegisterDefinition.register_mnemonic == mnemonic)
                )
            ).scalar()
            model = getattr(models, f"G2PRegister{mnemonic}", None)
            if definition is None or model is None or not definition.master_register_id:
                break
            record = (
                await session.execute(select(model).where(model.internal_record_id == record_id).limit(1))
            ).scalar()
            parent_id = getattr(record, "link_internal_record_id", None) if record is not None else None
            parent = await session.get(G2PRegisterDefinition, definition.master_register_id)
            if not parent_id or parent is None or parent_id in ancestors:
                break
            ancestors.append(parent_id)
            mnemonic, record_id = parent.register_mnemonic, parent_id
        return ancestors

    async def _check_rows(
        self, session, register_id, field, rule, payload, checks, domain_service, versions=None
    ) -> list[str]:
        list_field, key = field.split(".", 1)
        rows = payload.get(list_field)
        if not isinstance(rows, list):
            return []
        # Copies, so the caller's rows are not changed; the trimmed values go into the returned payload.
        rows = [{**row, key: _trimmed(row[key])} if isinstance(row, dict) and key in row else row for row in rows]
        payload[list_field] = rows
        mode = str(rule.get("mode") or ReferenceValidationModeEnum.STRICT.value).upper()
        kind = str(rule.get("kind") or "").upper()
        if mode == ReferenceValidationModeEnum.NONE.value:
            return []
        statuses, messages = [], []
        for row in rows:
            if isinstance(row, dict) and row.get(key) not in (None, ""):
                _, status, message = await self._check_one(
                    session, register_id, field, rule, kind, str(row[key]), domain_service, versions
                )
                statuses.append(status)
                if message:
                    messages.append(message)
        if not statuses:
            return []
        overall = self._worst(statuses)
        checks[field] = {"kind": kind, "mode": mode, "status": overall}
        if messages:
            checks[field]["message"] = "; ".join(messages)
        if overall in (UNRESOLVED, UNVERIFIED):
            text = f"{field}: {checks[field].get('message') or overall.lower()}"
            if mode == ReferenceValidationModeEnum.STRICT.value:
                raise G2PRegistryException(
                    code=G2PRegistryErrorCodes.ACTIVITY_REFERENCE_UNRESOLVED.value[1], message=text
                )
            return [text]
        return []

    @staticmethod
    def _worst(statuses: list[str]) -> str:
        for status in (UNRESOLVED, UNVERIFIED, TEMPORARY, SKIPPED, FORMAT_CHECKED):
            if status in statuses:
                return status
        return RESOLVED

    async def _check_one(self, session, register_id, field, rule, kind, value, domain_service, versions=None):
        prefix = rule.get("temporary_prefix")
        if prefix and value.startswith(prefix):
            resolved = await self._temporary(session, register_id, field, value)
            if resolved is None:
                return value, TEMPORARY, None
            value = resolved

        if kind == ReferenceKindEnum.ATTRIBUTE.value:
            found = await self._attribute_value_exists(session, rule.get("attribute"), value, versions)
            if found is None:
                return value, UNVERIFIED, f"'{value}' could not be checked: Master Data is unavailable"
            return value, (RESOLVED if found else UNRESOLVED), (None if found else f"'{value}' is not a known code")

        if kind == ReferenceKindEnum.GEO.value:
            try:
                hierarchy = await self._geo(value, versions=versions)
            except Exception as error:  # Master Data is down: unverified, not unknown
                _logger.warning("Geo lookup failed for %s=%s: %s", field, value, error)
                return value, UNVERIFIED, f"'{value}' could not be checked: Master Data is unavailable"
            if hierarchy is None:
                return value, UNRESOLVED, f"'{value}' is not a known location"
            level = rule.get("level")
            if level and (hierarchy.get("hierarchy") or [{}])[-1].get("level_mnemonic") != level:
                return value, UNRESOLVED, f"'{value}' is not a {level}"
            return value, RESOLVED, None

        if kind == ReferenceKindEnum.LOCAL_RECORD.value:
            record = await self._local_record(session, rule, value)
            return value, (RESOLVED if record is not None else UNRESOLVED), (
                None if record is not None else f"no {rule.get('register')} record '{value}'"
            )

        if kind == ReferenceKindEnum.EXTERNAL.value:
            pattern = rule.get("pattern")
            if pattern and not re.match(pattern, value):
                return value, UNRESOLVED, f"'{value}' does not match the expected format"
            if rule.get("lookup") is False:
                return value, FORMAT_CHECKED, None
            try:
                result = await domain_service.resolve_external_reference(rule, value)
            except Exception as error:  # the other system is down: never block on it
                _logger.warning("External reference lookup failed for %s=%s: %s", field, value, error)
                result = None
            if result is None:
                return value, UNVERIFIED, f"'{value}' could not be verified with {rule.get('system', 'the source')}"
            return value, (RESOLVED if result.get("found") else UNRESOLVED), (
                None if result.get("found") else f"'{value}' not found in {rule.get('system', 'the source')}"
            )

        return value, SKIPPED, None

    async def _attribute_value_exists(
        self, session, attribute_code: Optional[str], value: str, versions: Optional[CatalogueVersions] = None
    ) -> Optional[bool]:
        """Is ``value`` an ACTIVE code of the list's version in effect? (New data: retired codes are not.)

        None when Master Data cannot answer: the code is unverified, not unknown.
        """
        if not attribute_code:
            return False
        if master_data_read_mode() == "api":
            try:
                snapshot = await get_master_data_client().list_values(attribute_code)
            except MasterDataNotFound:  # no such list (or none published): not a known code
                return False
            except Exception as error:  # unreachable, timed out or failed, with nothing cached
                _logger.warning("Code list %s could not be read: %s", attribute_code, error)
                return None
            if versions is not None:
                versions.list(attribute_code, snapshot.version_no)
            return value in snapshot.codes()
        return value in await self._attribute_labels(session, attribute_code)

    async def _attribute_labels(
        self, session, attribute_code: str, *, version: Optional[int] = None
    ) -> dict[str, str]:
        """Labels of a list's codes, for showing data.

        ``api`` mode: the list at ``version`` (the one the activity recorded) or
        the version in effect, retired values included so an old code still
        shows its label. ``db`` mode: MDS's current-state tables (active values).
        """
        if master_data_read_mode() == "api":
            client = get_master_data_client()
            try:
                snapshot = await client.list_values(attribute_code, version=version, include_retired=True)
            except MasterDataNotFound:
                if version is None:
                    return {}
                snapshot = await client.list_values(attribute_code, include_retired=True)
            return snapshot.labels()
        cached = self._cache.get(("attr", attribute_code))
        if cached is not None:
            return cached
        # Code lists live in Master Data, not in this registry's database — the
        # registry no longer keeps a copy. Read them there, the way
        # G2PAttributeValueValidator does; `session` is the registry's and is
        # not used for this.
        master_data_engine = get_engines().get("db_engine_master_data")
        if master_data_engine is None:
            raise RuntimeError("Master Data database engine is not configured")
        async with async_sessionmaker(master_data_engine, expire_on_commit=False)() as md_session:
            rows = (
                await md_session.execute(
                    text(
                        "SELECT v.value_code, v.value_display "
                        "FROM g2p_attribute_values v "
                        "JOIN g2p_attributes a ON a.attribute_id = v.attribute_id "
                        "WHERE a.attribute_code = :attribute_code"
                    ),
                    {"attribute_code": attribute_code},
                )
            ).all()
        return self._cache.put(("attr", attribute_code), {row[0]: row[1] for row in rows})

    async def _geo(
        self,
        value: str,
        *,
        versions: Optional[CatalogueVersions] = None,
        for_display: bool = False,
        version: Optional[int] = None,
    ) -> Optional[dict]:
        """The value's hierarchy (top level first), or None if it is not a known location.

        Checking new data (the default) needs a unit in use; showing data
        (``for_display``) also finds a retired unit, at the recorded ``version``.
        """
        if self._geo_lookup is not None:
            return await self._geo_from_lookup(value)
        if master_data_read_mode() == "db":
            return await self._geo_from_lookup(value)
        from .g2p_activity_geo_service import G2PActivityGeoService

        service = G2PActivityGeoService.get_component() or G2PActivityGeoService()
        dims, version_no = await service.located(value, include_retired=for_display, version=version)
        if dims is None and for_display and version is not None:
            dims, version_no = await service.located(value, include_retired=True)
        if dims is None:
            return None
        if versions is not None:
            versions.geo(version_no)
        return _hierarchy_of(dims)

    async def _geo_from_lookup(self, value: str) -> Optional[dict]:
        cached = self._cache.get(("geo", value))
        if cached is not None:
            return cached
        lookup = self._geo_lookup or _hierarchy_from_master_data
        try:
            hierarchy = await lookup(value)
        except Exception as error:
            _logger.warning("Geo lookup failed for %s: %s", value, error)
            return None
        if hierarchy is not None:
            self._cache.put(("geo", value), hierarchy)
        return hierarchy

    async def _local_record(self, session, rule: dict, value: str):
        register = rule.get("register")
        if not register:
            return None
        models = importlib.import_module("openg2p_registry_extensions.register_domain.models")
        model = getattr(models, f"G2PRegister{register}", None)
        if model is None:
            return None
        column = getattr(model, rule.get("match") or "functional_record_id", None)
        if column is None:
            return None
        return (await session.execute(select(model).where(column == value).limit(1))).scalar()

    async def _temporary(self, session, register_id: str, field: str, temporary_id: str) -> Optional[str]:
        row = (
            await session.execute(
                select(G2PActivityTemporaryReference).where(
                    G2PActivityTemporaryReference.register_id == register_id,
                    G2PActivityTemporaryReference.reference_field == field,
                    G2PActivityTemporaryReference.temporary_id == temporary_id,
                )
            )
        ).scalar()
        if row is None:
            # Two syncs may bring the same new temporary ID at once: the later one keeps the first's row.
            await session.execute(
                insert(G2PActivityTemporaryReference)
                .values(
                    temporary_reference_id=str(uuid.uuid4()), register_id=register_id, reference_field=field,
                    temporary_id=temporary_id, first_seen_at=datetime.utcnow(),
                )
                .on_conflict_do_nothing(constraint="uq_activity_temporary_reference")
            )
            return None
        return row.resolved_id

    # ------------------------------------------------------------------- read

    async def display_labels(
        self,
        session,
        activity_type_row,
        payload: dict[str, Any],
        domain_service: G2PActivityDomainService,
        catalogue_versions: Optional[dict] = None,
    ) -> dict[str, Any]:
        """Labels for referenced values, resolved now (never stored on the activity).

        With the activity's ``catalogue_versions``, codes are resolved at the
        versions they were checked against — a code retired since still shows.
        """
        labels: dict[str, Any] = {}
        recorded = catalogue_versions if isinstance(catalogue_versions, dict) else {}
        for field, rule in (activity_type_row.reference_rules or {}).items():
            value = payload.get(field)
            if value in (None, "", []):
                continue
            kind = str(rule.get("kind") or "").upper()
            values = value if isinstance(value, list) else [value]
            resolved = [
                await self._label(session, kind, rule, field, str(v), domain_service, recorded) for v in values
            ]
            if any(label is not None for label in resolved):
                labels[field] = resolved if isinstance(value, list) else resolved[0]
        return labels

    async def _label(self, session, kind, rule, field, value, domain_service, recorded=None) -> Optional[str]:
        recorded = recorded or {}
        if kind == ReferenceKindEnum.ATTRIBUTE.value and rule.get("attribute"):
            version = (recorded.get("lists") or {}).get(rule["attribute"])
            try:
                return (await self._attribute_labels(session, rule["attribute"], version=version)).get(value)
            except MasterDataError as error:  # a label is not worth failing a read for
                _logger.warning("Label lookup for %s=%s failed: %s", field, value, error)
                return None
        if kind == ReferenceKindEnum.GEO.value:
            hierarchy = await self._geo(value, for_display=True, version=recorded.get("geo"))
            if hierarchy and hierarchy.get("hierarchy"):
                return hierarchy["hierarchy"][-1].get("level_value_mnemonic")
            return None
        if kind == ReferenceKindEnum.LOCAL_RECORD.value:
            record = await self._local_record(session, rule, value)
            return getattr(record, "record_name", None) if record is not None else None
        return domain_service.reference_display(field, value)


async def _hierarchy_from_master_data(value: str) -> Optional[dict]:
    """The value's chain from Master Data, top level first, in the hierarchy service's shape.

    Read directly (not through G2PGeoHierarchyService, whose response cache needs
    the web app's cache backend), so it works the same in APIs, workers and tests.
    """
    from .g2p_activity_geo_service import G2PActivityGeoService

    service = G2PActivityGeoService.get_component() or G2PActivityGeoService()
    dims = await service.dimensions(value)
    if not dims:
        return None
    return _hierarchy_of(dims)


def _hierarchy_of(dims: dict) -> dict:
    return {
        "hierarchy": [
            {"level_mnemonic": level, "level_value_mnemonic": entry["name"], "level_value_id": entry["code"]}
            for level, entry in dims.items()
        ]
    }
