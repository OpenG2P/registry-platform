"""AWE 1.2.2 accepts one policy_key; the helper fans a list out per key."""

from __future__ import annotations

import pytest


def _helper():
    from openg2p_registry_core.helpers.awe_helper import AweHelper

    helper = AweHelper.__new__(AweHelper)
    helper._raise_for_awe_error = lambda response: None  # type: ignore[method-assign]
    return helper


class _Resp:
    is_success = True

    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


@pytest.mark.asyncio
async def test_list_my_tasks_queries_each_policy_key_and_pages_the_merge():
    helper = _helper()
    seen = []
    pages = {
        "registry.change_request.individual": {
            "items": [{"id": "cr-1", "created_at": "2026-12-02T00:00:00"}],
            "total": 1,
            "page": 1,
            "page_size": 100,
            "pages": 1,
        },
        "registry.intake_form.individual": {
            "items": [{"id": "in-1", "created_at": "2026-12-03T00:00:00"}],
            "total": 1,
            "page": 1,
            "page_size": 100,
            "pages": 1,
        },
    }

    async def fake_request(method, path, *, token, params):
        seen.append(params["policy_key"])
        assert method == "GET"
        assert path == "/v1/awe/tasks"
        assert isinstance(params["policy_key"], str)
        return _Resp(pages[params["policy_key"]])

    helper._request = fake_request  # type: ignore[method-assign]

    result = await helper.list_my_tasks(
        "tok",
        policy_key=[
            "registry.change_request.individual",
            "registry.intake_form.individual",
        ],
        page=1,
        page_size=1,
    )

    assert seen == [
        "registry.change_request.individual",
        "registry.intake_form.individual",
    ]
    assert [item["id"] for item in result["items"]] == ["in-1"]
    assert result["total"] == 2
    assert result["pages"] == 2


@pytest.mark.asyncio
async def test_find_task_checks_each_policy_key():
    helper = _helper()
    seen = []

    async def fake_request(method, path, *, token, params):
        seen.append(params["policy_key"])
        if params["policy_key"] == "registry.change_request.household":
            return _Resp({"items": [{"id": "task-hh"}], "total": 1, "pages": 1})
        return _Resp({"items": [], "total": 0, "pages": 1})

    helper._request = fake_request  # type: ignore[method-assign]

    found = await helper.find_task(
        "tok",
        "task-hh",
        policy_key=[
            "registry.intake_form.individual",
            "registry.change_request.household",
        ],
    )

    assert found == {"id": "task-hh"}
    assert seen == [
        "registry.intake_form.individual",
        "registry.change_request.household",
    ]


@pytest.mark.asyncio
async def test_my_task_stats_sums_each_policy_key():
    helper = _helper()
    seen = []

    async def fake_request(method, path, *, token, params):
        seen.append(params["policy_key"])
        assert path == "/v1/awe/tasks/stats"
        if params["policy_key"] == "registry.change_request.individual":
            return _Resp({"total": 2, "change_request_count": 2, "intake_form_count": 0})
        return _Resp({"total": 1, "change_request_count": 0, "intake_form_count": 1})

    helper._request = fake_request  # type: ignore[method-assign]

    result = await helper.my_task_stats(
        "tok",
        policy_key=[
            "registry.change_request.individual",
            "registry.intake_form.individual",
        ],
    )

    assert seen == [
        "registry.change_request.individual",
        "registry.intake_form.individual",
    ]
    assert result["total"] == 3
    assert result["change_request_count"] == 2
    assert result["intake_form_count"] == 1
