"""Tests for G2PRegisterService._search_in_register count and pagination optimizations."""

import asyncio
from datetime import datetime, timedelta
from types import ModuleType, SimpleNamespace
import sys

import pytest
from openg2p_fastapi_common.schemas import G2PPaginationRequest, G2PPaginationResponse, G2PRequestHeader
from sqlalchemy import DateTime, String, create_engine, event, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from openg2p_registry_core.controller_services.g2p_register_data_controller_service import (
    G2PRegisterDataControllerService,
)
from openg2p_registry_core.models import G2PRegisterDefinition, G2PRegisterSchema
from openg2p_registry_core.schemas import (
    SearchRegisterRequest,
    SearchRegisterRequestBody,
    SearchRegisterRequestPayload,
    SearchResultsResponseBody,
)
from openg2p_registry_core.services import g2p_register_service as register_service_module
from openg2p_registry_core.services.g2p_register_service import G2PRegisterService


class _TestBase(DeclarativeBase):
    pass


class _G2PRegisterPerfPerson(_TestBase):
    __tablename__ = "test_g2p_register_perf_person"

    internal_record_id: Mapped[str] = mapped_column(String, primary_key=True)
    functional_record_id: Mapped[str | None] = mapped_column(String, nullable=True)
    link_internal_record_id: Mapped[str | None] = mapped_column(String, nullable=True)
    foundational_id: Mapped[str | None] = mapped_column(String, nullable=True)
    link_foundational_id: Mapped[str | None] = mapped_column(String, nullable=True)
    record_name: Mapped[str | None] = mapped_column(String, nullable=True)
    record_image_document_id: Mapped[str | None] = mapped_column(String, nullable=True)
    first_name: Mapped[str] = mapped_column(String, nullable=False)
    region: Mapped[str] = mapped_column(String, nullable=False)
    created_by: Mapped[str] = mapped_column(String, nullable=False, default="tester")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    last_approved_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    last_approved_by: Mapped[str] = mapped_column(String, nullable=False, default="approver")
    search_text: Mapped[str | None] = mapped_column(String, nullable=True)
    record_status: Mapped[str] = mapped_column(String, nullable=False, default="ACTIVE")


class _AsyncSessionAdapter:
    """Wrap synchronous SQLAlchemy Session so real SQLite queries run in async tests."""

    def __init__(self, sync_session: Session):
        self._sync = sync_session

    @property
    def bind(self):
        return self._sync.get_bind()

    def get_bind(self):
        return self._sync.get_bind()

    async def execute(self, statement):
        return self._sync.execute(statement)

    async def get(self, entity, ident):
        return self._sync.get(entity, ident)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        self._sync.close()
        return False


def _install_extension_model(monkeypatch):
    ext_pkg = ModuleType("openg2p_registry_extensions")
    reg_domain = ModuleType("openg2p_registry_extensions.register_domain")
    models_mod = ModuleType("openg2p_registry_extensions.register_domain.models")
    models_mod.G2PRegisterPerfPerson = _G2PRegisterPerfPerson
    reg_domain.models = models_mod
    ext_pkg.register_domain = reg_domain
    monkeypatch.setitem(sys.modules, "openg2p_registry_extensions", ext_pkg)
    monkeypatch.setitem(sys.modules, "openg2p_registry_extensions.register_domain", reg_domain)
    monkeypatch.setitem(sys.modules, "openg2p_registry_extensions.register_domain.models", models_mod)


@pytest.fixture
def perf_env(monkeypatch):
    _install_extension_model(monkeypatch)

    engine = create_engine("sqlite:///:memory:")
    _TestBase.metadata.create_all(engine)

    executed_sql: list[tuple[str, tuple]] = []

    @event.listens_for(engine, "before_cursor_execute")
    def _record_sql(_conn, _cursor, statement, parameters, _context, _executemany):
        executed_sql.append((statement, parameters))

    base_time = datetime(2026, 1, 1, 12, 0, 0)
    with Session(engine) as seed_session:
        rows = []
        # 25 ACTIVE rows, including tied last_approved_at timestamps on the first 6 rows
        # to verify keyset tie-breaking on (last_approved_at DESC, internal_record_id ASC).
        for idx in range(1, 26):
            if idx <= 3:
                approved_at = base_time + timedelta(hours=100)
                rec_id = f"rec-tie-a-{idx:02d}"
            elif idx <= 6:
                approved_at = base_time + timedelta(hours=90)
                rec_id = f"rec-tie-b-{idx:02d}"
            else:
                approved_at = base_time + timedelta(hours=50 - idx)
                rec_id = f"rec-{idx:03d}"

            region = "NORTH" if idx % 2 == 1 else "SOUTH"
            name = f"Farmer{26 - idx:02d}"
            rows.append(
                _G2PRegisterPerfPerson(
                    internal_record_id=rec_id,
                    functional_record_id=f"FN-{idx:03d}",
                    record_name=name,
                    first_name=name,
                    region=region,
                    created_at=approved_at,
                    last_approved_at=approved_at,
                    search_text=f"{name} FN-{idx:03d} {region}",
                    record_status="ACTIVE",
                )
            )
        # 2 INACTIVE rows that should be excluded by default ACTIVE filter.
        for idx in range(1, 3):
            approved_at = base_time + timedelta(hours=200 + idx)
            rows.append(
                _G2PRegisterPerfPerson(
                    internal_record_id=f"inactive-{idx}",
                    functional_record_id=f"FN-INACT-{idx}",
                    record_name=f"Inactive{idx}",
                    first_name=f"Inactive{idx}",
                    region="NORTH",
                    created_at=approved_at,
                    last_approved_at=approved_at,
                    search_text=f"Inactive{idx} NORTH",
                    record_status="INACTIVE",
                )
            )
        seed_session.add_all(rows)
        seed_session.commit()

    service = G2PRegisterService.__new__(G2PRegisterService)

    async def _require_def(register_id, _session):
        return G2PRegisterDefinition(
            register_id=register_id,
            register_mnemonic="PerfPerson",
            register_subject="Person",
        )

    async def _get_schema(register_id, _session):
        return {
            "register_id": register_id,
            "search_result_schema": [
                {"field_name": "first_name", "order": 1},
                {"field_name": "region", "order": 2},
            ],
            "filter_schema": [
                {"field_name": "region", "field_type": "string", "allowed_operators": ["eq"]},
                {"field_name": "record_status", "field_type": "string", "allowed_operators": ["eq"]},
            ],
        }

    service._require_register_definition = _require_def
    service._get_register_schema = _get_schema
    service._coerce_register_schema = lambda raw: SimpleNamespace(
        search_result_schema=raw["search_result_schema"],
        filter_schema=raw["filter_schema"],
    )

    monkeypatch.setattr(register_service_module._config, "register_search_count_cache_seconds", 60)
    monkeypatch.setattr(register_service_module._config, "register_search_keyset_cache_seconds", 300)

    def make_session():
        return _AsyncSessionAdapter(Session(engine))

    monkeypatch.setattr(register_service_module, "get_async_session_maker", lambda: make_session)

    yield SimpleNamespace(
        service=service,
        engine=engine,
        make_session=make_session,
        executed_sql=executed_sql,
    )

    engine.dispose()


def _count_queries(sql_log: list[tuple[str, tuple]]) -> list[str]:
    return [stmt for stmt, _params in sql_log if "count(" in stmt.lower()]


def _offset_queries(sql_log: list[tuple[str, tuple]]) -> list[str]:
    return [
        stmt
        for stmt, params in sql_log
        if " offset " in stmt.lower() and params and int(params[-1]) > 0
    ]


def _keyset_queries(sql_log: list[tuple[str, tuple]]) -> list[str]:
    return [
        stmt
        for stmt, _params in sql_log
        if "last_approved_at <" in stmt.lower() and "internal_record_id >" in stmt.lower()
    ]


def _search(env, *, search_text="", page=1, page_size=5, sort_by=None, filter_by=None, data_policies=None):
    async def _run():
        async with env.make_session() as session:
            return await env.service._search_in_register(
                "reg-perf",
                search_text,
                page,
                page_size,
                sort_by,
                filter_by,
                session,
                data_policies=data_policies,
            )

    return asyncio.run(_run())


def test_single_page_and_empty_search_skip_count_query(perf_env):
    # Matches only 1 row (< page_size=5): no COUNT(*) query needed.
    perf_env.executed_sql.clear()
    rows, total = _search(perf_env, search_text="Farmer25", page=1, page_size=5)
    assert [r.internal_record_id for r in rows] == ["rec-tie-a-01"]
    assert total == 1
    assert _count_queries(perf_env.executed_sql) == []

    # Matches 0 rows on page 1: no COUNT(*) query needed.
    perf_env.executed_sql.clear()
    rows, total = _search(perf_env, search_text="DoesNotExist", page=1, page_size=5)
    assert rows == []
    assert total == 0
    assert _count_queries(perf_env.executed_sql) == []


def test_sequential_browsing_caches_count_and_uses_keyset_with_ties(perf_env):
    # Collect ground-truth ordering across all 25 ACTIVE rows using direct ORM query.
    with Session(perf_env.engine) as session:
        expected_ids = [
            row.internal_record_id
            for row in session.execute(
                select(_G2PRegisterPerfPerson)
                .where(_G2PRegisterPerfPerson.record_status == "ACTIVE")
                .order_by(
                    _G2PRegisterPerfPerson.last_approved_at.desc(),
                    _G2PRegisterPerfPerson.internal_record_id.asc(),
                )
            ).scalars().all()
        ]
    assert len(expected_ids) == 25

    # Page 1: runs COUNT(*) once, fetches rows 0..4 (crosses tied timestamp group rec-tie-a-01..03 and rec-tie-b-04..05).
    perf_env.executed_sql.clear()
    p1_rows, p1_total = _search(perf_env, search_text="   ", page=1, page_size=5)
    assert [r.internal_record_id for r in p1_rows] == expected_ids[0:5]
    assert p1_total == 25
    assert len(_count_queries(perf_env.executed_sql)) == 1
    # Empty/whitespace search must not emit ILIKE '%%'.
    assert all("ilike" not in s.lower() and "like" not in s.lower() for s, _p in perf_env.executed_sql)

    # Page 2: crosses tie boundary (rec-tie-b-06) using keyset seek -> 0 COUNT(*) and 0 OFFSET!
    perf_env.executed_sql.clear()
    p2_rows, p2_total = _search(perf_env, search_text="", page=2, page_size=5)
    assert [r.internal_record_id for r in p2_rows] == expected_ids[5:10]
    assert p2_total == 25
    assert _count_queries(perf_env.executed_sql) == []
    assert _offset_queries(perf_env.executed_sql) == []
    assert len(_keyset_queries(perf_env.executed_sql)) == 1

    # Page 3: keyset seek again -> 0 COUNT(*) and 0 OFFSET!
    perf_env.executed_sql.clear()
    p3_rows, p3_total = _search(perf_env, search_text="", page=3, page_size=5)
    assert [r.internal_record_id for r in p3_rows] == expected_ids[10:15]
    assert p3_total == 25
    assert _count_queries(perf_env.executed_sql) == []
    assert _offset_queries(perf_env.executed_sql) == []
    assert len(_keyset_queries(perf_env.executed_sql)) == 1

    # Page 4 and last page (Page 5): full 25 items covered with zero duplicates or skips.
    p4_rows, p4_total = _search(perf_env, search_text="", page=4, page_size=5)
    p5_rows, p5_total = _search(perf_env, search_text="", page=5, page_size=5)
    assert p4_total == 25 and p5_total == 25
    combined = [r.internal_record_id for r in (*p1_rows, *p2_rows, *p3_rows, *p4_rows, *p5_rows)]
    assert combined == expected_ids

    # Out-of-range page (Page 6): returns [] with accurate total_items=25 (not 25+0 or 30).
    p6_rows, p6_total = _search(perf_env, search_text="", page=6, page_size=5)
    assert p6_rows == []
    assert p6_total == 25


def test_deep_page_jump_uses_deferred_join_then_keyset(perf_env):
    with Session(perf_env.engine) as session:
        expected_ids = [
            row.internal_record_id
            for row in session.execute(
                select(_G2PRegisterPerfPerson)
                .where(_G2PRegisterPerfPerson.record_status == "ACTIVE")
                .order_by(
                    _G2PRegisterPerfPerson.last_approved_at.desc(),
                    _G2PRegisterPerfPerson.internal_record_id.asc(),
                )
            ).scalars().all()
        ]

    # Jump directly to deep page 4 without visiting pages 1-3: uses deferred join (ID-only OFFSET + IN).
    perf_env.executed_sql.clear()
    p4_rows, p4_total = _search(perf_env, page=4, page_size=5)
    assert [r.internal_record_id for r in p4_rows] == expected_ids[15:20]
    assert p4_total == 25
    offset_stmts = _offset_queries(perf_env.executed_sql)
    assert len(offset_stmts) == 1
    assert "internal_record_id" in offset_stmts[0]
    assert "first_name" not in offset_stmts[0].split("FROM")[0]
    assert any(" IN (" in s.upper() for s, _p in perf_env.executed_sql)

    # Next sequential page (Page 5) after deep jump uses keyset seek (0 OFFSET, 0 COUNT).
    perf_env.executed_sql.clear()
    p5_rows, p5_total = _search(perf_env, page=5, page_size=5)
    assert [r.internal_record_id for r in p5_rows] == expected_ids[20:25]
    assert p5_total == 25
    assert _offset_queries(perf_env.executed_sql) == []
    assert _count_queries(perf_env.executed_sql) == []
    assert len(_keyset_queries(perf_env.executed_sql)) == 1


def test_custom_sort_preserves_order_across_pages(perf_env):
    with Session(perf_env.engine) as session:
        expected_asc = [
            row.internal_record_id
            for row in session.execute(
                select(_G2PRegisterPerfPerson)
                .where(_G2PRegisterPerfPerson.record_status == "ACTIVE")
                .order_by(_G2PRegisterPerfPerson.first_name.asc(), _G2PRegisterPerfPerson.internal_record_id.asc())
            ).scalars().all()
        ]

    p1_rows, p1_total = _search(perf_env, page=1, page_size=7, sort_by="first_name")
    p2_rows, p2_total = _search(perf_env, page=2, page_size=7, sort_by="first_name")
    assert p1_total == 25 and p2_total == 25
    assert [r.internal_record_id for r in p1_rows] == expected_asc[0:7]
    assert [r.internal_record_id for r in p2_rows] == expected_asc[7:14]


def test_search_filters_and_explicit_record_status_preserved(perf_env):
    # Filter by region=NORTH (13 active odd records)
    p1_rows, total = _search(perf_env, filter_by={"region": {"eq": "NORTH"}}, page=1, page_size=5)
    assert total == 13
    assert all(
        any(df.field_name == "region" and df.value == "NORTH" for df in (r.display_fields or []))
        for r in p1_rows
    )

    # Explicit record_status=INACTIVE overrides default ACTIVE filter (2 rows, 0 COUNT queries).
    perf_env.executed_sql.clear()
    inactive_rows, inactive_total = _search(
        perf_env, filter_by={"record_status": {"eq": "INACTIVE"}}, page=1, page_size=5
    )
    assert inactive_total == 2
    assert {r.internal_record_id for r in inactive_rows} == {"inactive-1", "inactive-2"}
    assert _count_queries(perf_env.executed_sql) == []


def test_data_policy_filters_and_cache_isolation(perf_env):
    south_policy = [
        {
            "policy_id": "pol-south",
            "policy_mnemonic": "DP_SOUTH",
            "policy_target": "REGISTER_RECORD",
            "register_id": "reg-perf",
            "policy_type": "ALLOW",
            "policy_filter_expression": {
                "type": "CONDITION",
                "field_id": "region",
                "operator": "eq",
                "value": "SOUTH",
            },
        }
    ]
    north_policy = [
        {
            "policy_id": "pol-north",
            "policy_mnemonic": "DP_NORTH",
            "policy_target": "REGISTER_RECORD",
            "register_id": "reg-perf",
            "policy_type": "ALLOW",
            "policy_filter_expression": {
                "type": "CONDITION",
                "field_id": "region",
                "operator": "eq",
                "value": "NORTH",
            },
        }
    ]

    south_p1, south_total = _search(perf_env, page=1, page_size=5, data_policies=south_policy)
    north_p1, north_total = _search(perf_env, page=1, page_size=5, data_policies=north_policy)
    assert south_total == 12
    assert north_total == 13
    assert all(
        any(df.field_name == "region" and df.value == "SOUTH" for df in (r.display_fields or []))
        for r in south_p1
    )
    assert all(
        any(df.field_name == "region" and df.value == "NORTH" for df in (r.display_fields or []))
        for r in north_p1
    )


def test_controller_service_api_response_backward_compatibility(perf_env, monkeypatch):
    monkeypatch.setattr(
        G2PRegisterService,
        "get_component",
        classmethod(lambda cls, *a, **k: perf_env.service),
    )

    controller_service = G2PRegisterDataControllerService()
    request = SearchRegisterRequest(
        request_header=G2PRequestHeader(
            sender_app_mnemonic="staff-ui",
            sender_app_url="http://localhost:3000",
            request_id="req-1",
            request_timestamp=datetime(2026, 1, 1, 0, 0, 0),
        ),
        request_body=SearchRegisterRequestBody(
            request_payload=SearchRegisterRequestPayload(register_id="reg-perf"),
            pagination_request=G2PPaginationRequest(
                current_page=2,
                page_size=5,
                search_text="",
                sort_by=None,
                filter_by=None,
            ),
        ),
    )

    results, total_items, number_of_pages = asyncio.run(
        controller_service.search_in_a_register(request)
    )
    assert total_items == 25
    assert number_of_pages == 5
    assert len(results) == 5

    response_body = SearchResultsResponseBody(
        pagination_response=G2PPaginationResponse(
            number_of_items=total_items,
            number_of_pages=number_of_pages,
        ),
        response_payload=results,
    )
    assert response_body.pagination_response.number_of_items == 25
    assert response_body.pagination_response.number_of_pages == 5
    assert all(item.internal_record_id and item.last_approved_at for item in response_body.response_payload)
