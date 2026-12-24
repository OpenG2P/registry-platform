import io
import logging
from datetime import datetime
from typing import Iterable, List, Optional

from fastapi import UploadFile
from openg2p_fastapi_common.context import get_async_session_maker
from openg2p_fastapi_common.service import BaseService
from sqlalchemy import Text, cast, delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import G2PRegistryErrorCodes, G2PRegistryException
from ..models.enum import DocumentBucket, DocumentHistoryEventTypeEnum
from ..helpers.document import get_document_handler
from ..helpers.file_validation import validate_file_bytes
from ..helpers.file_validation_profiles import get_upload_validation_profile
from ..config import Settings
from ..models import (
    G2PIntakeFormSubmissionDocument,
    G2PRegisterChangeRequestDocument,
    G2PRegisterChangeRequestPayload,
    G2PRegisterDocumentHistory,
    G2PRegisterSectionDocument,
    G2PRegistryDocument,
)
from ..schemas import (
    ChangeRequestDocumentsData,
    DeleteDocumentsData,
    DocumentAttachment,
    DocumentData,
    DocumentsData,
    IntakeFormDocumentsData,
    SectionDocumentsData,
)

_logger = logging.getLogger("g2p-document-service")
_config = Settings.get_config(strict=False)


def partner_document_owner(partner_id: str) -> str:
    """``created_by`` of a document a partner uploaded; ``partner_id`` is the
    Partner Management id that ingest records for the same partner."""
    return f"partner:{partner_id}"


class G2PDocumentService(BaseService):
    """
    Single entry point for document handling: object storage (through the
    DocumentHandler factory) plus the g2p_registry_documents catalog and its
    junction tables.
    """

    # =========================================================================
    # Upload / Get / Delete
    # =========================================================================

    async def upload_documents(
        self,
        documents: List[UploadFile],
        bucket: DocumentBucket,
        created_by: str,
    ) -> DocumentsData:
        handler = get_document_handler()
        session_maker = get_async_session_maker()
        async with session_maker() as session:
            uploaded: list[DocumentData] = []
            for document in documents:
                document_content = await document.read()
                profile = get_upload_validation_profile(bucket, _config)
                if profile is not None:
                    validation = validate_file_bytes(
                        document_content,
                        profile,
                        filename=document.filename,
                    )
                    content_type = validation.mime_type
                else:
                    content_type = document.content_type or "application/octet-stream"
                document_store_id = handler.upload(
                    data=io.BytesIO(document_content),
                    length=len(document_content),
                    bucket=bucket,
                    content_type=content_type,
                )
                document_row = G2PRegistryDocument(
                    document_store_id=document_store_id,
                    bucket=bucket,
                    source_filename=document.filename,
                    created_by=created_by,
                )
                session.add(document_row)
                await session.flush()

                uploaded.append(self._to_document_data(document_row, with_url=True))

            await session.commit()
            return DocumentsData(documents=uploaded)

    async def get_documents(self, document_ids: List[str]) -> DocumentsData:
        session_maker = get_async_session_maker()
        async with session_maker() as session:
            rows = await self._get_document_rows(session, document_ids)
            return DocumentsData(
                documents=[self._to_document_data(row, with_url=True) for row in rows]
            )

    async def delete_documents(self, document_ids: List[str]) -> DeleteDocumentsData:
        """
        Hard-cascade delete: removes the stored objects, the catalog rows and
        every reference in the junction/history tables.
        """
        handler = get_document_handler()
        session_maker = get_async_session_maker()
        async with session_maker() as session:
            rows = await self._get_document_rows(session, document_ids)

            for row in rows:
                handler.delete(row.document_store_id, row.bucket)

            await session.execute(
                delete(G2PRegisterChangeRequestDocument).where(
                    G2PRegisterChangeRequestDocument.document_id.in_(document_ids)
                )
            )
            await session.execute(
                delete(G2PIntakeFormSubmissionDocument).where(
                    G2PIntakeFormSubmissionDocument.document_id.in_(document_ids)
                )
            )
            await session.execute(
                delete(G2PRegisterSectionDocument).where(
                    G2PRegisterSectionDocument.document_id.in_(document_ids)
                )
            )
            await session.execute(
                delete(G2PRegisterDocumentHistory).where(
                    G2PRegisterDocumentHistory.document_id.in_(document_ids)
                )
            )
            await session.execute(
                delete(G2PRegistryDocument).where(
                    G2PRegistryDocument.document_id.in_(document_ids)
                )
            )
            await session.commit()

            return DeleteDocumentsData(
                deleted_document_ids=[row.document_id for row in rows]
            )

    async def delete_unreferenced_documents(
        self, document_ids: List[str], created_by: str
    ) -> DeleteDocumentsData:
        """Delete documents ``created_by`` uploaded that nothing refers to yet.

        All or nothing: an id that is unknown, uploaded by someone else, or
        referenced anywhere (see ``find_referenced_document_ids``) fails the call.
        """
        document_ids = list(dict.fromkeys(document_ids))
        session_maker = get_async_session_maker()
        async with session_maker() as session:
            await self.validate_documents_owned(session, document_ids, created_by)
            rows = (
                await session.execute(
                    select(G2PRegistryDocument)
                    .where(G2PRegistryDocument.document_id.in_(document_ids))
                    .with_for_update()
                )
            ).scalars().all()
            referenced = await self.find_referenced_document_ids(session, document_ids)
            if referenced:
                raise G2PRegistryException(
                    code=G2PRegistryErrorCodes.DOCUMENT_IN_USE.value[1],
                    message=f"{G2PRegistryErrorCodes.DOCUMENT_IN_USE.value[0]}: {sorted(referenced)}",
                )
            await session.execute(
                delete(G2PRegistryDocument).where(G2PRegistryDocument.document_id.in_(document_ids))
            )
            await session.commit()

        handler = get_document_handler()
        for row in rows:
            try:
                handler.delete(row.document_store_id, row.bucket)
            except Exception:
                _logger.warning(
                    "Stored object %s of deleted document %s was not removed",
                    row.document_store_id,
                    row.document_id,
                    exc_info=True,
                )
        return DeleteDocumentsData(deleted_document_ids=document_ids)

    async def find_referenced_document_ids(
        self, session: AsyncSession, document_ids: Iterable[str]
    ) -> set[str]:
        """The ids an intake form, change request (attached or in its payload),
        live section, document history or record image refers to."""
        document_ids = list(document_ids)
        referenced: set[str] = set()
        for model in (
            G2PIntakeFormSubmissionDocument,
            G2PRegisterChangeRequestDocument,
            G2PRegisterSectionDocument,
            G2PRegisterDocumentHistory,
        ):
            result = await session.execute(
                select(model.document_id).where(model.document_id.in_(document_ids))
            )
            referenced.update(result.scalars().all())

        payload_text = cast(G2PRegisterChangeRequestPayload.change_payload, Text)
        for document_id in set(document_ids) - referenced:
            match = await session.execute(
                select(G2PRegisterChangeRequestPayload.change_request_id)
                .where(payload_text.contains(document_id, autoescape=True))
                .limit(1)
            )
            if match.first() is not None:
                referenced.add(document_id)

        for table in G2PRegistryDocument.metadata.tables.values():
            column = table.c.get("record_image_document_id")
            if column is None:
                continue
            result = await session.execute(select(column).where(column.in_(document_ids)))
            referenced.update(value for value in result.scalars().all() if value)
        return referenced

    # =========================================================================
    # Per-entity document queries
    # =========================================================================

    async def get_change_request_documents(
         self, change_request_id: str
    ) -> ChangeRequestDocumentsData:
        session_maker = get_async_session_maker()
        async with session_maker() as session:
            return await self.get_change_request_documents_with_session(
                session, change_request_id
            )

    async def get_change_request_documents_with_session(
        self, session: AsyncSession, change_request_id: str
    ) -> ChangeRequestDocumentsData:
        result = await session.execute(
            select(
                G2PRegistryDocument,
                G2PRegisterChangeRequestDocument.section_id,
                G2PRegisterChangeRequestDocument.label,
            )
            .join(
                G2PRegisterChangeRequestDocument,
                G2PRegisterChangeRequestDocument.document_id
                == G2PRegistryDocument.document_id,
            )
            .where(
                G2PRegisterChangeRequestDocument.change_request_id
                == change_request_id
            )
        )
        documents = [
            self._to_document_data(
                row, with_url=True, section_id=section_id, label=label
            )
            for row, section_id, label in result.all()
        ]
        return ChangeRequestDocumentsData(
            change_request_id=change_request_id, documents=documents
        )

    async def get_change_request_documents_map(
        self, session: AsyncSession, change_request_ids: Iterable[str]
    ) -> dict[str, list[DocumentData]]:
        """Batch map change_request_id -> List[DocumentData]."""
        change_request_ids = [c for c in set(change_request_ids or []) if c]
        if not change_request_ids:
            return {}
        result = await session.execute(
            select(
                G2PRegisterChangeRequestDocument.change_request_id,
                G2PRegistryDocument,
                G2PRegisterChangeRequestDocument.section_id,
                G2PRegisterChangeRequestDocument.label,
            )
            .join(
                G2PRegistryDocument,
                G2PRegistryDocument.document_id
                == G2PRegisterChangeRequestDocument.document_id,
            )
            .where(
                G2PRegisterChangeRequestDocument.change_request_id.in_(
                    change_request_ids
                )
            )
        )
        documents_map: dict[str, list[DocumentData]] = {
            cr_id: [] for cr_id in change_request_ids
        }
        for change_request_id, row, section_id, label in result.all():
            documents_map.setdefault(change_request_id, []).append(
                self._to_document_data(
                    row, with_url=True, section_id=section_id, label=label
                )
            )
        return documents_map

    async def get_intake_form_documents(
        self, submission_id: str
    ) -> IntakeFormDocumentsData:
        session_maker = get_async_session_maker()
        async with session_maker() as session:
            return await self.get_intake_form_documents_with_session(
                session, submission_id
            )

    async def get_intake_form_documents_with_session(
        self, session: AsyncSession, submission_id: str
    ) -> IntakeFormDocumentsData:
        result = await session.execute(
            select(
                G2PRegistryDocument,
                G2PIntakeFormSubmissionDocument.section_id,
                G2PIntakeFormSubmissionDocument.label,
            )
            .join(
                G2PIntakeFormSubmissionDocument,
                G2PIntakeFormSubmissionDocument.document_id
                == G2PRegistryDocument.document_id,
            )
            .where(G2PIntakeFormSubmissionDocument.submission_id == submission_id)
        )
        documents = [
            self._to_document_data(
                row, with_url=True, section_id=section_id, label=label
            )
            for row, section_id, label in result.all()
        ]
        return IntakeFormDocumentsData(
            submission_id=submission_id, documents=documents
        )

    async def get_section_documents(
        self, internal_record_id: str
    ) -> SectionDocumentsData:
        session_maker = get_async_session_maker()
        async with session_maker() as session:
            return await self.get_section_documents_with_session(
                session, internal_record_id
            )

    async def get_section_documents_with_session(
        self, session: AsyncSession, internal_record_id: str
    ) -> SectionDocumentsData:
        documents_map = await self.get_section_documents_map(
            session, [internal_record_id]
        )
        return SectionDocumentsData(
            internal_record_id=internal_record_id,
            documents=documents_map.get(internal_record_id, []),
        )

    async def get_section_documents_map(
        self,
        session: AsyncSession,
        internal_record_ids: Iterable[str],
        section_id: str | None = None,
    ) -> dict[str, list[DocumentData]]:
        """Batch map internal_record_id -> List[DocumentData]."""
        internal_record_ids = [r for r in set(internal_record_ids or []) if r]
        if not internal_record_ids:
            return {}
        query = (
            select(
                G2PRegisterSectionDocument.internal_record_id,
                G2PRegistryDocument,
                G2PRegisterSectionDocument.section_id,
                G2PRegisterSectionDocument.label,
            )
            .join(
                G2PRegistryDocument,
                G2PRegistryDocument.document_id
                == G2PRegisterSectionDocument.document_id,
            )
            .where(
                G2PRegisterSectionDocument.internal_record_id.in_(
                    internal_record_ids
                )
            )
        )
        if section_id is not None:
            query = query.where(
                G2PRegisterSectionDocument.section_id == section_id
            )
        result = await session.execute(query)
        documents_map: dict[str, list[DocumentData]] = {
            record_id: [] for record_id in internal_record_ids
        }
        for internal_record_id, row, section_id, label in result.all():
            documents_map.setdefault(internal_record_id, []).append(
                self._to_document_data(
                    row, with_url=True, section_id=section_id, label=label
                )
            )
        return documents_map

    async def hydrate_document_attachments(
        self,
        session: AsyncSession,
        documents: Iterable[DocumentAttachment | dict],
        *,
        section_id: str | None = None,
    ) -> list[DocumentData]:
        attachments = [
            document
            if isinstance(document, DocumentAttachment)
            else DocumentAttachment.model_validate(document)
            for document in documents or []
        ]
        if not attachments:
            return []
        rows = await self._get_document_rows(
            session,
            [document.document_id for document in attachments],
        )
        rows_by_id = {row.document_id: row for row in rows}
        return [
            self._to_document_data(
                rows_by_id[document.document_id],
                with_url=True,
                section_id=section_id,
                label=document.label,
            )
            for document in attachments
        ]

    async def get_section_documents_as_of(
        self,
        session: AsyncSession,
        *,
        internal_record_id: str,
        section_id: str,
        before: datetime,
        change_request_id: str | None = None,
        submission_id: str | None = None,
    ) -> list[DocumentData]:
        """Document set before ``before``, plus this version's own events when given."""
        version_match = G2PRegisterDocumentHistory.approved_at < before
        if change_request_id:
            version_match = or_(
                version_match,
                G2PRegisterDocumentHistory.change_request_id == change_request_id,
            )
        if submission_id:
            version_match = or_(
                version_match,
                G2PRegisterDocumentHistory.submission_id == submission_id,
            )
        events = (
            await session.execute(
                select(G2PRegisterDocumentHistory)
                .where(
                    G2PRegisterDocumentHistory.internal_record_id
                    == internal_record_id,
                    G2PRegisterDocumentHistory.section_id == section_id,
                    version_match,
                )
                .order_by(
                    G2PRegisterDocumentHistory.approved_at,
                    G2PRegisterDocumentHistory.change_request_id,
                )
            )
        ).scalars().all()

        grouped_events: dict[tuple[datetime, str | None], list] = {}
        for event in events:
            key = (event.approved_at, event.change_request_id)
            grouped_events.setdefault(key, []).append(event)

        active: dict[str, str] = {}
        for group in grouped_events.values():
            for event in group:
                if event.event_type == DocumentHistoryEventTypeEnum.REMOVE.value:
                    active.pop(event.document_id, None)
            for event in group:
                if event.event_type == DocumentHistoryEventTypeEnum.ADD.value:
                    active[event.document_id] = event.label

        return await self.hydrate_document_attachments(
            session,
            [
                DocumentAttachment(document_id=document_id, label=label)
                for document_id, label in active.items()
            ],
            section_id=section_id,
        )

    # =========================================================================
    # Helpers for other services
    # =========================================================================

    async def validate_documents_exist(
        self, session: AsyncSession, document_ids: Iterable[str]
    ) -> None:
        """Raise DOCUMENT_NOT_FOUND if any of the document_ids is not in the catalog."""
        document_ids = list(document_ids or [])
        if not document_ids:
            return
        result = await session.execute(
            select(G2PRegistryDocument.document_id).where(
                G2PRegistryDocument.document_id.in_(document_ids)
            )
        )
        found = {row for (row,) in result.all()}
        missing = [d for d in document_ids if d not in found]
        if missing:
            raise G2PRegistryException(
                code=G2PRegistryErrorCodes.DOCUMENT_NOT_FOUND.value[1],
                message=f"{G2PRegistryErrorCodes.DOCUMENT_NOT_FOUND.value[0]}: {missing}",
            )

    async def validate_documents_owned(
        self,
        session: AsyncSession,
        document_ids: Iterable[str],
        created_by: str,
        bucket: DocumentBucket = DocumentBucket.DOCUMENTS,
    ) -> None:
        """Raise DOCUMENT_NOT_FOUND unless every id was uploaded by ``created_by``
        into ``bucket``. Unknown and foreign ids get the same error."""
        document_ids = list(dict.fromkeys(document_ids or []))
        if not document_ids:
            return
        result = await session.execute(
            select(G2PRegistryDocument.document_id).where(
                G2PRegistryDocument.document_id.in_(document_ids),
                G2PRegistryDocument.created_by == created_by,
                G2PRegistryDocument.bucket == bucket,
            )
        )
        found = set(result.scalars().all())
        missing = [d for d in document_ids if d not in found]
        if missing:
            raise G2PRegistryException(
                code=G2PRegistryErrorCodes.DOCUMENT_NOT_FOUND.value[1],
                message=f"{G2PRegistryErrorCodes.DOCUMENT_NOT_FOUND.value[0]}: {missing}",
            )

    async def get_owned_documents(
        self, document_ids: List[str], created_by: str
    ) -> DocumentsData:
        """The documents ``created_by`` uploaded; DOCUMENT_NOT_FOUND for any other id."""
        session_maker = get_async_session_maker()
        async with session_maker() as session:
            await self.validate_documents_owned(session, document_ids, created_by)
            rows = await self._get_document_rows(session, list(dict.fromkeys(document_ids)))
            return DocumentsData(
                documents=[self._to_document_data(row, with_url=True) for row in rows]
            )

    async def get_template_document(
        self, session: AsyncSession, document_id: str
    ) -> G2PRegistryDocument:
        """
        Load a catalog row and require it to be in the TEMPLATES bucket.
        Used by template config / render paths.
        """
        if not document_id:
            raise G2PRegistryException(
                code=G2PRegistryErrorCodes.DOCUMENT_NOT_FOUND.value[1],
                message=G2PRegistryErrorCodes.DOCUMENT_NOT_FOUND.value[0],
            )
        result = await session.execute(
            select(G2PRegistryDocument).where(
                G2PRegistryDocument.document_id == document_id,
                G2PRegistryDocument.bucket == DocumentBucket.TEMPLATES,
            )
        )
        row = result.scalar_one_or_none()
        if not row:
            raise G2PRegistryException(
                code=G2PRegistryErrorCodes.TEMPLATE_NOT_FOUND.value[1],
                message=(
                    f"{G2PRegistryErrorCodes.TEMPLATE_NOT_FOUND.value[0]}: "
                    f"document_id={document_id}"
                ),
            )
        return row

    async def validate_template_documents_exist(
        self, session: AsyncSession, document_ids: Iterable[str]
    ) -> None:
        """Raise if any id is missing or not in the TEMPLATES bucket."""
        for document_id in document_ids or []:
            await self.get_template_document(session, document_id)

    async def get_document_url(
        self, session: AsyncSession, document_id: str
    ) -> Optional[str]:
        """Presigned URL for a document_id, or None if the document is unknown."""
        result = await session.execute(
            select(G2PRegistryDocument).where(
                G2PRegistryDocument.document_id == document_id
            )
        )
        row = result.scalar_one_or_none()
        if not row:
            return None
        return get_document_handler().get_url(
            row.document_store_id, row.bucket
        )

    async def get_document_urls(
        self, session: AsyncSession, document_ids: Iterable[str]
    ) -> dict[str, str]:
        """Batch presigned URLs keyed by document_id (unknown ids are skipped)."""
        document_ids = [d for d in set(document_ids or []) if d]
        if not document_ids:
            return {}
        result = await session.execute(
            select(G2PRegistryDocument).where(
                G2PRegistryDocument.document_id.in_(document_ids)
            )
        )
        handler = get_document_handler()
        return {
            row.document_id: handler.get_url(
                row.document_store_id, row.bucket
            )
            for row in result.scalars().all()
        }

    async def _get_document_rows(
        self, session: AsyncSession, document_ids: List[str]
    ) -> list[G2PRegistryDocument]:
        result = await session.execute(
            select(G2PRegistryDocument).where(
                G2PRegistryDocument.document_id.in_(document_ids)
            )
        )
        rows = result.scalars().all()
        found = {row.document_id for row in rows}
        missing = [d for d in document_ids if d not in found]
        if missing:
            raise G2PRegistryException(
                code=G2PRegistryErrorCodes.DOCUMENT_NOT_FOUND.value[1],
                message=f"{G2PRegistryErrorCodes.DOCUMENT_NOT_FOUND.value[0]}: {missing}",
            )
        return list(rows)

    def _to_document_data(
        self,
        row: G2PRegistryDocument,
        with_url: bool = False,
        section_id: Optional[str] = None,
        label: Optional[str] = None,
    ) -> DocumentData:
        presigned_url = None
        if with_url:
            presigned_url = get_document_handler().get_url(
                row.document_store_id, row.bucket
            )
        return DocumentData(
            document_id=row.document_id,
            document_store_id=row.document_store_id,
            bucket=row.bucket,
            source_filename=row.source_filename,
            created_by=row.created_by,
            created_at=row.created_at,
            presigned_url=presigned_url,
            section_id=section_id,
            label=label,
        )