from .document_handlers import DocumentHandler
from .s3_client import S3Client


def get_document_handler() -> DocumentHandler:
    """
    Return the active DocumentHandler.

    The handler is looked up from the component registry; if none is
    registered yet, one is created (and auto-registered) based on the
    `document_storage_backend` config value.
    """
    handler = DocumentHandler.get_component()
    if handler is None:
        handler = _create_document_handler()
    return handler


def _create_document_handler() -> DocumentHandler:
    from ...config import Settings

    _config = Settings.get_config(strict=False)
    backend = (getattr(_config, "document_storage_backend", None) or "s3").lower()

    if backend == "s3":
        return S3Client(
            endpoint=_config.s3_endpoint,
            access_key=_config.s3_access_key,
            secret_key=_config.s3_secret_key,
            secure=_config.s3_secure,
            read_access_key=getattr(_config, "s3_read_access_key", None) or None,
            read_secret_key=getattr(_config, "s3_read_secret_key", None) or None,
        )

    raise ValueError(f"Unsupported document storage backend: {backend}")
