"""Tests for TemplateHelper JSON rendering with Decimal and nested structures."""

import json
from decimal import Decimal

import pytest

from openg2p_registry_core.helpers.template_helper import TemplateHelper, _json_default


def _render(template_text: str, data: dict) -> dict:
    helper = TemplateHelper()
    helper.get_template = lambda _store_id, _bucket=None: template_text
    return helper.render_with_template("tpl.json.j2", data, expand_data=False)


def test_template_helper_serializes_decimal_and_nested_containers():
    template = """{
      "scalar": {{ expanded.scalar | tojson }},
      "nested_dict": {{ expanded.nested_dict | tojson }},
      "decimal_list": {{ expanded.decimal_list | tojson }},
      "decimal_tuple": {{ expanded.decimal_tuple | tojson }},
      "nested_combo": {{ expanded.nested_combo | tojson }},
      "high_precision_int": {{ expanded.high_precision_int | tojson }},
      "high_precision_frac": {{ expanded.high_precision_frac | tojson }},
      "non_finite": {{ expanded.non_finite | tojson }},
      "normal": {{ expanded.normal | tojson }},
      "missing": {{ expanded.does_not_exist | tojson }}
    }"""
    result = _render(
        template,
        {
            "scalar": Decimal("15.75"),
            "nested_dict": {"inner": {"weight": Decimal("42.5"), "unit": "kg"}},
            "decimal_list": [Decimal("1.25"), Decimal("2.5")],
            "decimal_tuple": (Decimal("3.5"), {"sub": Decimal("4.25")}),
            "nested_combo": [
                {"name": "plot-1", "metrics": [{"area": Decimal("3.75")}, Decimal("0.5")]}
            ],
            "high_precision_int": Decimal("123456789012345678"),
            "high_precision_frac": Decimal("12.345678901234567890"),
            "non_finite": [Decimal("NaN"), Decimal("Infinity"), Decimal("-Infinity"), Decimal("1e500")],
            "normal": {"text": "ok", "count": 3, "flag": True, "ratio": 0.25, "empty": None},
        },
    )
    assert result == {
        "scalar": 15.75,
        "nested_dict": {"inner": {"weight": 42.5, "unit": "kg"}},
        "decimal_list": [1.25, 2.5],
        "decimal_tuple": [3.5, {"sub": 4.25}],
        "nested_combo": [{"name": "plot-1", "metrics": [{"area": 3.75}, 0.5]}],
        "high_precision_int": 123456789012345678,
        "high_precision_frac": 12.345678901234567,
        "non_finite": [None, None, None, None],
        "normal": {"text": "ok", "count": 3, "flag": True, "ratio": 0.25, "empty": None},
        "missing": None,
    }
    assert isinstance(result["high_precision_int"], int)
    json.dumps(result, allow_nan=False)


def test_json_default_still_rejects_unsupported_objects():
    with pytest.raises(TypeError, match="not JSON serializable"):
        _json_default(object())
