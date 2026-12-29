from typing import Optional

from openg2p_registry_core.schemas import DocumentData
from pydantic import BaseModel, Field


class PartnerDocumentsResponse(BaseModel):
    message_id: Optional[str] = None
    status: str  # SUCCESS | ERROR
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    documents: list[DocumentData] = Field(default_factory=list)


class PartnerDeleteDocumentsResponse(BaseModel):
    message_id: Optional[str] = None
    status: str  # SUCCESS | ERROR
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    deleted_document_ids: list[str] = Field(default_factory=list)
