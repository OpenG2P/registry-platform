"""Fixtures for activity register tests against a real PostgreSQL.

Run on their own (the unit tests in tests/ stub core modules for the whole run):

    pytest tests_integration/activity

Set ACTIVITY_TEST_DB_URL (default postgresql+asyncpg://postgres:postgres@localhost:55432/registry_test)
to a disposable database; the public schema is dropped and recreated. Tests are
skipped when the database is not reachable.

Master Data is read the way MASTER_DATA_READ_MODE says (default ``api``):

* ``api`` — through the catalogue API client, against an in-memory stand-in for
  MDS (openg2p_registry_core.testing.master_data_stub) holding the same lists and
  geography as the tables below;
* ``db``  — directly from MDS's tables, created in this same test database.

    MASTER_DATA_READ_MODE=db pytest tests_integration/activity

    docker run -d --name rp-activity-pg -e POSTGRES_PASSWORD=postgres \\
        -e POSTGRES_DB=registry_test -p 55432:5432 postgres:16
"""

import os
import sys
import types
from datetime import date

import pytest
import pytest_asyncio
from sqlalchemy import Date, Numeric, String, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.orm import Mapped, mapped_column

from openg2p_fastapi_common.context import dbengine

DB_URL = os.environ.get(
    "ACTIVITY_TEST_DB_URL", "postgresql+asyncpg://postgres:postgres@localhost:55432/registry_test"
)
READ_MODE = os.environ.get("MASTER_DATA_READ_MODE", "api").strip().lower()

# Master Data's data for these tests: the same rows go into MDS's current-state
# tables (db mode) and into the catalogue stand-in (api mode).
# A small country: XK > R1 Alpha > Z1 North (W1 Lake, W2 Hill) and Z2 South (W3 Plain).
GEO_LEVELS = [
    {"level_id": "l0", "level_mnemonic": "country", "parent_level_id": None},
    {"level_id": "l1", "level_mnemonic": "region", "parent_level_id": "l0"},
    {"level_id": "l2", "level_mnemonic": "zone", "parent_level_id": "l1"},
    {"level_id": "l3", "level_mnemonic": "woreda", "parent_level_id": "l2"},
]
GEO_VALUES = [
    {"level_value_id": v, "level_id": lvl, "level_value_mnemonic": name, "parent_level_value_id": parent}
    for v, lvl, name, parent in (
        ("XK", "l0", "Kamuntu", None), ("R1", "l1", "Alpha", "XK"), ("Z1", "l2", "North", "R1"),
        ("Z2", "l2", "South", "R1"), ("W1", "l3", "Lake", "Z1"), ("W2", "l3", "Hill", "Z1"),
        ("W3", "l3", "Plain", "Z2"),
    )
]
ATTRIBUTES = [{"attribute_id": "attr-crop", "attribute_code": "CROP", "attribute_display": "Crop",
               "is_hierarchical": False}]
ATTRIBUTE_VALUES = [
    {"value_id": f"val-{code}", "attribute_id": "attr-crop", "value_code": code, "value_display": display,
     "sort_order": 0}
    for code, display in (("TEFF", "Teff"), ("MAIZE", "Maize"))
]

# ---------------------------------------------------------------- test extension

from openg2p_registry_core.models import G2PActivity, G2PActivityProjection, G2PGeo, G2PRegister  # noqa: E402
from openg2p_registry_core.services import ActivityAggregateResult, G2PActivityDomainService  # noqa: E402


class G2PActivityFieldWork(G2PActivity):
    __tablename__ = "g2p_activity_field_works"
    __table_args__ = {"extend_existing": True}

    plot_id: Mapped[str] = mapped_column(String, nullable=True, index=True)
    season: Mapped[str] = mapped_column(String, nullable=True)
    crop: Mapped[str] = mapped_column(String, nullable=True)
    area_ha: Mapped[float] = mapped_column(Numeric, nullable=True)
    event_date: Mapped[date] = mapped_column(Date, nullable=True)
    woreda: Mapped[str] = mapped_column(String, nullable=True)


class G2PActivityProjectionFieldWork(G2PActivityProjection):
    __tablename__ = "g2p_activity_projection_field_works"
    __table_args__ = {"extend_existing": True}

    plot_id: Mapped[str] = mapped_column(String, nullable=True)
    season: Mapped[str] = mapped_column(String, nullable=True)
    stage: Mapped[str] = mapped_column(String, nullable=True)
    area_sown_ha: Mapped[float] = mapped_column(Numeric, nullable=True)
    woreda: Mapped[str] = mapped_column(String, nullable=True)


class G2PActivityDomainServiceFieldWork(G2PActivityDomainService):
    def build_context(self, activity_type, subject_type, subject_id, payload):
        if payload.get("plot_id") and payload.get("season"):
            return {
                "context_key": f"{payload['plot_id']}|{payload['season']}",
                "context_type": "PLOT_SEASON",
                "subject_type": subject_type,
                "subject_id": subject_id,
                "attributes": {"plot_id": payload["plot_id"], "season": payload["season"]},
                "replaces_context_id": payload.get("replaces"),
            }
        return None

    async def sample_activities(self, register):
        from datetime import datetime

        from openg2p_registry_core.schemas.activity import ActivityInput
        from openg2p_registry_core.services import SampleStep

        def step(kind, key, days_ago, **payload):
            # Long ago on purpose: samples may predate the type's backdating limit.
            return ActivityInput(
                register_mnemonic="FieldWork", activity_type=kind, idempotency_key=f"sample:{key}",
                occurred_at=datetime(2020, 1, 1), subject_type="PERSON_ID", subject_id="P-S1",
                payload={"plot_id": "LND-S1", "season": "MEHER", **payload},
            )

        return [
            SampleStep(step("PLANNED", "plan", 400)),
            SampleStep(step("SOWN", "sow", 300, crop="TEFF", area_ha=1.0, woreda="W1"), verify=True,
                       correction={"reason": "Sample: area remeasured", "payload": {"area_ha": 1.2}}),
        ]

    def project(self, context, activities):
        stage = activities[-1].activity_type
        sown = [a for a in activities if a.activity_type == "SOWN"]
        return {
            "plot_id": (context.attributes or {}).get("plot_id"),
            "season": (context.attributes or {}).get("season"),
            "stage": stage,
            "area_sown_ha": sown[-1].area_ha if sown else None,
            "woreda": activities[-1].woreda,
        }

    async def resolve_external_reference(self, rule, value):
        if value.startswith("DOWN-"):
            return None
        return {"found": value.startswith("LND-")}

    async def enrich(self, session, register, activity):
        if activity.activity_type == "SOWN":
            return {"rainfall_mm": 42, "plot": activity.payload.get("plot_id")}
        return None

    async def aggregate(self, session, register, activity, event_type):
        # A subject's total area sown per season, recomputed from current SOWN activities.
        from sqlalchemy import func, select
        from openg2p_registry_core.services.g2p_activity_rule_service import active_filter

        if activity.activity_type != "SOWN" or not activity.subject_id:
            return []
        model = register.activity_model
        season = activity.payload.get("season")
        total = (
            await session.execute(
                select(func.coalesce(func.sum(model.area_ha), 0)).where(
                    model.activity_type == "SOWN", model.subject_id == activity.subject_id,
                    model.payload["season"].astext == season, active_filter(model),
                )
            )
        ).scalar()
        return [
            ActivityAggregateResult(
                subject_type=activity.subject_type or "PERSON_ID", subject_id=activity.subject_id,
                aggregate_type="AREA_SOWN", period_key=season, aggregate_value={"area_sown_ha": total},
            )
        ]


# Two record registers in the same instance: a person and the person's parcels,
# for activities whose subject is a local record.
class G2PRegisterTestPerson(G2PRegister, G2PGeo):
    __tablename__ = "g2p_register_test_persons"
    __table_args__ = {"extend_existing": True}


class G2PRegisterTestParcel(G2PRegister, G2PGeo):
    __tablename__ = "g2p_register_test_parcels"
    __table_args__ = {"extend_existing": True}


extensions = types.ModuleType("openg2p_registry_extensions")
register_domain = types.ModuleType("openg2p_registry_extensions.register_domain")
models_module = types.ModuleType("openg2p_registry_extensions.register_domain.models")
services_module = types.ModuleType("openg2p_registry_extensions.register_domain.services")
models_module.G2PActivityFieldWork = G2PActivityFieldWork
models_module.G2PActivityProjectionFieldWork = G2PActivityProjectionFieldWork
models_module.G2PRegisterTestPerson = G2PRegisterTestPerson
models_module.G2PRegisterTestParcel = G2PRegisterTestParcel
services_module.G2PActivityDomainServiceFieldWork = G2PActivityDomainServiceFieldWork
sys.modules.update(
    {
        "openg2p_registry_extensions": extensions,
        "openg2p_registry_extensions.register_domain": register_domain,
        "openg2p_registry_extensions.register_domain.models": models_module,
        "openg2p_registry_extensions.register_domain.services": services_module,
    }
)

REGISTER_ID = "reg-fieldwork"
PERSON_REGISTER_ID = "reg-test-person"
PARCEL_REGISTER_ID = "reg-test-parcel"

SOWN_SCHEMA = {
    "type": "object",
    "required": ["plot_id", "season", "crop", "area_ha"],
    "properties": {
        "plot_id": {"type": "string"},
        "season": {"type": "string", "enum": ["MEHER", "BELG"]},
        "crop": {"type": "string"},
        "area_ha": {"type": "number", "exclusiveMinimum": 0, "maximum": 1000},
        "event_date": {"type": "string", "format": "date"},
        "woreda": {"type": "string"},
    },
}


async def _prepare_database():
    engine = create_async_engine(DB_URL)
    try:
        async with engine.begin() as conn:
            await conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
            await conn.execute(text("CREATE SCHEMA public"))
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
    except Exception:
        await engine.dispose()
        return None
    dbengine.set(engine)
    # Code lists are read from Master Data, not from the registry. Point the
    # master-data engine at this same test database and give it MDS's two
    # code-list tables, so the attribute check runs against a real query.
    import openg2p_registry_core.engine as registry_engine

    registry_engine._engines = {"db_engine_master_data": engine}

    from openg2p_registry_core.models import (
        G2PActivityContext,
        G2PActivityContextStatusChange,
        G2PActivityIdempotencyKey,
        G2PActivityIndicator,
        G2PActivityOdkFailure,
        G2PActivityOdkForm,
        G2PActivityOutbox,
        G2PActivityPeriodLock,
        G2PActivityTemporaryReference,
        G2PActivityType,
        G2PActivityTypeSchema,
        G2PActivityEnrichment,
        G2PActivityAggregate,
        G2PActivityAggregateHistory,
        G2PActivityParticipant,
        G2PRegisterDefinition,
    )
    from openg2p_registry_core.services import G2PActivityPartitionService

    for model in (
        G2PRegisterDefinition,
        G2PActivityType,
        G2PActivityContext,
        G2PActivityContextStatusChange,
        G2PActivityPeriodLock,
        G2PActivityIdempotencyKey,
        G2PActivityOutbox,
        G2PActivityTemporaryReference,
        G2PActivityIndicator,
        G2PActivityOdkForm,
        G2PActivityOdkFailure,
        G2PActivityTypeSchema,
        G2PActivityEnrichment,
        G2PActivityAggregate,
        G2PActivityAggregateHistory,
        G2PActivityParticipant,
        G2PRegisterTestPerson,
        G2PRegisterTestParcel,
    ):
        await model.create_migrate()
    partitions = G2PActivityPartitionService()
    await partitions.ensure_activity_type_versioning()
    await partitions.ensure_activity_table(G2PActivityFieldWork)
    await partitions.ensure_projection_table(G2PActivityProjectionFieldWork)

    async with engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO g2p_register_definitions (register_id, register_mnemonic, register_subject, "
                "register_purpose, functional_id_generation_required, has_image, dedup_is_enabled, "
                "completion_score_required, outgest_applicable, requires_registrant_authentication) "
                "VALUES (:id, 'FieldWork', 'Field work', 'ACTIVITY', false, false, false, false, false, false)"
            ),
            {"id": REGISTER_ID},
        )
        for register_id, mnemonic, purpose, master in (
            (PERSON_REGISTER_ID, "TestPerson", "REGISTER", None),
            (PARCEL_REGISTER_ID, "TestParcel", "TABLE", PERSON_REGISTER_ID),
        ):
            await conn.execute(
                text(
                    "INSERT INTO g2p_register_definitions (register_id, register_mnemonic, register_subject, "
                    "register_purpose, master_register_id, functional_id_generation_required, has_image, "
                    "dedup_is_enabled, completion_score_required, outgest_applicable, "
                    "requires_registrant_authentication) "
                    "VALUES (:id, :m, :m, :p, :master, false, false, false, false, false, false)"
                ),
                {"id": register_id, "m": mnemonic, "p": purpose, "master": master},
            )
        # Master Data's geography tables (see GEO_LEVELS / GEO_VALUES).
        await conn.execute(text("CREATE TABLE g2p_geo_levels (level_id varchar PRIMARY KEY, "
                                "level_mnemonic varchar, parent_level_id varchar)"))
        await conn.execute(text("CREATE TABLE g2p_geo_level_values (level_value_id varchar PRIMARY KEY, "
                                "level_id varchar, level_value_mnemonic varchar, parent_level_value_id varchar)"))
        await conn.execute(text("INSERT INTO g2p_geo_levels VALUES (:level_id, :level_mnemonic, :parent_level_id)"),
                           GEO_LEVELS)
        await conn.execute(text("INSERT INTO g2p_geo_level_values VALUES (:level_value_id, :level_id, "
                                ":level_value_mnemonic, :parent_level_value_id)"), GEO_VALUES)
        now = "now() AT TIME ZONE 'utc'"
        await conn.execute(
            text(
                "INSERT INTO g2p_register_test_persons (internal_record_id, functional_record_id, record_name, "
                f"created_by, created_at, last_approved_at, last_approved_by, record_status, "
                f"geo_lowest_level_value_id) VALUES "
                f"('person-1', 'P-1', 'Almaz', 't', {now}, {now}, 't', 'ACTIVE', 'W2'), "
                f"('person-2', 'P-2', 'Bekele', 't', {now}, {now}, 't', 'ACTIVE', NULL)"
            )
        )
        await conn.execute(
            text(
                "INSERT INTO g2p_register_test_parcels (internal_record_id, link_internal_record_id, record_name, "
                f"created_by, created_at, last_approved_at, last_approved_by, record_status, "
                f"geo_lowest_level_value_id) VALUES "
                f"('parcel-1', 'person-1', 'Parcel one', 't', {now}, {now}, 't', 'ACTIVE', NULL), "
                f"('parcel-2', 'person-2', 'Parcel two', 't', {now}, {now}, 't', 'ACTIVE', 'W3')"
            )
        )
        await conn.execute(
            text(
                "CREATE TABLE g2p_attributes (attribute_id varchar PRIMARY KEY, attribute_code varchar NOT NULL, "
                "attribute_display varchar NOT NULL, is_hierarchical boolean NOT NULL DEFAULT false)"
            )
        )
        await conn.execute(
            text(
                "CREATE TABLE g2p_attribute_values (value_id varchar PRIMARY KEY, attribute_id varchar NOT NULL, "
                "value_code varchar NOT NULL, value_display varchar NOT NULL, parent_value_id varchar, "
                "sort_order integer NOT NULL DEFAULT 0)"
            )
        )
        await conn.execute(
            text(
                "INSERT INTO g2p_attributes (attribute_id, attribute_code, attribute_display, is_hierarchical) "
                "VALUES (:attribute_id, :attribute_code, :attribute_display, :is_hierarchical)"
            ),
            ATTRIBUTES,
        )
        await conn.execute(
            text(
                "INSERT INTO g2p_attribute_values (value_id, attribute_id, value_code, value_display, sort_order) "
                "VALUES (:value_id, :attribute_id, :value_code, :value_display, :sort_order)"
            ),
            ATTRIBUTE_VALUES,
        )
    use_master_data(READ_MODE)
    return engine


def use_master_data(mode: str):
    """Read Master Data the given way; in api mode through a fresh stand-in. Returns the stand-in (or None)."""
    from openg2p_registry_core.config import Settings
    from openg2p_registry_core.helpers.master_data_client import set_master_data_client
    from openg2p_registry_core.testing.master_data_stub import stub_from_tables

    Settings.get_config(strict=False).master_data_read_mode = mode
    if mode != "api":
        set_master_data_client(None)
        return None
    stub = stub_from_tables(ATTRIBUTES, ATTRIBUTE_VALUES, GEO_LEVELS, GEO_VALUES)
    set_master_data_client(stub.client(poll_seconds=0))
    return stub


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def database():
    engine = await _prepare_database()
    if engine is None:
        pytest.skip(f"PostgreSQL not reachable at {DB_URL}")
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture(loop_scope="session")
async def activity_types(database):
    """(Re)seed activity types for each test and clear activity data."""
    from openg2p_registry_core.services import G2PActivityReferenceService

    async with database.begin() as conn:
        for table in (
            "g2p_activity_field_works",
            "g2p_activity_projection_field_works",
            "g2p_activity_contexts",
            "g2p_activity_context_status_changes",
            "g2p_activity_idempotency_keys",
            "g2p_activity_outbox",
            "g2p_activity_period_locks",
            "g2p_activity_temporary_references",
            "g2p_activity_types",
            "g2p_activity_indicators",
            "g2p_activity_odk_forms",
            "g2p_activity_odk_failures",
            "g2p_activity_type_schemas",
            "g2p_activity_enrichments",
            "g2p_activity_aggregates",
            "g2p_activity_aggregate_history",
            "g2p_activity_participants",
        ):
            # TRUNCATE bypasses the append-only row trigger, as intended for tests.
            await conn.execute(text(f"TRUNCATE {table}"))
        await conn.execute(
            text(
                "INSERT INTO g2p_activity_types (activity_type_id, register_id, activity_type, display_name, "
                "payload_schema, requires_context, is_repeatable, uniqueness_fields, requires_prior_types, "
                "sequence_enforcement, due_rule, max_backdate_days, allow_future_dated, requires_verification, "
                "reference_rules, ethiopian_date_fields, is_active) VALUES "
                "('t-planned', :r, 'PLANNED', 'Planned', NULL, true, false, NULL, NULL, 'WARN', NULL, 365, false, "
                " false, NULL, NULL, true),"
                "('t-sown', :r, 'SOWN', 'Sown', CAST(:sown_schema AS JSONB), true, true, CAST('[\"crop\"]' AS JSONB), "
                " CAST('[\"PLANNED\"]' AS JSONB), 'WARN', NULL, 365, false, true, CAST(:sown_refs AS JSONB), "
                " CAST('[\"event_date\"]' AS JSONB), true),"
                "('t-harvested', :r, 'HARVESTED', 'Harvested', NULL, true, false, NULL, CAST('[\"SOWN\"]' AS JSONB), "
                " 'BLOCK', CAST('{\"after_type\": \"SOWN\", \"min_days\": 90, \"max_days\": 150}' AS JSONB), 365, "
                " false, false, NULL, NULL, true),"
                "('t-note', :r, 'NOTE', 'Note', NULL, false, true, NULL, NULL, 'WARN', NULL, NULL, false, false, "
                " NULL, NULL, true)"
            ),
            {
                "r": REGISTER_ID,
                "sown_schema": __import__("json").dumps(SOWN_SCHEMA),
                "sown_refs": __import__("json").dumps(
                    {
                        "crop": {"kind": "ATTRIBUTE", "attribute": "CROP", "mode": "STRICT"},
                        "plot_id": {
                            "kind": "EXTERNAL",
                            "system": "land-registry.parcel",
                            "mode": "LENIENT",
                            "temporary_prefix": "TMP-",
                        },
                        # Where the sowing happened (checked by the geo tests, not here).
                        "woreda": {"kind": "GEO", "mode": "NONE", "location": True},
                    }
                ),
            },
        )
    # Fresh caches per test (attribute labels are cached).
    G2PActivityReferenceService.get_component  # noqa: B018
    yield


@pytest.fixture
def service(database):
    from openg2p_registry_core.services import G2PActivityService

    svc = G2PActivityService()
    svc.references._cache._values.clear()
    return svc
