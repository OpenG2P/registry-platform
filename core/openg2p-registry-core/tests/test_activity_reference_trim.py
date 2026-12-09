"""Reference checks trim the text they check: an ID pasted with a stray space resolves and is stored trimmed."""

import asyncio
from types import SimpleNamespace

import pytest

# Imported when the tests run, not at collection (see test_activity_sample_service.py). The exception
# class is the one the service module holds: other test modules re-import the errors module.
G2PActivityReferenceService = G2PRegistryException = None

AGENTS = {"01010103"}
CROPS = {"CROP_TEFF", "CROP_MAIZE"}
RULES = {
    "agent_id": {"kind": "LOCAL_RECORD", "register": "Agent", "match": "functional_record_id", "mode": "STRICT"},
    "crops": {"kind": "ATTRIBUTE", "attribute": "CROP", "mode": "STRICT"},
    "inputs.crop": {"kind": "ATTRIBUTE", "attribute": "CROP", "mode": "STRICT"},
}


@pytest.fixture(autouse=True)
def _imports():
    global G2PActivityReferenceService, G2PRegistryException
    from openg2p_registry_core.services import g2p_activity_reference_service as module

    G2PActivityReferenceService, G2PRegistryException = module.G2PActivityReferenceService, module.G2PRegistryException


def _service():
    service = G2PActivityReferenceService.__new__(G2PActivityReferenceService)

    async def local_record(session, rule, value):
        return SimpleNamespace(internal_record_id="r-1") if value in AGENTS else None

    async def attribute_value_exists(session, attribute, value, versions=None):
        return value in CROPS

    service._local_record = local_record
    service._attribute_value_exists = attribute_value_exists
    return service


def _check(payload):
    return asyncio.run(_service().check_references(
        None, "reg", SimpleNamespace(reference_rules=RULES), payload, domain_service=None))


def test_spaces_around_a_value_are_trimmed_before_the_check_and_in_the_stored_payload():
    rows = [{"crop": " CROP_TEFF", "kg": 4}]
    payload, checks, warnings = _check({"agent_id": " 01010103 ", "crops": ["CROP_MAIZE "], "inputs": rows})
    assert payload["agent_id"] == "01010103"
    assert payload["crops"] == ["CROP_MAIZE"]
    assert payload["inputs"] == [{"crop": "CROP_TEFF", "kg": 4}]
    assert rows == [{"crop": " CROP_TEFF", "kg": 4}]  # the caller's rows are not changed
    assert {f: c["status"] for f, c in checks.items()} == {
        "agent_id": "RESOLVED", "crops": "RESOLVED", "inputs.crop": "RESOLVED"}
    assert warnings == []


def test_a_blank_value_is_treated_as_missing():
    payload, checks, _ = _check({"agent_id": "   "})
    assert payload["agent_id"] == "" and "agent_id" not in checks


def test_an_unknown_value_is_still_rejected():
    with pytest.raises(G2PRegistryException) as caught:
        _check({"agent_id": " 724526293747"})
    assert "no Agent record '724526293747'" in caught.value.message
