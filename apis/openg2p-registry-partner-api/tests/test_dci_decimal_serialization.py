"""Unit tests for Decimal serialization in DCI search/sync data preparation and JSON rendering."""

import asyncio
import json
import sys
from datetime import date, datetime
from decimal import Decimal
from types import SimpleNamespace

import openg2p_registry_reference_extension as _reference_extension
import openg2p_registry_reference_extension.config as _reference_config
import orjson

sys.modules.setdefault("openg2p_registry_extensions", _reference_extension)
sys.modules.setdefault("openg2p_registry_extensions.config", _reference_config)

from openg2p_registry_core.helpers import TemplateHelper
from openg2p_registry_core.search.query import RegisterSearchPage

from openg2p_registry_partner_api.search.dci.helpers import DciRequestResponseHelper
from openg2p_registry_partner_api.search.dci.schemas import (
    DciRequestHeader,
    DciSearchCriteria,
    DciSearchRequest,
    DciSearchRequestItem,
)
from openg2p_registry_partner_api.search.dci.services import g2p_dci_service as dci_service_module
from openg2p_registry_partner_api.search.dci.services.g2p_dci_service import (
    G2PDciService,
    _json_ready,
)


def _setup_template(monkeypatch, template_text: str) -> TemplateHelper:
    helper = TemplateHelper.__new__(TemplateHelper)
    helper.env = TemplateHelper().env
    helper._compiled = {}
    helper.get_template = lambda store_id, bucket=None: template_text
    monkeypatch.setattr(TemplateHelper, "get_component", classmethod(lambda cls, *a, **k: helper))
    return helper


def _new_service() -> G2PDciService:
    service = G2PDciService.__new__(G2PDciService)
    service.register_service = None
    service.data_scopes = None
    return service


def _search_request(reg_type: str = "Individual", reg_record_type: str = "spdci-extensions-dci:Individual"):
    criteria = DciSearchCriteria(
        reg_type=reg_type,
        reg_record_type=reg_record_type,
        query_type="idtype-value",
        query={"type": "UIN", "value": "UIN-1"},
    )
    header = DciRequestHeader(
        version="1.0.0",
        message_id="msg-1",
        message_ts="2026-01-01T00:00:00Z",
        action="search",
        sender_id="partner-1",
        receiver_id="registry-1",
    )
    message = DciSearchRequest(
        transaction_id="txn-1",
        search_request=[DciSearchRequestItem(reference_id="ref-1", search_criteria=criteria)],
    )
    return header, message


def test_render_reg_record_handles_decimal_top_level_nested_dict_list_and_normal_values(monkeypatch):
    template = """{
      "scalar_decimal": {{ expanded.scalar_decimal | tojson }},
      "nested_dict": {{ expanded.household | tojson }},
      "decimal_list": {{ expanded.scores | tojson }},
      "nested_combo": {{ expanded.individual_land | tojson }},
      "normal_values": {{ expanded.normal_values | tojson }}
    }"""
    _setup_template(monkeypatch, template)
    service = _new_service()

    record = {
        "scalar_decimal": Decimal("12.50"),
        "household": {
            "overcrowding_indicator": Decimal("1.75"),
            "code": "HH-01",
        },
        "scores": [Decimal("1.5"), Decimal("2.25"), 3],
        "individual_land": [
            {
                "land_size": Decimal("4.25"),
                "parcels": [
                    {"parcel_id": "P-1", "area": Decimal("1.5")},
                    {"parcel_id": "P-2", "area": Decimal("2.75")},
                ],
            }
        ],
        "normal_values": {
            "name": "Almaz",
            "count": 2,
            "ratio": 0.5,
            "active": True,
            "missing": None,
            "tags": ["a", "b"],
        },
    }

    rendered = service._render_reg_record_with_template(record, "test-template.json.j2")
    assert rendered == {
        "scalar_decimal": 12.5,
        "nested_dict": {"overcrowding_indicator": 1.75, "code": "HH-01"},
        "decimal_list": [1.5, 2.25, 3],
        "nested_combo": [
            {
                "land_size": 4.25,
                "parcels": [
                    {"parcel_id": "P-1", "area": 1.5},
                    {"parcel_id": "P-2", "area": 2.75},
                ],
            }
        ],
        "normal_values": {
            "name": "Almaz",
            "count": 2,
            "ratio": 0.5,
            "active": True,
            "missing": None,
            "tags": ["a", "b"],
        },
    }
    json.dumps(rendered)
    orjson.dumps(rendered)


def test_json_ready_preserves_normal_values_and_converts_nested_decimals():
    payload = {
        "decimal": Decimal("3.14"),
        "nested": {"inner": Decimal("99.95"), "text": "ok"},
        "items": [Decimal("1.0"), {"sub": [Decimal("2.5"), "x", 4, False, None]}],
        "tuple_items": (Decimal("7.5"), {"t": Decimal("8.25")}),
        "high_precision_int": Decimal("123456789012345678"),
        "high_precision_frac": Decimal("12.345678901234567890"),
        "huge_int": Decimal("999999999999999999999999999999"),
        "non_finite": [
            Decimal("NaN"),
            Decimal("sNaN"),
            Decimal("Infinity"),
            Decimal("-Infinity"),
            Decimal("1e500"),
        ],
        "when": date(2026, 1, 2),
        "at": datetime(2026, 1, 2, 3, 4, 5),
    }

    converted = _json_ready(payload)
    assert converted == {
        "decimal": 3.14,
        "nested": {"inner": 99.95, "text": "ok"},
        "items": [1.0, {"sub": [2.5, "x", 4, False, None]}],
        "tuple_items": [7.5, {"t": 8.25}],
        "high_precision_int": 123456789012345678,
        "high_precision_frac": 12.345678901234567,
        "huge_int": 1e30,
        "non_finite": [None, None, None, None, None],
        "when": "2026-01-02",
        "at": "2026-01-02T03:04:05",
    }
    assert isinstance(converted["high_precision_int"], int)
    assert isinstance(converted["items"][1]["sub"][3], bool)
    json.dumps(converted, allow_nan=False)
    orjson.dumps(converted)


def test_render_reg_record_handles_tuple_precision_and_non_finite_decimals(monkeypatch):
    template = """{
      "tuple_vals": {{ expanded.tuple_vals | tojson }},
      "exact_id": {{ expanded.exact_id | tojson }},
      "nan_val": {{ expanded.nan_val | tojson }},
      "inf_val": {{ expanded.inf_val | tojson }}
    }"""
    _setup_template(monkeypatch, template)
    service = _new_service()

    rendered = service._render_reg_record_with_template(
        {
            "tuple_vals": (Decimal("1.5"), {"nested": [Decimal("2.5")]}),
            "exact_id": Decimal("123456789012345678"),
            "nan_val": Decimal("NaN"),
            "inf_val": Decimal("Infinity"),
        },
        "edge-template.json.j2",
    )
    assert rendered == {
        "tuple_vals": [1.5, {"nested": [2.5]}],
        "exact_id": 123456789012345678,
        "nan_val": None,
        "inf_val": None,
    }
    json.dumps(rendered, allow_nan=False)
    orjson.dumps(rendered)


def test_sync_search_entity_register_with_nested_decimals_serializes_envelope(monkeypatch):
    template = """{
      "amount": {{ expanded.amount | tojson }},
      "household": {{ expanded.household | tojson }},
      "scores": {{ expanded.scores | tojson }},
      "individual_land": {{ expanded.individual_land | tojson }},
      "meta": {{ expanded.meta | tojson }}
    }"""
    _setup_template(monkeypatch, template)
    service = _new_service()

    async def _reg_id(_):
        return "reg-1"

    async def _dm_id():
        return "dm-dci"

    async def _tpl(_, __):
        return "ind.json.j2", None

    async def _is_act(_):
        return False

    async def _reg_search(_criteria):
        return RegisterSearchPage(
            records=[
                {
                    "internal_record_id": "ind-1",
                    "foundational_id": "UIN-1",
                    "amount": Decimal("10.25"),
                    "household": {"overcrowding_indicator": Decimal("2.5")},
                    "scores": [Decimal("1.1"), Decimal("2.2")],
                    "individual_land": [
                        {
                            "land_size": Decimal("5.5"),
                            "zones": [{"area": Decimal("1.25")}],
                        }
                    ],
                    "meta": {"label": "farmer", "verified": True, "count": 1, "note": None},
                }
            ],
            total_count=1,
            page=1,
            page_size=10,
        )

    service._get_register_id = _reg_id
    service._get_data_model_id = _dm_id
    service._get_template_store_id = _tpl
    service._is_activity_register = _is_act
    service._get_model_class = lambda _: object
    service._register_search = _reg_search

    header, message = _search_request()
    items = asyncio.run(service.search("sig", header, message))
    assert len(items) == 1

    env_req = SimpleNamespace(header=header, message=message)
    envelope = DciRequestResponseHelper().construct_dci_search_success_response(items, env_req)
    dumped = envelope.model_dump(by_alias=True)
    # Must succeed under both stdlib json (WebSub) and orjson (JWS signing).
    json.dumps(dumped)
    orjson.dumps(dumped, option=orjson.OPT_SORT_KEYS)

    rec = dumped["message"]["search_response"][0]["data"]["reg_records"][0]
    assert rec["amount"] == 10.25
    assert rec["household"] == {"overcrowding_indicator": 2.5}
    assert rec["scores"] == [1.1, 2.2]
    assert rec["individual_land"] == [{"land_size": 5.5, "zones": [{"area": 1.25}]}]
    assert rec["meta"] == {"label": "farmer", "verified": True, "count": 1, "note": None}


def test_sync_search_aggregate_records_sanitizes_nested_decimals():
    service = _new_service()

    async def _reg_id(_):
        return "reg-act"

    async def _dm_id():
        return "dm-dci"

    async def _tpl(_, __):
        return "agg.json.j2", None

    async def _is_act(_):
        return True

    async def _agg_search(*_args, **_kwargs):
        return [
            {
                "scalar": Decimal("3.5"),
                "measures": {"total_area": Decimal("8.75")},
                "series": [Decimal("1.25"), {"val": Decimal("2.5")}],
                "ok": "normal",
            }
        ], 1

    service._get_register_id = _reg_id
    service._get_data_model_id = _dm_id
    service._get_template_store_id = _tpl
    service._is_activity_register = _is_act
    service._get_activity_model_class = lambda _: object
    service._aggregate_search = _agg_search

    header, message = _search_request("CropSown", "spdci-extensions-agri:CropSownAggregate")
    items = asyncio.run(service.search("sig", header, message))
    env_req = SimpleNamespace(header=header, message=message)
    envelope = DciRequestResponseHelper().construct_dci_search_success_response(items, env_req)
    dumped = envelope.model_dump(by_alias=True)
    json.dumps(dumped)
    orjson.dumps(dumped, option=orjson.OPT_SORT_KEYS)

    rec = dumped["message"]["search_response"][0]["data"]["reg_records"][0]
    assert rec == {
        "scalar": 3.5,
        "measures": {"total_area": 8.75},
        "series": [1.25, {"val": 2.5}],
        "ok": "normal",
    }


def test_activity_search_converts_nested_decimals_in_payload(monkeypatch):
    service = _new_service()
    monkeypatch.setattr(dci_service_module, "format_ethiopian_date", lambda _d: "2018-04-23")

    class _Col:
        def __eq__(self, _other):
            return True

        def __ne__(self, _other):
            return True

        def desc(self):
            return self

    class _FakeModel:
        status = _Col()
        verification_status = _Col()
        subject_id = _Col()
        search_text = _Col()
        occurred_at = _Col()

    class _FakeRow:
        occurred_at = datetime(2026, 1, 1, 10, 0, 0)

        def to_dict(self):
            return {
                "activity_id": "act-1",
                "subject_id": "sub-1",
                "occurred_at": self.occurred_at,
                "search_text": "ignored",
                "amount": Decimal("10.5"),
                "payload": {
                    "area_ha": Decimal("2.75"),
                    "readings": [Decimal("1.25"), {"weight": Decimal("4.5")}],
                    "crop": "WHEAT",
                },
            }

    class _ScalarResult:
        def __init__(self, items):
            self._items = items

        def scalar(self):
            return 1

        def scalars(self):
            return self

        def all(self):
            return self._items

    class _FakeSession:
        def __init__(self):
            self._calls = 0

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def execute(self, _stmt):
            self._calls += 1
            return _ScalarResult([_FakeRow()])

    monkeypatch.setattr(dci_service_module, "select", lambda *a, **k: SimpleNamespace(
        where=lambda *wa, **wk: SimpleNamespace(
            subquery=lambda: None,
            order_by=lambda *oa, **ok: SimpleNamespace(
                offset=lambda _o: SimpleNamespace(limit=lambda _l: None)
            ),
        ),
        select_from=lambda _s: None,
    ))
    monkeypatch.setattr(dci_service_module, "get_async_session_maker", lambda: (lambda: _FakeSession()))

    results, total = asyncio.run(
        service._activity_search(
            _FakeModel,
            SimpleNamespace(filter_conditions=[], search_text=""),
            1,
            10,
            None,
        )
    )
    assert total == 1
    dumped = results[0].model_dump()
    assert dumped["amount"] == 10.5
    assert dumped["payload"] == {
        "area_ha": 2.75,
        "readings": [1.25, {"weight": 4.5}],
        "crop": "WHEAT",
    }
    json.dumps(dumped)
