"""AWE inbox scoped to this registry's own policies.

One AWE serves every registry and one person can approve for several (the same
staff user in the Farmer and the Agents Registry), so a registry lists, counts
and acts on only the tasks of the policy keys in its own AWE policy
configuration.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

FARMER_KEYS = ["registry.change_request.farmer", "registry.intake_form.farmer"]
AGENT_KEY = "registry.intake_form.agent"


def _imports():
    """Imported when a test runs, not at collection: other test modules put
    stand-ins into sys.modules while they are collected."""
    from openg2p_registry_core.controller_services.g2p_awe_proxy_controller_service import (
        G2PAweProxyControllerService,
    )
    from openg2p_registry_core.errors import G2PRegistryErrorCodes, G2PRegistryException
    from openg2p_registry_core.helpers import AweHelper
    from openg2p_registry_core.schemas.awe_proxy import (
        ClaimAweTaskRequestPayload,
        GetAweRequestRequestPayload,
        ListMyAweTasksPayload,
        ListTasksForRequestPayload,
        MyAweTaskStatsRequestPayload,
    )

    return SimpleImports(
        Service=G2PAweProxyControllerService,
        Codes=G2PRegistryErrorCodes,
        Exc=G2PRegistryException,
        AweHelper=AweHelper,
        Claim=ClaimAweTaskRequestPayload,
        GetRequest=GetAweRequestRequestPayload,
        ListMine=ListMyAweTasksPayload,
        ListForRequest=ListTasksForRequestPayload,
        Stats=MyAweTaskStatsRequestPayload,
    )


class SimpleImports:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def _service(m, keys):
    service = m.Service.__new__(m.Service)
    service._own_policy_keys = AsyncMock(return_value=list(keys))  # type: ignore[method-assign]
    return service


def _awe():
    awe = MagicMock()
    awe.list_my_tasks = AsyncMock(return_value={"items": [], "total": 0})
    awe.list_tasks_for_request = AsyncMock(return_value={"items": [], "total": 0})
    awe.my_task_stats = AsyncMock(return_value={"total": 0})
    awe.find_task = AsyncMock(return_value=None)
    awe.claim_task = AsyncMock(return_value={"id": "t-1"})
    awe.get_request = AsyncMock()
    return awe


@pytest.mark.asyncio
async def test_inbox_asks_awe_only_for_own_policies():
    m = _imports()
    awe = _awe()
    with patch.object(m.AweHelper, "get_component", return_value=awe):
        await _service(m, FARMER_KEYS).list_my_tasks(
            m.ListMine(artifact_type="registry.intake_form"), bearer_token="tok"
        )
    assert awe.list_my_tasks.await_args.kwargs["policy_key"] == FARMER_KEYS
    assert awe.list_my_tasks.await_args.kwargs["artifact_type"] == "registry.intake_form"


@pytest.mark.asyncio
async def test_inbox_policy_filter_outside_own_policies_is_empty():
    m = _imports()
    awe = _awe()
    with patch.object(m.AweHelper, "get_component", return_value=awe):
        page = await _service(m, FARMER_KEYS).list_my_tasks(
            m.ListMine(policy_key=AGENT_KEY, page=2, page_size=10), bearer_token="tok"
        )
    assert page == {"items": [], "total": 0, "page": 2, "page_size": 10, "pages": 1}
    awe.list_my_tasks.assert_not_awaited()


@pytest.mark.asyncio
async def test_inbox_policy_filter_inside_own_policies_narrows():
    m = _imports()
    awe = _awe()
    with patch.object(m.AweHelper, "get_component", return_value=awe):
        await _service(m, FARMER_KEYS).list_my_tasks(
            m.ListMine(policy_key=FARMER_KEYS[1]), bearer_token="tok"
        )
    assert awe.list_my_tasks.await_args.kwargs["policy_key"] == [FARMER_KEYS[1]]


@pytest.mark.asyncio
async def test_registry_without_policies_sees_no_tasks():
    m = _imports()
    awe = _awe()
    service = _service(m, [])
    with patch.object(m.AweHelper, "get_component", return_value=awe):
        assert (await service.list_my_tasks(m.ListMine(), bearer_token="tok"))["total"] == 0
        assert (await service.my_task_stats(m.Stats(), bearer_token="tok")) == {
            "total": 0, "change_request_count": 0, "intake_form_count": 0,
        }
        assert (await service.list_tasks_for_request(
            m.ListForRequest(request_id="r-1"), bearer_token="tok"
        ))["total"] == 0
    awe.list_my_tasks.assert_not_awaited()
    awe.my_task_stats.assert_not_awaited()
    awe.list_tasks_for_request.assert_not_awaited()


@pytest.mark.asyncio
async def test_counts_and_request_tasks_scoped_to_own_policies():
    m = _imports()
    awe = _awe()
    service = _service(m, FARMER_KEYS)
    with patch.object(m.AweHelper, "get_component", return_value=awe):
        await service.my_task_stats(m.Stats(status="open"), bearer_token="tok")
        await service.list_tasks_for_request(m.ListForRequest(request_id="r-1"), bearer_token="tok")
    assert awe.my_task_stats.await_args.kwargs == {"status": "open", "policy_key": FARMER_KEYS}
    assert awe.list_tasks_for_request.await_args.kwargs["policy_key"] == FARMER_KEYS


@pytest.mark.asyncio
async def test_claiming_another_registrys_task_is_refused():
    m = _imports()
    awe = _awe()  # find_task: not one of ours
    with patch.object(m.AweHelper, "get_component", return_value=awe), pytest.raises(m.Exc) as err:
        await _service(m, FARMER_KEYS).claim_task(m.Claim(task_id="agent-task"), bearer_token="tok")
    assert err.value.code == m.Codes.AWE_TASK_NOT_FOUND.value[1]
    assert awe.find_task.await_args.kwargs["policy_key"] == FARMER_KEYS
    awe.claim_task.assert_not_awaited()


@pytest.mark.asyncio
async def test_claiming_own_task_goes_through():
    m = _imports()
    awe = _awe()
    awe.find_task = AsyncMock(return_value={"id": "farmer-task"})
    with patch.object(m.AweHelper, "get_component", return_value=awe):
        await _service(m, FARMER_KEYS).claim_task(m.Claim(task_id="farmer-task"), bearer_token="tok")
    awe.claim_task.assert_awaited_once_with("tok", "farmer-task")


@pytest.mark.asyncio
async def test_another_registrys_request_is_not_found():
    m = _imports()
    awe = _awe()
    awe.get_request = AsyncMock(return_value={"id": "r-9", "policy_key": AGENT_KEY})
    with patch.object(m.AweHelper, "get_component", return_value=awe), pytest.raises(m.Exc) as err:
        await _service(m, FARMER_KEYS).get_request(m.GetRequest(request_id="r-9"), bearer_token="tok")
    assert err.value.code == m.Codes.AWE_REQUEST_NOT_FOUND.value[1]

    awe.get_request = AsyncMock(return_value={"id": "r-1", "policy_key": FARMER_KEYS[0]})
    with patch.object(m.AweHelper, "get_component", return_value=awe):
        got = await _service(m, FARMER_KEYS).get_request(m.GetRequest(request_id="r-1"), bearer_token="tok")
    assert got["id"] == "r-1"
