import asyncio
from datetime import datetime

import pytest
from sqlalchemy import Column, String, Table, insert, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

from openg2p_registry_core.errors import G2PRegistryErrorCodes, G2PRegistryException
from openg2p_registry_core.models import (
    G2PIntakeFormSubmissionDocument,
    G2PRegisterChangeRequestDocument,
    G2PRegisterChangeRequestPayload,
    G2PRegisterDocumentHistory,
    G2PRegisterSectionDocument,
    G2PRegistryDocument,
)
from openg2p_registry_core.services import G2PDocumentService
from openg2p_registry_core.services import g2p_document_service as document_module

PARTNER = "partner:coop-1"


@compiles(UUID, "sqlite")
def _uuid_on_sqlite(type_, compiler, **kw):
    return "CHAR(36)"

TABLES = [
    G2PRegistryDocument.__table__,
    G2PIntakeFormSubmissionDocument.__table__,
    G2PRegisterChangeRequestDocument.__table__,
    G2PRegisterSectionDocument.__table__,
    G2PRegisterDocumentHistory.__table__,
    G2PRegisterChangeRequestPayload.__table__,
]


class _Handler:
    def __init__(self):
        self.deleted = []

    def delete(self, document_store_id, bucket):
        self.deleted.append(document_store_id)


@pytest.fixture
def env(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite://")
    session_maker = async_sessionmaker(engine, expire_on_commit=False)
    register_table = Table(
        "g2p_register_test_farmers",
        G2PRegistryDocument.metadata,
        Column("internal_record_id", String, primary_key=True),
        Column("record_image_document_id", String),
        extend_existing=True,
    )

    async def setup():
        async with engine.begin() as conn:
            await conn.run_sync(
                lambda sync: G2PRegistryDocument.metadata.create_all(sync, tables=[*TABLES, register_table])
            )

    asyncio.run(setup())
    handler = _Handler()
    monkeypatch.setattr(document_module, "get_async_session_maker", lambda: session_maker)
    monkeypatch.setattr(document_module, "get_document_handler", lambda: handler)
    monkeypatch.setattr(
        G2PRegistryDocument.metadata,
        "tables",
        {table.name: table for table in [*TABLES, register_table]},
    )
    yield session_maker, handler, register_table
    G2PRegistryDocument.metadata.remove(register_table)
    asyncio.run(engine.dispose())


def _run(coroutine):
    return asyncio.run(coroutine)


async def _add_documents(session_maker, *rows):
    async with session_maker() as session:
        for document_id, created_by in rows:
            session.add(
                G2PRegistryDocument(
                    document_id=document_id,
                    document_store_id=f"store-{document_id}",
                    bucket="documents",
                    source_filename=f"{document_id}.pdf",
                    created_by=created_by,
                    created_at=datetime(2026, 12, 23),
                )
            )
        await session.commit()


async def _catalog_ids(session_maker):
    async with session_maker() as session:
        return set((await session.execute(select(G2PRegistryDocument.document_id))).scalars())


def test_deletes_own_unreferenced_documents(env):
    session_maker, handler, _ = env
    _run(_add_documents(session_maker, ("d1", PARTNER), ("d2", PARTNER)))

    result = _run(G2PDocumentService().delete_unreferenced_documents(["d1", "d2"], PARTNER))

    assert result.deleted_document_ids == ["d1", "d2"]
    assert _run(_catalog_ids(session_maker)) == set()
    assert handler.deleted == ["store-d1", "store-d2"]


@pytest.mark.parametrize("owner", ["partner:coop-2", "staff-user"])
def test_refuses_documents_uploaded_by_someone_else(env, owner):
    session_maker, handler, _ = env
    _run(_add_documents(session_maker, ("d1", PARTNER), ("d2", owner)))

    with pytest.raises(G2PRegistryException) as raised:
        _run(G2PDocumentService().delete_unreferenced_documents(["d1", "d2"], PARTNER))

    assert raised.value.code == G2PRegistryErrorCodes.DOCUMENT_NOT_FOUND.value[1]
    assert _run(_catalog_ids(session_maker)) == {"d1", "d2"}
    assert handler.deleted == []


async def _link(session_maker, reference):
    async with session_maker() as session:
        session.add(reference)
        await session.commit()


@pytest.mark.parametrize("reference", [
    lambda: G2PIntakeFormSubmissionDocument(
        submission_id="5f1d2c3a-0000-4000-8000-000000000001", document_id="d1", section_id="s", label="l"
    ),
    lambda: G2PRegisterChangeRequestDocument(change_request_id="cr-1", document_id="d1", section_id="s", label="l"),
    lambda: G2PRegisterSectionDocument(internal_record_id="r-1", document_id="d1", section_id="s", label="l"),
    lambda: G2PRegisterChangeRequestPayload(
        change_request_id="cr-2",
        change_payload=[{"internal_record_id": "r-1", "documents": [{"document_id": "d1", "label": "l"}]}],
    ),
])
def test_refuses_referenced_documents(env, reference):
    session_maker, handler, _ = env
    _run(_add_documents(session_maker, ("d1", PARTNER), ("d2", PARTNER)))
    _run(_link(session_maker, reference()))

    with pytest.raises(G2PRegistryException) as raised:
        _run(G2PDocumentService().delete_unreferenced_documents(["d1", "d2"], PARTNER))

    assert raised.value.code == G2PRegistryErrorCodes.DOCUMENT_IN_USE.value[1]
    assert "d1" in raised.value.message and "d2" not in raised.value.message
    assert _run(_catalog_ids(session_maker)) == {"d1", "d2"}
    assert handler.deleted == []


def test_refuses_document_used_as_record_image(env):
    session_maker, handler, register_table = env
    _run(_add_documents(session_maker, ("d1", PARTNER)))

    async def set_image():
        async with session_maker() as session:
            await session.execute(
                insert(register_table).values(internal_record_id="r-1", record_image_document_id="d1")
            )
            await session.commit()

    _run(set_image())

    with pytest.raises(G2PRegistryException) as raised:
        _run(G2PDocumentService().delete_unreferenced_documents(["d1"], PARTNER))
    assert raised.value.code == G2PRegistryErrorCodes.DOCUMENT_IN_USE.value[1]


def test_get_owned_documents_answers_missing_and_foreign_alike(env):
    session_maker, _, _ = env
    _run(_add_documents(session_maker, ("d1", PARTNER), ("d2", "partner:coop-2")))
    service = G2PDocumentService()

    errors = []
    for document_id in ("d2", "d-none"):
        with pytest.raises(G2PRegistryException) as raised:
            _run(service.get_owned_documents([document_id], PARTNER))
        errors.append(raised.value.code)

    assert errors == [G2PRegistryErrorCodes.DOCUMENT_NOT_FOUND.value[1]] * 2
