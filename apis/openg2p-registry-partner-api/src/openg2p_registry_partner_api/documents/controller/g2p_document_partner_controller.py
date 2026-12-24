"""Partner systems upload the files a record refers to, then reference them.

Same catalog and storage as the staff ``/documents`` API: an upload returns a
``document_id`` per file, and the partner puts ``{document_id, label}`` in a
section row's ``documents`` list in the data it sends to ``/partner/ingest_data``.
Ingest accepts only documents that partner uploaded.

``upload_documents`` is multipart: the files as ``files``, plus form fields
``header`` and ``message`` (JSON) and ``signature``, a detached JWS over
``{header, message}`` verified against the sender's Partner Management key.
``message.documents`` lists each file's filename and sha256, so the signature
covers the bytes. ``get_documents`` and ``delete_documents`` take the JSON
envelope of the partner activity API.

Uploads go to the ``documents`` bucket, recorded as ``partner:<partner_id>``.
A partner reads back and deletes only its own uploads; an id that is unknown
or another partner's gets the same DOCUMENT_NOT_FOUND. Delete also refuses
documents an intake form, change request or register record refers to.
"""

import logging
from typing import Optional

from fastapi import File, Form, Request, UploadFile
from openg2p_fastapi_common.controller import BaseController
from openg2p_registry_core.errors import G2PRegistryErrorCodes, G2PRegistryException
from openg2p_registry_core.models.enum import DocumentBucket
from openg2p_registry_core.services import G2PDocumentService, partner_document_owner

from ...config import Settings
from ..helpers import PartnerDocumentRequestHelper
from ..schemas import (
    PartnerDeleteDocumentsEnvelope,
    PartnerDeleteDocumentsResponse,
    PartnerDocumentsResponse,
    PartnerGetDocumentsEnvelope,
)

_config = Settings.get_config()
_logger = logging.getLogger(_config.logging_default_logger_name)


def set_audit_actor(request: Request, sender_id: Optional[str], verified: bool) -> None:
    request.state.audit_actor = {"type": "service", "id": str(sender_id or "anonymous"), "verified": verified}


def set_audit_outcome(request: Request, outcome: str) -> None:
    request.state.audit_outcome = outcome


class G2PDocumentPartnerController(BaseController):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.router.tags += ["/partner/documents"]
        self.router.prefix = "/partner/documents"
        self.request_helper = PartnerDocumentRequestHelper()
        self.router.add_api_route(
            "/upload_documents",
            self.upload_documents,
            responses={200: {"model": PartnerDocumentsResponse}},
            methods=["POST"],
        )
        self.router.add_api_route(
            "/get_documents",
            self.get_documents,
            responses={200: {"model": PartnerDocumentsResponse}},
            methods=["POST"],
        )
        self.router.add_api_route(
            "/delete_documents",
            self.delete_documents,
            responses={200: {"model": PartnerDeleteDocumentsResponse}},
            methods=["POST"],
        )

    @property
    def document_service(self) -> G2PDocumentService:
        return G2PDocumentService.get_component() or G2PDocumentService()

    async def upload_documents(
        self,
        request: Request,
        header: str = Form(...),
        message: str = Form(...),
        files: list[UploadFile] = File(...),
        signature: Optional[str] = Form(None),
    ) -> PartnerDocumentsResponse:
        message_id = None
        try:
            raw_header, parsed_header, raw_message, parsed_message = (
                self.request_helper.parse_upload_form(header, message)
            )
            message_id = parsed_header.message_id
            partner_id = await self._authenticate(request, signature, raw_header, raw_message)
            await self.request_helper.check_files(files, parsed_message)
            uploaded = await self.document_service.upload_documents(
                files, bucket=DocumentBucket.DOCUMENTS, created_by=partner_document_owner(partner_id)
            )
            return PartnerDocumentsResponse(
                message_id=message_id, status="SUCCESS", documents=uploaded.documents
            )
        except G2PRegistryException as error:
            return self._error(PartnerDocumentsResponse, request, message_id, error.code, error.message)
        except Exception:
            _logger.exception("Partner document upload failed")
            return self._unexpected(PartnerDocumentsResponse, request, message_id)

    async def get_documents(
        self, envelope: PartnerGetDocumentsEnvelope, request: Request
    ) -> PartnerDocumentsResponse:
        message_id = envelope.header.message_id
        try:
            raw = await request.json()
            partner_id = await self._authenticate(
                request, envelope.signature, raw.get("header") or {}, raw.get("message") or {}
            )
            self.request_helper.check_count(len(envelope.message.document_ids))
            found = await self.document_service.get_owned_documents(
                envelope.message.document_ids, created_by=partner_document_owner(partner_id)
            )
            return PartnerDocumentsResponse(message_id=message_id, status="SUCCESS", documents=found.documents)
        except G2PRegistryException as error:
            return self._error(PartnerDocumentsResponse, request, message_id, error.code, error.message)
        except Exception:
            _logger.exception("Partner document lookup failed")
            return self._unexpected(PartnerDocumentsResponse, request, message_id)

    async def delete_documents(
        self, envelope: PartnerDeleteDocumentsEnvelope, request: Request
    ) -> PartnerDeleteDocumentsResponse:
        message_id = envelope.header.message_id
        try:
            raw = await request.json()
            partner_id = await self._authenticate(
                request, envelope.signature, raw.get("header") or {}, raw.get("message") or {}
            )
            self.request_helper.check_count(len(envelope.message.document_ids))
            deleted = await self.document_service.delete_unreferenced_documents(
                envelope.message.document_ids, created_by=partner_document_owner(partner_id)
            )
            return PartnerDeleteDocumentsResponse(
                message_id=message_id, status="SUCCESS", deleted_document_ids=deleted.deleted_document_ids
            )
        except G2PRegistryException as error:
            return self._error(PartnerDeleteDocumentsResponse, request, message_id, error.code, error.message)
        except Exception:
            _logger.exception("Partner document delete failed")
            return self._unexpected(PartnerDeleteDocumentsResponse, request, message_id)

    async def _authenticate(self, request: Request, signature, raw_header, raw_message) -> str:
        partner_id = await self.request_helper.verify(signature, raw_header, raw_message)
        set_audit_actor(request, raw_header.get("sender_id"), verified=_config.signature_validation_enabled)
        return partner_id

    @staticmethod
    def _error(response_model, request: Request, message_id, code: str, message: str):
        set_audit_outcome(request, "failure")
        return response_model(message_id=message_id, status="ERROR", error_code=code, error_message=message)

    def _unexpected(self, response_model, request: Request, message_id):
        return self._error(
            response_model,
            request,
            message_id,
            G2PRegistryErrorCodes.UNEXPECTED_ERROR.value[1],
            G2PRegistryErrorCodes.UNEXPECTED_ERROR.value[0],
        )
