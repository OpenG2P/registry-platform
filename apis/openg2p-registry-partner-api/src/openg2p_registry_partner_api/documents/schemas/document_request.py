from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class PartnerDocumentHeader(BaseModel):
    sender_id: str
    message_id: str
    message_ts: datetime
    receiver_id: Optional[str] = None


class PartnerUploadDocumentFile(BaseModel):
    """One entry per multipart file, in the same order: the signature covers
    the file through its ``sha256``."""

    filename: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    content_type: Optional[str] = None


class PartnerUploadDocumentsMessage(BaseModel):
    documents: list[PartnerUploadDocumentFile] = Field(min_length=1)


class PartnerDocumentIdsMessage(BaseModel):
    document_ids: list[str] = Field(min_length=1)


class PartnerGetDocumentsEnvelope(BaseModel):
    signature: Optional[str] = None
    header: PartnerDocumentHeader
    message: PartnerDocumentIdsMessage


class PartnerDeleteDocumentsEnvelope(BaseModel):
    signature: Optional[str] = None
    header: PartnerDocumentHeader
    message: PartnerDocumentIdsMessage
