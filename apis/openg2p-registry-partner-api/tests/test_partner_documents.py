"""/partner/documents: signed multipart upload into the documents bucket, own documents only."""

import hashlib
import json
from datetime import datetime
from types import SimpleNamespace

import orjson
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jwt import PyJWS
from openg2p_fastapi_common.crypto import PyJWTCryptoHelper
from openg2p_registry_core.errors import G2PRegistryErrorCodes, G2PRegistryException
from openg2p_registry_core.helpers.partner_management import RegisteredPartner
from openg2p_registry_core.models.enum import DocumentBucket
from openg2p_registry_core.schemas import DeleteDocumentsData, DocumentData, DocumentsData
from openg2p_registry_partner_api.documents.controller import g2p_document_partner_controller as controller_module
from openg2p_registry_partner_api.documents.helpers import request_response_helper as helper_module

SENDER_ID = "coop-1"
PARTNER_ID = "PARTNER_COOP_1"
OWNER = f"partner:{PARTNER_ID}"
KEY = Ed25519PrivateKey.generate()
OTHER_KEY = Ed25519PrivateKey.generate()
PDF = b"%PDF-1.4 test document"
NOT_FOUND = G2PRegistryErrorCodes.DOCUMENT_NOT_FOUND.value[1]


class _KeyStore:
    async def get_keys(self, reference_id, wanted_kid=None):
        if reference_id != PARTNER_ID:
            return []
        pem = KEY.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        ).decode()
        return [{"public_key_pem": pem, "algorithm": "EdDSA"}]


class _PartnerManagement:
    async def require_active_partner(self, sender_id):
        return RegisteredPartner(partner_id=PARTNER_ID, status="active")


def _sign(header, message, key=KEY) -> str:
    pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    payload = orjson.dumps({"header": header, "message": message}, option=orjson.OPT_SORT_KEYS)
    first, _, last = PyJWS().encode(payload, pem, algorithm="EdDSA").split(".")
    return f"{first}..{last}"


HEADER = {"sender_id": SENDER_ID, "message_id": "m-1", "message_ts": "2026-12-23T10:00:00Z"}


def _envelope(message, key=KEY, signed=True):
    body = {"header": HEADER, "message": message}
    if signed:
        body["signature"] = _sign(HEADER, message, key)
    return body


def _document(document_id, created_by):
    return DocumentData(
        document_id=document_id,
        document_store_id=f"store-{document_id}",
        bucket=DocumentBucket.DOCUMENTS,
        source_filename=f"{document_id}.pdf",
        created_by=created_by,
        created_at=datetime(2026, 12, 23),
    )


class _DocumentService:
    def __init__(self):
        self.stored = []
        self.deleted = []
        self.catalog = {
            "doc-own": _document("doc-own", OWNER),
            "doc-other": _document("doc-other", "partner:PARTNER_COOP_2"),
        }

    async def upload_documents(self, documents, bucket, created_by):
        uploaded = []
        for index, file in enumerate(documents):
            self.stored.append((file.filename, await file.read(), bucket, created_by))
            uploaded.append(_document(f"new-{index}", created_by))
        return DocumentsData(documents=uploaded)

    def _owned(self, document_ids, created_by):
        missing = [i for i in document_ids if getattr(self.catalog.get(i), "created_by", None) != created_by]
        if missing:
            raise G2PRegistryException(code=NOT_FOUND, message=f"DOCUMENT_NOT_FOUND: {missing}")
        return [self.catalog[i] for i in document_ids]

    async def get_owned_documents(self, document_ids, created_by):
        return DocumentsData(documents=self._owned(document_ids, created_by))

    async def delete_unreferenced_documents(self, document_ids, created_by):
        self._owned(document_ids, created_by)
        self.deleted.extend(document_ids)
        return DeleteDocumentsData(deleted_document_ids=document_ids)


@pytest.fixture
def env(monkeypatch):
    service = _DocumentService()
    monkeypatch.setattr(
        controller_module.G2PDocumentService, "get_component", classmethod(lambda cls, *a, **k: service)
    )
    monkeypatch.setattr(
        helper_module.PartnerManagementClient, "get_component",
        classmethod(lambda cls, *a, **k: _PartnerManagement()),
    )
    controller = controller_module.G2PDocumentPartnerController()
    controller.request_helper.keymanager_helper.crypto_helper = PyJWTCryptoHelper(
        partner_key_store=_KeyStore(), allowed_algorithms=["EdDSA"]
    )
    outcomes = []
    monkeypatch.setattr(controller_module, "set_audit_actor", lambda request, partner_id, verified: None)
    monkeypatch.setattr(
        controller_module, "set_audit_outcome",
        lambda request, outcome, reason=None: outcomes.append((outcome, reason)),
    )
    monkeypatch.setattr(helper_module._config, "signature_validation_enabled", True)
    app = FastAPI()
    app.include_router(controller.router)
    return SimpleNamespace(client=TestClient(app), service=service, outcomes=outcomes)


def _upload(env, content=PDF, filename="id-card.pdf", key=KEY, signed=True, message=None, files=None):
    message = message or {
        "documents": [
            {"filename": filename, "sha256": hashlib.sha256(content).hexdigest(), "content_type": "application/pdf"}
        ]
    }
    form = {"header": json.dumps(HEADER), "message": json.dumps(message)}
    if signed:
        form["signature"] = _sign(HEADER, message, key)
    files = files or [("files", (filename, content, "application/pdf"))]
    response = env.client.post("/partner/documents/upload_documents", data=form, files=files)
    assert response.status_code == 200
    return response.json()


def _post(env, action, body):
    response = env.client.post(f"/partner/documents/{action}", json=body)
    assert response.status_code == 200
    return response.json()


def test_signed_upload_stores_the_file_and_returns_document_id(env):
    result = _upload(env)

    assert result["status"] == "SUCCESS", result
    assert result["documents"][0]["document_id"] == "new-0"
    assert env.service.stored == [("id-card.pdf", PDF, DocumentBucket.DOCUMENTS, OWNER)]


def test_unsigned_upload_rejected(env):
    result = _upload(env, signed=False)

    assert result["status"] == "ERROR"
    assert result["error_code"] == G2PRegistryErrorCodes.INVALID_REQUEST.value[1]
    assert env.service.stored == []


def test_upload_signed_with_another_key_rejected(env):
    result = _upload(env, key=OTHER_KEY)

    assert result["status"] == "ERROR"
    assert env.service.stored == []


def test_file_not_matching_signed_sha256_rejected(env):
    message = {"documents": [{"filename": "id-card.pdf", "sha256": hashlib.sha256(PDF).hexdigest()}]}
    result = _upload(env, message=message, files=[("files", ("id-card.pdf", b"%PDF-1.4 swapped", "application/pdf"))])

    assert result["error_code"] == G2PRegistryErrorCodes.INVALID_FILE_CONTENT.value[1]
    assert env.service.stored == []


def test_file_count_must_match_message(env):
    message = {"documents": [{"filename": "id-card.pdf", "sha256": hashlib.sha256(PDF).hexdigest()}] * 2}
    result = _upload(env, message=message)

    assert result["error_code"] == G2PRegistryErrorCodes.REQUEST_VALIDATION_ERROR.value[1]


def test_oversize_file_rejected(env, monkeypatch):
    monkeypatch.setattr(helper_module._config, "partner_document_max_bytes", 4)
    result = _upload(env)

    assert result["error_code"] == G2PRegistryErrorCodes.FILE_TOO_LARGE.value[1]
    assert env.service.stored == []


def test_partner_reads_only_its_own_documents(env):
    result = _post(env, "get_documents", _envelope({"document_ids": ["doc-own"]}))

    assert result["status"] == "SUCCESS", result
    assert [d["document_id"] for d in result["documents"]] == ["doc-own"]


def test_missing_and_foreign_documents_look_the_same(env):
    foreign = _post(env, "get_documents", _envelope({"document_ids": ["doc-other"]}))
    missing = _post(env, "get_documents", _envelope({"document_ids": ["doc-none"]}))

    assert foreign["error_code"] == missing["error_code"] == NOT_FOUND
    assert foreign["documents"] == missing["documents"] == []


def test_unsigned_get_rejected(env):
    result = _post(env, "get_documents", _envelope({"document_ids": ["doc-own"]}, signed=False))

    assert result["status"] == "ERROR"
    assert result["documents"] == []


def test_delete_own_document(env):
    result = _post(env, "delete_documents", _envelope({"document_ids": ["doc-own"]}))

    assert result["status"] == "SUCCESS", result
    assert env.service.deleted == ["doc-own"]


def test_delete_another_partners_document_rejected(env):
    result = _post(env, "delete_documents", _envelope({"document_ids": ["doc-other"]}))

    assert result["error_code"] == NOT_FOUND
    assert env.service.deleted == []


def test_delete_too_many_ids_rejected(env, monkeypatch):
    monkeypatch.setattr(helper_module._config, "partner_documents_max_per_message", 1)
    result = _post(env, "delete_documents", _envelope({"document_ids": ["doc-own", "doc-own-2"]}))

    assert result["error_code"] == G2PRegistryErrorCodes.REQUEST_VALIDATION_ERROR.value[1]
    assert env.service.deleted == []


def test_signature_switch_off_accepts_unsigned_upload(env, monkeypatch):
    monkeypatch.setattr(helper_module._config, "signature_validation_enabled", False)
    result = _upload(env, signed=False)

    assert result["status"] == "SUCCESS", result
