import json
import math
from datetime import timedelta
from decimal import Decimal
from typing import Dict, Optional, Union

from jinja2 import ChainableUndefined, Environment, Template, Undefined
from pyld import jsonld
from openg2p_fastapi_common.service import BaseService

from ..models.enum import DocumentBucket
from .document import get_document_handler


def decimal_to_json_number(value: Decimal) -> Optional[Union[int, float]]:
    """Convert a Decimal to a strict-JSON number (None for non-finite values).

    Preserves exact 64-bit integer precision beyond IEEE-754 float's 53-bit
    significand where compatible with JSON/orjson, and converts finite
    fractional or out-of-range values to float. Non-finite values (NaN,
    Infinity) and float overflows become None so strict JSON serialization
    never emits invalid NaN/Infinity tokens.
    """
    if not value.is_finite():
        return None
    if value == value.to_integral_value():
        int_val = int(value)
        if -(1 << 63) <= int_val < (1 << 64) and abs(int_val) >= (1 << 53):
            return int_val
    num = float(value)
    return num if math.isfinite(num) else None


def _json_default(value):
    """``tojson`` of a missing value is ``null`` (the default would raise)."""
    if isinstance(value, Undefined):
        return None
    if isinstance(value, Decimal):
        return decimal_to_json_number(value)
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def template_environment() -> Environment:
    """The environment output templates render in: a missing key never raises.

    Records are filtered to the consented data scopes before they are rendered,
    so a template may meet a field it expects as null, a linked register's
    records as an empty list, or a key not there at all. A missing key is
    falsy, iterates as empty, chains (``a.b.c``), prints as "" and is ``null``
    under ``tojson``.
    """
    env = Environment(undefined=ChainableUndefined)
    env.policies["json.dumps_kwargs"] = {"sort_keys": True, "default": _json_default}
    return env


class TemplateHelper(BaseService):
    """
    Jinja template storage/rendering helper.

    Templates are catalogued in g2p_registry_documents (TEMPLATES bucket).
    Callers resolve document_id → (document_store_id, bucket) from the catalog,
    then pass those values here for MinIO I/O and rendering.
    """

    def __init__(self):
        super().__init__()
        self.env = template_environment()
        # document_store_id is a new id on every upload, so a compiled
        # template stays valid until that object is deleted.
        self._compiled: dict[tuple[str, str], Template] = {}

    def get_template(
        self,
        document_store_id: str,
        bucket: DocumentBucket = DocumentBucket.TEMPLATES,
    ) -> str:
        return get_document_handler().download(
            document_store_id, bucket
        ).decode("utf-8")

    def delete_template(
        self,
        document_store_id: str,
        bucket: DocumentBucket = DocumentBucket.TEMPLATES,
    ):
        self._compiled.pop((self._bucket_key(bucket), document_store_id), None)
        return get_document_handler().delete(document_store_id, bucket)

    def get_template_url(
        self,
        document_store_id: str,
        bucket: DocumentBucket = DocumentBucket.TEMPLATES,
        expires: timedelta = timedelta(hours=1),
    ) -> str:
        return get_document_handler().get_url(
            document_store_id,
            bucket,
            expires=expires,
        )

    def get_jinja_template(
        self,
        document_store_id: str,
        bucket: DocumentBucket = DocumentBucket.TEMPLATES,
    ) -> Template:
        key = (self._bucket_key(bucket), document_store_id)
        compiled = self._compiled.get(key)
        if compiled is None:
            compiled = self.env.from_string(self.get_template(document_store_id, bucket))
            self._compiled[key] = compiled
        return compiled

    @staticmethod
    def _bucket_key(bucket: DocumentBucket) -> str:
        return bucket.value if isinstance(bucket, DocumentBucket) else str(bucket)

    def render_with_template(
        self,
        document_store_id: str,
        data: Dict,
        expand_data: bool = True,
        bucket: DocumentBucket = DocumentBucket.TEMPLATES,
    ) -> Dict:
        if expand_data:
            expanded_data = jsonld.expand(data)
        else:
            expanded_data = data

        jinja_template = self.get_jinja_template(document_store_id, bucket)
        rendered_data: str = jinja_template.render(expanded=expanded_data)
        return json.loads(rendered_data)
