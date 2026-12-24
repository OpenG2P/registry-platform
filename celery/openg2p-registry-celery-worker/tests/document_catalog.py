"""An in-memory g2p_registry_documents catalog for worker tests."""

from datetime import datetime

from openg2p_registry_core.models import G2PRegistryDocument
from openg2p_registry_core.models.enum import DocumentBucket
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

PARTNER_ID = "PARTNER_COOP_1"


async def catalog_session(*documents):
    """A session over a catalog holding ``(document_id, created_by, bucket)`` rows."""
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        await conn.run_sync(lambda sync: G2PRegistryDocument.__table__.create(sync))
    session = async_sessionmaker(engine, expire_on_commit=False)()
    for document_id, created_by, bucket in documents:
        session.add(
            G2PRegistryDocument(
                document_id=document_id,
                document_store_id=f"store-{document_id}",
                bucket=bucket,
                source_filename=f"{document_id}.pdf",
                created_by=created_by,
                created_at=datetime(2026, 12, 23),
            )
        )
    await session.commit()
    return engine, session


OWN = ("d-own", f"partner:{PARTNER_ID}", DocumentBucket.DOCUMENTS)
OTHER_PARTNER = ("d-other", "partner:PARTNER_COOP_2", DocumentBucket.DOCUMENTS)
OWN_TEMPLATE = ("d-template", f"partner:{PARTNER_ID}", DocumentBucket.TEMPLATES)
