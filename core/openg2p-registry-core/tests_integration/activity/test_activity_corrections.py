"""Corrections, rejections, idempotency keys, context status and the read paths' guards."""

import asyncio
import json
from datetime import date, timedelta
from unittest.mock import patch

import pytest
from openg2p_fastapi_common.schemas import G2PPaginationRequest
from sqlalchemy import text

from openg2p_registry_core.errors import G2PRegistryErrorCodes, G2PRegistryException
from openg2p_registry_core.helpers.ethiopian_calendar import format_ethiopian_date
from openg2p_registry_core.schemas.activity import LockPeriodPayload, SearchActivitiesPayload, WorkListPayload
from openg2p_registry_core.controller_services import G2PActivityControllerService
from openg2p_registry_core.services import G2PActivityIndicatorService

from .conftest import READ_MODE, REGISTER_ID, G2PActivityDomainServiceFieldWork, use_master_data
from .test_activity_service import (
    REG,
    _code,
    _days_ago,
    _message,
    _set_harvest_rules,
    harvested,
    planned,
    sown,
)

pytestmark = pytest.mark.asyncio(loop_scope="session")

VALIDATION = G2PRegistryErrorCodes.REQUEST_VALIDATION_ERROR.value[1]


async def _sql(database, statement: str, **params):
    async with database.begin() as conn:
        await conn.execute(text(statement), params)


# ------------------------------------------------------------ idempotency keys


async def test_a_retried_correction_returns_the_same_correction(service, activity_types):
    await service.append(planned(), "da1", "STAFF_PORTAL")
    original, _ = await service.append(sown(area=1.5), "da1", "STAFF_PORTAL")
    payload = {**original.payload, "area_ha": 1.2}
    first = await service.supersede(REG, original.activity_id, "re-measured", "sup1", "STAFF_PORTAL",
                                    payload=payload, idempotency_key="fix-1")
    again = await service.supersede(REG, original.activity_id, "re-measured", "sup1", "STAFF_PORTAL",
                                    payload=payload, idempotency_key="fix-1")
    assert again.activity_id == first.activity_id
    old = await service.get(REG, original.activity_id)
    assert (old.status, old.superseded_by_activity_id) == ("SUPERSEDED", first.activity_id)


async def test_a_correction_cannot_reuse_another_activitys_key(service, activity_types):
    await service.append(planned(), "da1", "STAFF_PORTAL")
    x, _ = await service.append(sown(idempotency_key="k-x"), "da1", "STAFF_PORTAL")
    await service.append(sown(plot="LND-2", idempotency_key="k-y"), "da1", "STAFF_PORTAL")
    for key in ("k-y", "k-x"):  # another activity's key, and the activity's own
        code, message = await _message(
            service.supersede(REG, x.activity_id, "fix", "sup1", "STAFF_PORTAL", idempotency_key=key)
        )
        assert code == "ACT-ERR-011" and "use a new key for this correction" in message
    unchanged = await service.get(REG, x.activity_id)
    assert (unchanged.status, unchanged.superseded_by_activity_id) == ("ACTIVE", None)


async def test_another_sources_key_is_a_conflict_not_a_duplicate(service, activity_types):
    await service.append(planned(), "da1", "STAFF_PORTAL")
    first, outcome = await service.append(sown(idempotency_key="1001"), "partner:A", "PARTNER", partner_id="A")
    assert outcome == "CREATED"
    code, message = await _message(
        service.append(sown(crop="MAIZE", idempotency_key="1001"), "partner:B", "PARTNER", partner_id="B")
    )
    assert code == "ACT-ERR-011" and "another source" in message and first.activity_id not in message
    assert await _code(service.append(sown(crop="MAIZE", idempotency_key="1001"), "da1", "STAFF_PORTAL")) == \
        "ACT-ERR-011"
    again, outcome = await service.append(sown(idempotency_key="1001"), "partner:A", "PARTNER", partner_id="A")
    assert (again.activity_id, outcome) == (first.activity_id, "DUPLICATE")


# ------------------------------------------------------------------ rejecting


async def test_rejecting_a_correction_rechecks_the_rules(service, activity_types):
    await service.append(planned(), "da1", "STAFF_PORTAL")
    teff, _ = await service.append(sown(crop="TEFF"), "da1", "STAFF_PORTAL")
    await service.verify(REG, teff.activity_id, "sup1")
    maize = await service.supersede(REG, teff.activity_id, "it was maize", "da1", "STAFF_PORTAL",
                                    payload={**teff.payload, "crop": "MAIZE"})
    await service.append(sown(crop="TEFF"), "da1", "STAFF_PORTAL")  # allowed: the first TEFF is superseded

    code, message = await _message(service.verify(REG, maize.activity_id, "sup1", remarks="no", approve=False))
    assert code == "ACT-ERR-011"
    assert message.startswith(f"Rejecting this correction would bring back activity {teff.activity_id}")
    still = await service.get(REG, maize.activity_id)
    assert (still.status, still.verification_status) == ("ACTIVE", "SUBMITTED")
    assert (await service.get(REG, teff.activity_id)).status == "SUPERSEDED"


async def test_a_register_rule_reads_records_and_knows_what_a_correction_replaces(service, activity_types):
    """validate_in_session: the session, a new activity against a correction, and the original coming back."""
    calls, refuse = [], []

    async def check(self, session, activity_type, payload, context_activities, occurred_at, replaces=None,
                    restoring=False):
        assert (await session.execute(text("SELECT 1"))).scalar() == 1
        if activity_type != "SOWN":
            return []
        calls.append((payload["area_ha"], replaces.activity_id if replaces is not None else None, restoring))
        assert replaces is None or replaces.activity_id not in {a.activity_id for a in context_activities}
        if payload["area_ha"] in refuse:
            raise G2PRegistryException(code=G2PRegistryErrorCodes.ACTIVITY_RULE_FAILED.value[1], message="refused")
        return ["checked"]

    with patch.object(G2PActivityDomainServiceFieldWork, "validate_in_session", check):
        await service.append(planned(), "da1", "STAFF_PORTAL")
        original, _ = await service.append(sown(area=1.5), "da1", "STAFF_PORTAL")
        assert "checked" in original.rule_warnings
        fix = await service.supersede(REG, original.activity_id, "re-measured", "sup1", "STAFF_PORTAL",
                                      payload={**original.payload, "area_ha": 1.2})
        # The original must pass again before a rejection brings it back.
        refuse.append(1.5)
        code, message = await _message(service.verify(REG, fix.activity_id, "sup2", "no", approve=False))
        assert code == "ACT-ERR-022" and "Rejecting this correction would bring back" in message
        assert (await service.get(REG, fix.activity_id)).status == "ACTIVE"
        refuse.clear()
        await service.verify(REG, fix.activity_id, "sup2", "no", approve=False)
        assert (await service.get(REG, original.activity_id)).status == "ACTIVE"
    assert calls == [
        (1.5, None, False), (1.2, original.activity_id, False), (1.5, fix.activity_id, True),
        (1.5, fix.activity_id, True),
    ]


async def test_a_register_rule_checks_activities_without_a_context_too(service, activity_types, database):
    calls = []

    async def check(self, session, activity_type, payload, context_activities, occurred_at, replaces=None,
                    restoring=False):
        calls.append((payload["area_ha"], context_activities, restoring))
        return []

    await _sql(database, "UPDATE g2p_activity_types SET requires_context = false WHERE activity_type = 'SOWN'")
    with patch.object(G2PActivityDomainServiceFieldWork, "validate_in_session", check), \
            patch.object(G2PActivityDomainServiceFieldWork, "build_context", lambda *args, **kwargs: None):
        original, _ = await service.append(sown(area=1.5), "da1", "STAFF_PORTAL")
        assert original.context_id is None
        fix = await service.supersede(REG, original.activity_id, "re-measured", "sup1", "STAFF_PORTAL",
                                      payload={**original.payload, "area_ha": 1.2})
        await service.verify(REG, fix.activity_id, "sup2", "no", approve=False)
    assert (await service.get(REG, original.activity_id)).status == "ACTIVE"
    assert calls == [(1.5, [], False), (1.2, [], False), (1.5, [], True)]


async def test_verifying_and_rejecting_respect_period_locks(service, activity_types):
    await service.append(planned(), "da1", "STAFF_PORTAL")
    original, _ = await service.append(sown(area=1.5, days=20), "da1", "STAFF_PORTAL")
    correction = await service.supersede(REG, original.activity_id, "re-measured", "da1", "STAFF_PORTAL",
                                         payload={**original.payload, "area_ha": 1.9})
    await service.lock_period(
        LockPeriodPayload(register_mnemonic=REG, period_start=date.today() - timedelta(days=60),
                          period_end=date.today() - timedelta(days=10), reason="Meher closed"),
        "admin",
    )
    assert await _code(service.verify(REG, correction.activity_id, "sup1", remarks="no", approve=False)) == \
        "ACT-ERR-014"
    assert await _code(service.verify(REG, correction.activity_id, "sup1")) == "ACT-ERR-014"


async def test_a_correction_keeps_its_own_reason(service, activity_types):
    await service.append(planned(), "da1", "STAFF_PORTAL")
    original, _ = await service.append(sown(area=1.5), "da1", "STAFF_PORTAL")
    correction = await service.supersede(REG, original.activity_id, "area re-measured", "da1", "STAFF_PORTAL",
                                         payload={**original.payload, "area_ha": 1.9})
    assert correction.status_reason == "area re-measured"
    assert (await service.get(REG, original.activity_id)).status_reason == "area re-measured"


# ----------------------------------------------------------------- correcting


async def test_an_ethiopian_date_in_a_correction_wins(service, activity_types):
    await service.append(planned(), "da1", "STAFF_PORTAL")
    first_day, second_day = date.today() - timedelta(days=9), date.today() - timedelta(days=4)
    original, _ = await service.append(sown(payload={"event_date": first_day.isoformat()}), "da1", "STAFF_PORTAL")
    # As a partner's correction arrives: its changes merged over the original payload.
    corrected = await service.supersede(
        REG, original.activity_id, "wrong date", "partner:A", "PARTNER",
        payload={**original.payload, "event_date_ec": format_ethiopian_date(second_day)},
    )
    assert corrected.payload["event_date"] == second_day.isoformat()
    assert "event_date_ec" not in corrected.payload


async def test_an_old_activity_can_be_corrected_but_not_moved_further_back(service, activity_types):
    old, _ = await service.append(planned(days=400), "da1", "STAFF_PORTAL", seeding=True)
    corrected = await service.supersede(REG, old.activity_id, "plot id typo", "sup1", "STAFF_PORTAL",
                                        payload={**old.payload, "note": "fixed"})
    assert corrected.occurred_at == old.occurred_at
    assert await _code(service.supersede(REG, corrected.activity_id, "date", "sup1", "STAFF_PORTAL",
                                         occurred_at=_days_ago(390))) == "ACT-ERR-012"


async def test_correcting_an_inactive_type_says_so(service, activity_types, database):
    await service.append(planned(), "da1", "STAFF_PORTAL")
    sowing, _ = await service.append(sown(), "da1", "STAFF_PORTAL")
    await _sql(database, "UPDATE g2p_activity_types SET is_active = false WHERE activity_type = 'SOWN'")
    code, message = await _message(service.supersede(REG, sowing.activity_id, "fix", "sup1", "STAFF_PORTAL"))
    assert code == "ACT-ERR-002" and "is inactive" in message


# ------------------------------------------------------------------- contexts


async def test_context_status_changes_are_guarded(service, activity_types):
    data, _ = await service.append(planned(), "da1", "STAFF_PORTAL")
    assert await _code(service.set_context_status(REG, data.context_id, False, "sup1", "open it")) == "ACT-ERR-015"
    await service.set_context_status(REG, data.context_id, True, "sup1", "season over")
    assert await _code(service.set_context_status(REG, data.context_id, True, "sup1", "again")) == "ACT-ERR-015"
    reopened = await service.set_context_status(REG, data.context_id, False, "sup2", "late harvest")
    assert (reopened.status, reopened.close_reason) == ("OPEN", None)

    # A replaced context stays closed: its replacement is where activities go.
    await service.append(planned(season="BELG", replaces=data.context_id), "da1", "STAFF_PORTAL")
    code, message = await _message(service.set_context_status(REG, data.context_id, False, "sup1", "reopen"))
    assert code == "ACT-ERR-015" and "was replaced by" in message


# ----------------------------------------------------------------- work list


async def test_a_rejected_once_only_activity_is_not_due_again(service, activity_types, database):
    await _set_harvest_rules(database, requires_verification=True)
    await service.append(planned(days=100), "da1", "STAFF_PORTAL")
    await service.append(sown(days=95), "da1", "STAFF_PORTAL")
    items, _ = await service.work_list(WorkListPayload(register_mnemonic=REG), None)
    assert [i.context_key for i in items] == ["LND-1|MEHER"]
    harvest, _ = await service.append(harvested(), "da1", "STAFF_PORTAL")
    await service.verify(REG, harvest.activity_id, "sup1", remarks="quantity wrong", approve=False)
    items, total = await service.work_list(WorkListPayload(register_mnemonic=REG), None)
    assert (items, total) == ([], 0)  # it is corrected or voided, not recorded again


# ------------------------------------------------------------------- sorting


async def test_sorting_takes_real_columns_only(service, activity_types):
    await service.append(planned(), "da1", "STAFF_PORTAL")
    await service.append(planned(plot="LND-2"), "da1", "STAFF_PORTAL")
    found, total = await service.search(
        SearchActivitiesPayload(register_mnemonic=REG),
        G2PPaginationRequest(current_page=1, page_size=10, sort_by="-occurred_at"),
    )
    assert total == 2 and len(found) == 2
    for sort_by in ("to_dict", "nope"):
        assert await _code(service.search(
            SearchActivitiesPayload(register_mnemonic=REG),
            G2PPaginationRequest(current_page=1, page_size=10, sort_by=sort_by),
        )) == VALIDATION

    controller = G2PActivityControllerService()
    rows, total = await controller.search_projections(
        REG, None, G2PPaginationRequest(current_page=1, page_size=1, sort_by="last_occurred_at")
    )
    rows2, _ = await controller.search_projections(
        REG, None, G2PPaginationRequest(current_page=2, page_size=1, sort_by="last_occurred_at")
    )
    # Same date on both: the context id keeps one order, so the pages never repeat a row.
    assert total == 2 and rows[0]["context_id"] != rows2[0]["context_id"]
    assert await _code(controller.search_projections(
        REG, None, G2PPaginationRequest(current_page=1, page_size=10, sort_by="nope")
    )) == VALIDATION


# ----------------------------------------------------------------- batch errors


async def test_a_batchs_unexpected_error_is_not_returned(service, activity_types):
    await service.append(planned(), "da1", "STAFF_PORTAL")
    with patch.object(G2PActivityDomainServiceFieldWork, "validate", side_effect=RuntimeError("/srv/app/x.py")):
        results = await service.append_many([sown()], "partner:A", "PARTNER", atomic=False)
    assert results[0].outcome == "FAILED"
    assert results[0].error_code == G2PRegistryErrorCodes.UNEXPECTED_ERROR.value[1]
    assert "/srv" not in (results[0].error_message or "")


# ------------------------------------------------------------------ Master Data


async def test_master_data_down_is_unverified_not_unknown(service, activity_types, database):
    if READ_MODE != "api":
        pytest.skip("Master Data outages are an api-mode concern")
    await service.append(planned(), "da1", "STAFF_PORTAL")
    stub = use_master_data("api")
    stub.down = True
    try:
        code, message = await _message(service.append(sown(), "da1", "STAFF_PORTAL"))
        assert code == "ACT-ERR-005" and "could not be checked" in message  # STRICT: refused, and says why
        await _sql(database, "UPDATE g2p_activity_types SET reference_rules = "
                             "jsonb_set(reference_rules, '{crop,mode}', '\"LENIENT\"') WHERE activity_type = 'SOWN'")
        data, outcome = await service.append(sown(), "da1", "STAFF_PORTAL")
        assert outcome == "CREATED" and data.reference_checks["crop"]["status"] == "UNVERIFIED"
        assert any("could not be checked" in w for w in data.rule_warnings or [])
    finally:
        use_master_data(READ_MODE)


# -------------------------------------------------------------- temporary IDs


async def test_two_syncs_with_one_new_temporary_id(service, activity_types):
    results = await asyncio.gather(
        service.append(sown(plot="TMP-8", crop="TEFF"), "da1", "ODK"),
        service.append(sown(plot="TMP-8", crop="MAIZE"), "da2", "ODK"),
    )
    assert [outcome for _, outcome in results] == ["CREATED", "CREATED"]
    assert [p.temporary_id for p in await service.list_temporary_references(REG)] == ["TMP-8"]


# ----------------------------------------------------------------- indicators


async def test_indicators_count_a_replaced_context_once_and_keep_their_filters(service, activity_types, database):
    first, _ = await service.append(planned(), "da1", "STAFF_PORTAL")
    await service.append(planned(season="BELG", replaces=first.context_id), "da1", "STAFF_PORTAL")
    await service.append(planned(plot="LND-2"), "da1", "STAFF_PORTAL")
    await _sql(
        database,
        "INSERT INTO g2p_activity_indicators (indicator_id, register_id, indicator_code, display_name, unit, "
        "definition, is_active) VALUES "
        "('i1', :r, 'SEASONS', 'Seasons', NULL, CAST(:d1 AS JSONB), true), "
        "('i2', :r, 'MEHER_SEASONS', 'Meher seasons', NULL, CAST(:d2 AS JSONB), true)",
        r=REGISTER_ID,
        d1=json.dumps({"measure": {"fn": "count", "field": "context_id"}}),
        d2=json.dumps({"measure": {"fn": "count", "field": "context_id"}, "filters": {"season": "MEHER"}}),
    )
    indicators = G2PActivityIndicatorService()
    assert (await indicators.compute(REG, "SEASONS")).rows == [{"value": 2}]  # LND-1 BELG and LND-2 MEHER
    assert (await indicators.compute(REG, "MEHER_SEASONS")).rows == [{"value": 1}]
    # A request's filter narrows the definition's; it cannot turn Meher into Belg.
    assert (await indicators.compute(REG, "MEHER_SEASONS", {"season": "BELG"})).rows == [{"value": 0}]


# ------------------------------------------------------------ configuration


async def test_occurred_on_cannot_also_be_a_payload_field(service, activity_types, database):
    await service.append(planned(), "da1", "STAFF_PORTAL")
    schema = {"type": "object", "properties": {"occurred_on": {"type": "string"}, "crop": {"type": "string"}}}
    await _sql(database, "UPDATE g2p_activity_types SET uniqueness_fields = CAST('[\"occurred_on\"]' AS JSONB), "
                         "payload_schema = CAST(:s AS JSONB) WHERE activity_type = 'SOWN'", s=json.dumps(schema))
    code, message = await _message(service.append(sown(), "da1", "STAFF_PORTAL"))
    assert code == G2PRegistryErrorCodes.ACTIVITY_REGISTER_CONFIG_INVALID.value[1] and "rename that field" in message


# ----------------------------------------------------------------------- ODK

ODK_MAPPING = {
    "activity_type": {"value": "SOWN"},
    "subject_type": {"value": "PERSON_ID"},
    "subject_id": "person/person_id",
    "occurred_on_ec": "sowing/date_ec",
    "payload": {
        "plot_id": "plot/plot_id",
        "season": "season",
        "crop": {"path": "sowing/crop", "transform": "upper"},
        "area_ha": {"path": "sowing/area", "transform": "number"},
    },
}


class SamePage:
    """ODK answering every read with the same page, as ``ge`` does for the cursor's own submissions."""

    def __init__(self, page):
        self.page = page
        self.calls = 0

    async def submissions_since(self, project_id, form_id, since, top):
        self.calls += 1
        return list(self.page)


async def test_odk_rereads_are_safe_and_rejected_reviews_resolve(service, activity_types, database, monkeypatch):
    from openg2p_registry_core.services import G2PActivityOdkService
    from openg2p_registry_core.services import g2p_activity_odk_service as odk_module

    from .test_activity_async import FakeOdk, _submission

    await _sql(database, "INSERT INTO g2p_activity_odk_forms (odk_form_config_id, register_id, odk_project_id, "
                         "odk_form_id, mapping, is_active, submissions_pulled, submissions_failed) "
                         "VALUES ('cfg2', :r, 3, 'crop_sowing', CAST(:m AS JSONB), true, 0, 0)",
               r=REGISTER_ID, m=json.dumps(ODK_MAPPING))
    fake = FakeOdk([[_submission("uuid:1", "LND-1", "teff", "1.2", 20),
                     _submission("uuid:2", "LND-2", "coffee", "1", 21)]])  # unknown crop → failure
    odk = G2PActivityOdkService(client=fake)
    odk.activities = service
    assert await odk.pull_form("cfg2") == {"created": 1, "duplicates": 0, "failed": 1}

    # The next read starts at the cursor (ge): the failed submission again, since rejected in ODK review.
    fake.pages = [[_submission("uuid:2", "LND-2", "coffee", "1", 21, reviewed="rejected")]]
    assert await odk.pull_form("cfg2") == {"created": 0, "duplicates": 0, "failed": 0}
    assert fake.calls[-1] == "2026-09-21T10:00:00.000Z"
    async with database.connect() as conn:
        resolved = (await conn.execute(text("SELECT resolved FROM g2p_activity_odk_failures"))).scalar()
    assert resolved is True

    # A submission already recorded is not mapped again, so its attachments are not fetched again.
    fake.pages = [[_submission("uuid:1", "LND-1", "teff", "1.2", 20)]]
    with patch.object(odk, "map_submission", side_effect=AssertionError("mapped again")):
        assert (await odk.pull_form("cfg2"))["duplicates"] == 1

    # A full page that does not move the cursor ends the run instead of reading it forever.
    monkeypatch.setattr(odk_module._config, "activity_odk_page_size", 1)
    same = SamePage([_submission("uuid:2", "LND-2", "coffee", "1", 21, reviewed="rejected")])
    odk.client = same
    await odk.pull_form("cfg2")
    assert same.calls == 2  # the first read moves the cursor to that submission; the second does not
