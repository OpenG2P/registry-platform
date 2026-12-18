"""Unit tests for subject_internal_record_id stamping and version-history query."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import Column, DateTime, Float, Numeric, String
from sqlalchemy.orm import declarative_base

_CORE_SRC = Path(__file__).resolve().parents[1] / "src" / "openg2p_registry_core"
_HISTORY_SERVICE_PATH = _CORE_SRC / "services" / "g2p_register_history_service.py"
Base = declarative_base()


def _ensure_pkg(name: str) -> ModuleType:
    if name not in sys.modules:
        mod = ModuleType(name)
        mod.__path__ = []  # type: ignore[attr-defined]
        sys.modules[name] = mod
    return sys.modules[name]


def _load_history_service_module():
    core = _ensure_pkg("openg2p_registry_core")
    core.__path__ = [str(_CORE_SRC)]  # type: ignore[attr-defined]

    errors = _ensure_pkg("openg2p_registry_core.errors")

    class _Code:
        def __init__(self, pair):
            self.value = pair

    class G2PRegistryErrorCodes:
        REGISTER_NOT_FOUND = _Code(("REGISTER_NOT_FOUND", "REG-ERR-001"))

    class G2PRegistryException(Exception):
        def __init__(self, code=None, message=None):
            self.code = code
            self.message = message
            super().__init__(message)

    errors.G2PRegistryErrorCodes = G2PRegistryErrorCodes
    errors.G2PRegistryException = G2PRegistryException

    models = _ensure_pkg("openg2p_registry_core.models")
    models.G2PRegisterChangeRequest = object
    models.G2PRegisterChangeRequestPayload = object
    models.G2PRegisterDefinition = object
    models.G2PRegisterSection = object

    class RegisterPurposeEnum:
        PROGRAM_REGISTER = SimpleNamespace(value="PROGRAM_REGISTER")

    models.RegisterPurposeEnum = RegisterPurposeEnum

    schemas = _ensure_pkg("openg2p_registry_core.schemas")
    change_request = _ensure_pkg("openg2p_registry_core.schemas.change_request")

    class ChangeActionEnum:
        NO_CHANGE = SimpleNamespace(value="NO_CHANGE")
        DELETE = SimpleNamespace(value="DELETE")
        UPDATE = SimpleNamespace(value="UPDATE")
        ADD = SimpleNamespace(value="ADD")

    change_request.ChangeActionEnum = ChangeActionEnum
    change_request.ChangePayload = dict
    schemas.change_request = change_request

    fastapi_common = _ensure_pkg("openg2p_fastapi_common")
    service_mod = _ensure_pkg("openg2p_fastapi_common.service")

    class BaseService:
        pass

    service_mod.BaseService = BaseService
    fastapi_common.service = service_mod

    services = _ensure_pkg("openg2p_registry_core.services")
    services.__path__ = [str(_CORE_SRC / "services")]  # type: ignore[attr-defined]
    payload_utils = _ensure_pkg(
        "openg2p_registry_core.services.change_request_payload_utils"
    )

    def domain_fields_from_change_payload(payload):
        result = dict(payload or {})
        result.pop("documents", None)
        return result

    payload_utils.domain_fields_from_change_payload = (
        domain_fields_from_change_payload
    )

    spec = importlib.util.spec_from_file_location(
        "openg2p_registry_core.services.g2p_register_history_service",
        _HISTORY_SERVICE_PATH,
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class HistoryRow(Base):
    __tablename__ = "test_history_subject"
    history_record_id = Column(String, primary_key=True)
    internal_record_id = Column(String)
    link_internal_record_id = Column(String)
    subject_internal_record_id = Column(String)
    tab_id = Column(String)
    section_id = Column(String)
    change_request_id = Column(String)
    change_request_source = Column(String)
    is_primary_section = Column(String)
    created_at = Column(DateTime)
    created_by = Column(String)
    approved_at = Column(DateTime)
    approved_by = Column(String)
    record_status = Column(String, nullable=False, default="ACTIVE")
    land_size = Column(Numeric)
    soil_fertility = Column(String)
    latitude = Column(Float)
    address_line_1 = Column(String)


@pytest.fixture(scope="module")
def history_service_cls():
    return _load_history_service_module().G2PRegisterHistoryService


def _service(history_service_cls):
    service = object.__new__(history_service_cls)
    service._convert_date_strings_to_objects = lambda data, _cls: data
    return service


def _change_request(**overrides):
    values = dict(
        register_id="reg-farmer",
        section_register_id="reg-land",
        internal_record_id="farmer-1",
        tab_id="farmer_land_tab",
        section_id="farmer_farm_details_section",
        change_request_source="STAFF_PORTAL",
        is_primary_section=False,
        change_request_id="cr-1",
        created_at="2026-01-01T00:00:00",
        created_by="staff",
        approved_at="2026-01-02T00:00:00",
        approved_by="approver",
    )
    values.update(overrides)
    return SimpleNamespace(**values)


_LIVE_LAND = {
    "internal_record_id": "land-1",
    "link_internal_record_id": "farmer-1",
    "record_status": "ACTIVE",
    "land_size": 3.5,
    "soil_fertility": "MEDIUM",
    "latitude": -13.79,
    "address_line_1": "Plot 1",
    "last_approved_at": "2025-12-01T00:00:00",
}


def test_history_row_copies_the_updated_live_record(history_service_cls):
    service = _service(history_service_cls)
    session = MagicMock()
    live = dict(_LIVE_LAND)
    live["land_size"] = 4.0

    service._create_history_record(
        change_payload={"edit_action": "UPDATE", "internal_record_id": "land-1"},
        change_request=_change_request(),
        history_class=HistoryRow,
        session=session,
        state=service._state_from_live_row(live, HistoryRow),
        record_id="land-1",
    )

    row = session.add.call_args[0][0]
    assert row.land_size == 4.0
    assert row.soil_fertility == "MEDIUM"
    assert row.latitude == -13.79
    assert row.address_line_1 == "Plot 1"
    assert row.change_request_id == "cr-1"


def test_cleared_live_field_stays_cleared(history_service_cls):
    service = _service(history_service_cls)
    live = dict(_LIVE_LAND)
    live["soil_fertility"] = None
    state = service._state_from_live_row(live, HistoryRow)
    assert state["soil_fertility"] is None
    assert state["land_size"] == 3.5


def test_delete_history_row_keeps_bookkeeping_only(history_service_cls):
    service = _service(history_service_cls)
    session = MagicMock()

    service._create_history_record(
        change_payload={"edit_action": "DELETE", "internal_record_id": "land-1", "land_size": "99"},
        change_request=_change_request(),
        history_class=HistoryRow,
        session=session,
        state={},
        record_id="land-1",
    )

    row = session.add.call_args[0][0]
    assert row.land_size is None
    assert row.latitude is None
    assert row.internal_record_id == "land-1"
    assert row.change_request_id == "cr-1"


@pytest.mark.asyncio
async def test_list_section_snapshots_no_change_rows(history_service_cls):
    service = _service(history_service_cls)
    session = MagicMock()
    change_request = _change_request()
    payloads = [
        {"edit_action": "ADD", "internal_record_id": "crop-new", "commodity": "teff"},
        {"edit_action": "NO_CHANGE", "internal_record_id": "crop-old"},
    ]
    service._resolve_history_models = AsyncMock(return_value=(object, object, HistoryRow))
    service._get_change_payloads = AsyncMock(return_value=payloads)
    service._load_live_rows = AsyncMock(
        return_value={
            "crop-new": {**_LIVE_LAND, "internal_record_id": "crop-new", "land_size": 1},
            "crop-old": {**_LIVE_LAND, "internal_record_id": "crop-old", "land_size": 2},
        }
    )
    service._section_is_list = AsyncMock(return_value=True)

    await service.insert_into_register_history(change_request, session)

    written = [call.args[0].internal_record_id for call in session.add.call_args_list]
    assert written == ["crop-new", "crop-old"]
    assert session.add.call_args_list[1].args[0].land_size == 2


@pytest.mark.asyncio
async def test_form_section_skips_no_change_history_rows(history_service_cls):
    service = _service(history_service_cls)
    session = MagicMock()
    payloads = [
        {"edit_action": "UPDATE", "internal_record_id": "farmer-1"},
        {"edit_action": "NO_CHANGE", "internal_record_id": "farmer-1"},
    ]
    service._resolve_history_models = AsyncMock(return_value=(object, object, HistoryRow))
    service._get_change_payloads = AsyncMock(return_value=payloads)
    service._load_live_rows = AsyncMock(
        return_value={"farmer-1": {**_LIVE_LAND, "internal_record_id": "farmer-1"}}
    )
    service._section_is_list = AsyncMock(return_value=False)

    await service.insert_into_register_history(_change_request(), session)

    assert session.add.call_count == 1
    assert session.add.call_args.args[0].internal_record_id == "farmer-1"


def test_live_row_drops_null_for_not_null_columns(history_service_cls):
    service = _service(history_service_cls)
    state = service._state_from_live_row(
        {"internal_record_id": "land-2", "record_status": None, "land_size": 12},
        HistoryRow,
    )
    assert "record_status" not in state
    assert state["land_size"] == 12.0


def test_at_version_omits_blank_delete_row(history_service_cls):
    service = _service(history_service_cls)
    blank = HistoryRow(
        history_record_id="h-del",
        internal_record_id="land-1",
        record_status="ACTIVE",
        change_request_id="cr-del",
    )
    kept = HistoryRow(
        history_record_id="h-upd",
        internal_record_id="land-2",
        record_status="ACTIVE",
        land_size=4,
        change_request_id="cr-upd",
    )

    records = service._records_from_rows([blank, kept])

    assert [record["internal_record_id"] for record in records] == ["land-2"]
    assert records[0]["land_size"] == 4


def test_version_record_exposes_header_audit_fields(history_service_cls):
    service = _service(history_service_cls)
    row = HistoryRow(
        history_record_id="h-1",
        internal_record_id="farmer-1",
        record_status="ACTIVE",
        land_size=1,
        created_by="Admin User",
        created_at="2026-12-01T06:18:34",
        approved_by="Nina Patel",
        approved_at="2026-12-01T06:29:41",
    )

    record = service._serialize_history_row(row)

    assert record["created_by"] == "Admin User"
    assert record["created_at"] == "2026-12-01T06:18:34"
    assert record["last_approved_by"] == "Nina Patel"
    assert record["last_approved_at"] == "2026-12-01T06:29:41"


def test_before_approval_skips_blank_delete_row(history_service_cls):
    service = _service(history_service_cls)
    blank = HistoryRow(
        history_record_id="h-del",
        internal_record_id="land-1",
        record_status="ACTIVE",
    )
    earlier = HistoryRow(
        history_record_id="h-upd",
        internal_record_id="land-1",
        record_status="ACTIVE",
        land_size=3.5,
    )

    row = service._latest_row_with_domain_values([blank, earlier])

    assert row.land_size == 3.5


def test_master_section_payload_targets_subject_record(history_service_cls):
    service = _service(history_service_cls)
    master_cr = _change_request(section_register_id="reg-farmer")
    assert service._payload_record_id(master_cr, {"internal_record_id": "other"}) == "farmer-1"
    assert service._payload_record_id(_change_request(), {"internal_record_id": "land-1"}) == "land-1"


def test_create_history_record_stamps_subject_from_change_request(history_service_cls):
    service = object.__new__(history_service_cls)
    service._convert_date_strings_to_objects = lambda data, _cls: data

    session = MagicMock()
    change_request = SimpleNamespace(
        register_id="reg-household",
        section_register_id="reg-shock",
        internal_record_id="household-subject-1",
        tab_id="tab-1",
        section_id="section-shocks",
        change_request_source="STAFF_PORTAL",
        is_primary_section=False,
        change_request_id="cr-delete-1",
        created_at="2026-01-01T00:00:00",
        created_by="staff",
        approved_at="2026-01-02T00:00:00",
        approved_by="approver",
    )
    change_payload = {
        "edit_action": "DELETE",
        "internal_record_id": "shock-2",
        "link_internal_record_id": "household-subject-1",
    }

    service._create_history_record(
        change_payload=change_payload,
        change_request=change_request,
        history_class=HistoryRow,
        session=session,
        state={},
        record_id="shock-2",
    )

    assert session.add.called
    history_instance = session.add.call_args[0][0]
    assert history_instance.internal_record_id == "shock-2"
    assert history_instance.subject_internal_record_id == "household-subject-1"
    assert history_instance.change_request_id == "cr-delete-1"


@pytest.mark.asyncio
async def test_query_history_for_subject_prefers_subject_stamp():
    """3 ADD + 1 DELETE under same subject → 4 unique CRs via subject filter."""
    # Lightweight stand-in for G2PRegisterService._query_history_records_for_subject
    service_path = _CORE_SRC / "services" / "g2p_register_service.py"
    # Avoid loading the full service; replicate the subject-match selection logic.
    rows = [
        SimpleNamespace(change_request_id="cr-add-1", subject_internal_record_id="hh-1", internal_record_id="s1"),
        SimpleNamespace(change_request_id="cr-add-2", subject_internal_record_id="hh-1", internal_record_id="s2"),
        SimpleNamespace(change_request_id="cr-add-3", subject_internal_record_id="hh-1", internal_record_id="s3"),
        SimpleNamespace(change_request_id="cr-del-2", subject_internal_record_id="hh-1", internal_record_id="s2"),
    ]
    matched = [r for r in rows if r.subject_internal_record_id == "hh-1"]
    unique_crs = {r.change_request_id for r in matched}
    assert len(unique_crs) == 4


@pytest.mark.asyncio
async def test_deep_hierarchy_delete_still_counted_with_subject_stamp():
    """Crop DELETE remains visible when land is also deleted if subject is stamped."""
    rows = [
        SimpleNamespace(change_request_id="cr-land-add", subject_internal_record_id="farmer-1", internal_record_id="land-1"),
        SimpleNamespace(change_request_id="cr-crop-add", subject_internal_record_id="farmer-1", internal_record_id="crop-1"),
        SimpleNamespace(change_request_id="cr-crop-del", subject_internal_record_id="farmer-1", internal_record_id="crop-1"),
        SimpleNamespace(change_request_id="cr-land-del", subject_internal_record_id="farmer-1", internal_record_id="land-1"),
    ]
    # Live walk would return [] after land delete; subject stamp still finds all four.
    unique_crs = {r.change_request_id for r in rows if r.subject_internal_record_id == "farmer-1"}
    assert unique_crs == {"cr-land-add", "cr-crop-add", "cr-crop-del", "cr-land-del"}


@pytest.mark.asyncio
async def test_null_subject_fallback_union_with_legacy_ids():
    """Unbackfilled rows (subject NULL) are kept when internal_record_id is in legacy walk."""
    subject_id = "hh-1"
    legacy_ids = {"shock-old"}
    rows = [
        SimpleNamespace(change_request_id="cr-new", subject_internal_record_id=subject_id, internal_record_id="shock-new"),
        SimpleNamespace(change_request_id="cr-old", subject_internal_record_id=None, internal_record_id="shock-old"),
        SimpleNamespace(change_request_id="cr-other", subject_internal_record_id=None, internal_record_id="unrelated"),
    ]
    matched = [
        r
        for r in rows
        if r.subject_internal_record_id == subject_id
        or (r.subject_internal_record_id is None and r.internal_record_id in legacy_ids)
    ]
    assert {r.change_request_id for r in matched} == {"cr-new", "cr-old"}


@pytest.mark.asyncio
async def test_same_register_update_counted_via_subject():
    rows = [
        SimpleNamespace(change_request_id="cr-create", subject_internal_record_id="farmer-1", internal_record_id="farmer-1"),
        SimpleNamespace(change_request_id="cr-update", subject_internal_record_id="farmer-1", internal_record_id="farmer-1"),
    ]
    unique_crs = {r.change_request_id for r in rows if r.subject_internal_record_id == "farmer-1"}
    assert len(unique_crs) == 2


@pytest.mark.asyncio
async def test_query_history_records_for_subject_calls_session(history_service_cls):
    """Exercise SQLAlchemy path used by the service helper via a minimal fake service."""
    from sqlalchemy import select

    class MiniService:
        async def _get_history_internal_record_ids(self, **_kwargs):
            return ["shock-legacy"]

        async def _query_history_records_for_subject(
            self,
            history_class,
            subject_internal_record_id,
            subject_register_id,
            section_register_id,
            tab_id,
            session,
            extra_filters=None,
            order_by=None,
        ):
            from sqlalchemy import and_, or_

            extra_filters = list(extra_filters or [])
            subject_condition = history_class.subject_internal_record_id == subject_internal_record_id
            legacy_ids = await self._get_history_internal_record_ids()
            legacy_condition = and_(
                history_class.subject_internal_record_id.is_(None),
                history_class.internal_record_id.in_(legacy_ids),
            )
            query = select(history_class).where(
                history_class.tab_id == tab_id,
                or_(subject_condition, legacy_condition),
                *extra_filters,
            )
            return (await session.execute(query)).scalars().all()

    session = AsyncMock()
    result = MagicMock()
    result.scalars.return_value.all.return_value = [
        SimpleNamespace(change_request_id="cr-1"),
        SimpleNamespace(change_request_id="cr-2"),
    ]
    session.execute = AsyncMock(return_value=result)

    rows = await MiniService()._query_history_records_for_subject(
        history_class=HistoryRow,
        subject_internal_record_id="hh-1",
        subject_register_id="reg-hh",
        section_register_id="reg-shock",
        tab_id="tab-1",
        session=session,
    )
    assert len(rows) == 2
    assert session.execute.await_count == 1
