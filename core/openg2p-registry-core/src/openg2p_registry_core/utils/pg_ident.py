"""Postgres identifier helpers."""

import hashlib

# Postgres NAMEDATALEN-1; SQLAlchemy raises IdentifierError past this.
PG_IDENT_MAX = 63


def pg_index_name(name: str, max_len: int = PG_IDENT_MAX) -> str:
    """Return a Postgres-safe index name (truncate + stable hash if too long)."""
    if len(name) <= max_len:
        return name
    digest = hashlib.md5(name.encode("utf-8")).hexdigest()[:8]
    return f"{name[: max_len - 9]}_{digest}"
