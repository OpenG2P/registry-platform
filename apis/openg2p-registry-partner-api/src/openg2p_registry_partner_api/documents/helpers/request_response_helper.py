import hashlib
import json
import logging
from typing import Any, Optional

from fastapi import UploadFile
from openg2p_registry_core.errors import G2PRegistryErrorCodes, G2PRegistryException
from openg2p_registry_core.helpers.partner_management import PartnerManagementClient
from pydantic import BaseModel, ValidationError

from ...config import Settings
from ...search.dci.helpers import DciKeymanagerHelper
from ..schemas import PartnerDocumentHeader, PartnerUploadDocumentsMessage

_config = Settings.get_config()
_logger = logging.getLogger(_config.logging_default_logger_name)


class PartnerDocumentRequestHelper:
    def __init__(self):
        self.keymanager_helper = DciKeymanagerHelper()

    async def verify(
        self, signature: Optional[str], raw_header: dict[str, Any], raw_message: dict[str, Any]
    ) -> str:
        """Verify the detached JWS over ``{header, message}`` and return the
        sender's Partner Management id, the id ingest records for it."""
        if _config.signature_validation_enabled:
            if not signature:
                raise G2PRegistryException(
                    code=G2PRegistryErrorCodes.INVALID_REQUEST.value[1], message="signature is required"
                )
            await self.keymanager_helper.validate_signature(signature, raw_header, raw_message)
        else:
            _logger.warning("signature_validation_enabled=false — accepting an unsigned partner message")
        client = PartnerManagementClient.get_component() or PartnerManagementClient()
        partner = await client.require_active_partner(raw_header.get("sender_id", ""))
        return partner.partner_id

    @staticmethod
    def parse_form_json(name: str, value: str, model: type[BaseModel]) -> tuple[dict[str, Any], Any]:
        try:
            raw = json.loads(value)
            return raw, model.model_validate(raw)
        except (ValueError, ValidationError) as error:
            raise G2PRegistryException(
                code=G2PRegistryErrorCodes.REQUEST_VALIDATION_ERROR.value[1],
                message=f"{name}: {error}",
            )

    @staticmethod
    def parse_upload_form(header: str, message: str):
        raw_header, parsed_header = PartnerDocumentRequestHelper.parse_form_json(
            "header", header, PartnerDocumentHeader
        )
        raw_message, parsed_message = PartnerDocumentRequestHelper.parse_form_json(
            "message", message, PartnerUploadDocumentsMessage
        )
        return raw_header, parsed_header, raw_message, parsed_message

    @staticmethod
    def check_count(count: int) -> None:
        if count > _config.partner_documents_max_per_message:
            raise G2PRegistryException(
                code=G2PRegistryErrorCodes.REQUEST_VALIDATION_ERROR.value[1],
                message=f"At most {_config.partner_documents_max_per_message} documents per message",
            )

    @staticmethod
    async def check_files(files: list[UploadFile], message: PartnerUploadDocumentsMessage) -> None:
        """Each file must match its signed entry: same position, filename and sha256."""
        PartnerDocumentRequestHelper.check_count(len(files))
        if len(files) != len(message.documents):
            raise G2PRegistryException(
                code=G2PRegistryErrorCodes.REQUEST_VALIDATION_ERROR.value[1],
                message=f"{len(files)} files sent, message lists {len(message.documents)}",
            )
        for index, (file, entry) in enumerate(zip(files, message.documents)):
            content = await file.read(_config.partner_document_max_bytes + 1)
            await file.seek(0)
            if len(content) > _config.partner_document_max_bytes:
                raise G2PRegistryException(
                    code=G2PRegistryErrorCodes.FILE_TOO_LARGE.value[1],
                    message=f"files[{index}] is over {_config.partner_document_max_bytes} bytes",
                )
            if not content:
                raise G2PRegistryException(
                    code=G2PRegistryErrorCodes.INVALID_FILE_CONTENT.value[1],
                    message=f"files[{index}] is empty",
                )
            if file.filename != entry.filename or hashlib.sha256(content).hexdigest() != entry.sha256:
                raise G2PRegistryException(
                    code=G2PRegistryErrorCodes.INVALID_FILE_CONTENT.value[1],
                    message=f"files[{index}] does not match message.documents[{index}]",
                )
