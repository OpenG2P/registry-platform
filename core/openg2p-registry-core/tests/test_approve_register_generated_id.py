"""G2P-6043: approving a change request keeps an ID the platform generated.

The ID worker sets functional_record_id shortly after a record is approved. A change
request raised before then holds the record's TEMP- placeholder; approving it must not
write the placeholder over the real ID. Where IDs are typed, the request still sets it.

Drives the real approve_register (and the methods it calls) loaded from the service
source, like test_update_existing_record.py, so the test does not need the full runtime.
"""
from __future__ import annotations

import ast
import asyncio
import textwrap
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import Date as SQLDate

_SRC = Path(__file__).resolve().parents[1] / "src" / "openg2p_registry_core"
_SERVICE_PATH = _SRC / "services" / "g2p_register_change_request_service.py"
_ENUM_PATH = _SRC / "models" / "enum.py"

_METHODS = {
    "approve_register",
    "_check_functional_record_id_generation_required",
    "_update_existing_record",
    "_normalize_model_value",
    "_set_if_column",
}
_COLUMNS = (
    "internal_record_id",
    "functional_record_id",
    "record_name",
    "link_internal_record_id",
    "last_approved_at",
    "last_approved_by",
)


class _NotFound(Exception):
    def __init__(self, code=None, message=None):
        super().__init__(message)
        self.code = code


def _load():
    enums: dict = {}
    exec(_ENUM_PATH.read_text(), enums)  # enum.py only imports StrEnum
    source = _SERVICE_PATH.read_text()
    tree = ast.parse(source)
    methods: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "G2PRegisterChangeRequestService":
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name in _METHODS:
                    methods[item.name] = ast.get_source_segment(source, item) or ""
            break
    assert set(methods) == _METHODS, f"missing: {_METHODS - set(methods)}"
    flagged: list = []
    namespace: dict = {
        "ChangeActionEnum": enums["ChangeActionEnum"],
        "RegisterPurposeEnum": enums["RegisterPurposeEnum"],
        "G2PRegisterDefinition": object,
        "G2PRegistryException": _NotFound,
        "G2PRegistryErrorCodes": SimpleNamespace(REGISTER_DATA_NOT_FOUND=SimpleNamespace(value=("not found", "G2P-REQ-404"))),
        "domain_fields_from_change_payload": lambda change_payload: dict(change_payload),
        "flag_modified": lambda obj, attr: flagged.append((obj, attr)),
        "inspect": lambda _model: SimpleNamespace(columns={c: SimpleNamespace(type=object()) for c in _COLUMNS}),
        "SQLDate": SQLDate,
        "datetime": datetime,
    }
    wrapper = "class _Service:\n" + textwrap.indent("\n\n".join(methods.values()), "    ")
    exec(wrapper, namespace)
    return namespace["_Service"], enums, flagged


_Service, _ENUMS, _FLAGGED = _load()
REGISTER = _ENUMS["RegisterPurposeEnum"].REGISTER.value


class _Schema:
    """The register's domain schema: keeps what it was given."""

    def __init__(self, **fields):
        self._fields = fields

    def dict(self):
        return dict(self._fields)


class _Stub(_Service):
    def __init__(self, record, change_payload, generates_ids=True, purpose=REGISTER):
        self.record = record
        self.payload = SimpleNamespace(change_payload=change_payload)
        self.definition = SimpleNamespace(functional_id_generation_required=generates_ids, register_purpose=purpose)

    async def _get_register_class_and_schema(self, register_id, session):
        return self.definition, object, _Schema

    async def _get_change_request_payload(self, change_request_id, session):
        return self.payload

    async def _get_existing_record(self, register_class, internal_record_id, session):
        return self.record


def _record(**fields):
    values = {
        "internal_record_id": "rec-1",
        "functional_record_id": "CL-9341250175",
        "record_name": "Test",
        "link_internal_record_id": "parent-1",
        "last_approved_at": None,
        "last_approved_by": None,
    }
    values.update(fields)
    return SimpleNamespace(**values)


def _change_request():
    return SimpleNamespace(
        change_request_id="cr-1",
        internal_record_id="rec-1",
        approved_at=datetime(2026, 12, 14, 3, 57, 58),
        approved_by="staff-1",
    )


def _approve(stub):
    _FLAGGED.clear()
    section = SimpleNamespace(section_register_id="register-1")
    asyncio.run(stub.approve_register(_change_request(), section, session=None))


def test_generated_id_survives_a_request_raised_before_the_id_arrived():
    record = _record()
    _approve(_Stub(record, [{"edit_action": "UPDATE", "functional_record_id": "TEMP-1a2b3c", "record_name": "Test cluster"}]))
    assert record.functional_record_id == "CL-9341250175"
    assert record.record_name == "Test cluster"
    assert record.last_approved_by == "staff-1"
    assert record.last_approved_at == datetime(2026, 12, 14, 3, 57, 58)
    assert len(_FLAGGED) == 1


def test_typed_id_is_still_set_by_the_request():
    record = _record(functional_record_id="CL-ET0406-001")
    _approve(_Stub(record, [{"edit_action": "UPDATE", "functional_record_id": "CL-ET0406-002"}], generates_ids=False))
    assert record.functional_record_id == "CL-ET0406-002"


@pytest.mark.parametrize("purpose", ["TABLE", "PROGRAM_REGISTER", "ACTIVITY"])
def test_only_registers_keep_the_generated_id(purpose):
    record = _record()
    _approve(_Stub(record, [{"edit_action": "UPDATE", "functional_record_id": "X-2"}], purpose=purpose))
    assert record.functional_record_id == "X-2"


def test_explicit_null_link_still_clears_the_parent_on_a_generated_register():
    record = _record()
    _approve(_Stub(record, [{"edit_action": "UPDATE", "functional_record_id": "TEMP-1a2b3c", "link_internal_record_id": None}]))
    assert record.link_internal_record_id is None
    assert record.functional_record_id == "CL-9341250175"


def test_no_change_payload_leaves_the_record_alone():
    record = _record()
    _approve(_Stub(record, [{"edit_action": "NO_CHANGE", "functional_record_id": "TEMP-1a2b3c", "record_name": "Other"}]))
    assert (record.functional_record_id, record.record_name, record.last_approved_by) == ("CL-9341250175", "Test", None)
    assert _FLAGGED == []


def test_missing_record_is_refused():
    with pytest.raises(_NotFound):
        _approve(_Stub(None, [{"edit_action": "UPDATE", "record_name": "x"}]))
