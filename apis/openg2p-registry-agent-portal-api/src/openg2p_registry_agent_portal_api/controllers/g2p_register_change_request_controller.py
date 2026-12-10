import logging

from fastapi import Request
from iam_core.user_auth.decorators import data_policy, requires_auth
from openg2p_fastapi_common.controller import BaseController
from openg2p_registry_core.controller_services import G2PRegisterChangerequestControllerService
from openg2p_registry_core.helpers.auth_token import bearer_from_request, requester_sub_from_request
from openg2p_registry_core.helpers.data_policy_request_helper import get_data_policies
from openg2p_registry_core.schemas.change_request import (
    ChangeRequestData,
    ChangeRequestDataResponse,
    ChangeRequestDataResponseBody,
    ChangeRequestFlattenedDataResponse,
    ChangeRequestFlattenedDataResponseBody,
    ChangeRequestRequest,
    ChangeRequestResponse,
    ChangeRequestResponseBody,
    ChangeRequestResponsePayload,
    ChangeRequestSearchResultsResponse,
    ChangeRequestSearchResultsResponseBody,
    GetChangeRequestRequest,
    GetChangeRequestsRequest,
    SearchChangeRequestRequest,
)

from ..config import Settings
from ..helpers import RequestResponseHelper

_config = Settings.get_config()
_logger = logging.getLogger(_config.logging_default_logger_name)


class G2PRegisterChangerequestController(BaseController):
    """Create and read change requests. Approve and reject stay on the staff API."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.router.tags += ["/change-requests"]
        self.router.prefix = "/change-requests"
        self.service = G2PRegisterChangerequestControllerService.get_component()
        self.helper = RequestResponseHelper.get_component()

        self.router.add_api_route(
            "/create_change_request", self.create_change_request,
            responses={200: {"model": ChangeRequestResponse}}, methods=["POST"],
        )
        self.router.add_api_route(
            "/get_change_request", self.get_change_request,
            responses={200: {"model": ChangeRequestDataResponse}}, methods=["POST"],
        )
        self.router.add_api_route(
            "/get_change_requests", self.get_change_requests,
            responses={200: {"model": ChangeRequestFlattenedDataResponse}}, methods=["POST"],
        )
        self.router.add_api_route(
            "/search_in_change_request", self.search_in_change_request,
            responses={200: {"model": ChangeRequestSearchResultsResponse}}, methods=["POST"],
        )

    @requires_auth
    async def create_change_request(self, request: Request, change_request_request: ChangeRequestRequest) -> ChangeRequestResponse:
        try:
            change_request_request.request_body.request_payload.created_by = getattr(request.state.auth, "name", "Unknown")
            payload: ChangeRequestResponsePayload = await self.service.create_change_request(
                change_request_request,
                bearer_token=bearer_from_request(request),
                requester_sub=requester_sub_from_request(request),
            )
            return self.helper.construct_success_response(
                ChangeRequestResponseBody(response_payload=payload), change_request_request,
            )
        except Exception as error_exception:
            _logger.error("Error in create_change_request: %s", error_exception)
            return self.helper.construct_error_response(error_exception, change_request_request)

    @requires_auth
    @data_policy
    async def get_change_request(
        self, http_request: Request, get_change_request_request: GetChangeRequestRequest,
    ) -> ChangeRequestDataResponse:
        try:
            data: ChangeRequestData = await self.service.get_change_request(
                get_change_request_request, data_policies=get_data_policies(http_request),
            )
            return self.helper.construct_success_response(
                ChangeRequestDataResponseBody(response_payload=data), get_change_request_request,
            )
        except Exception as error_exception:
            _logger.error("Error in get_change_request: %s", error_exception)
            return self.helper.construct_error_response(error_exception, get_change_request_request)

    @requires_auth
    @data_policy
    async def get_change_requests(
        self, http_request: Request, get_change_requests_request: GetChangeRequestsRequest,
    ) -> ChangeRequestFlattenedDataResponse:
        try:
            rows, pagination_response = await self.service.get_change_requests(
                get_change_requests_request, data_policies=get_data_policies(http_request),
            )
            return self.helper.construct_success_response(
                ChangeRequestFlattenedDataResponseBody(response_payload=rows),
                get_change_requests_request,
                pagination_response=pagination_response,
            )
        except Exception as error_exception:
            _logger.error("Error in get_change_requests: %s", error_exception)
            return self.helper.construct_error_response(error_exception, get_change_requests_request)

    @requires_auth
    @data_policy
    async def search_in_change_request(
        self, http_request: Request, search_change_request_request: SearchChangeRequestRequest,
    ) -> ChangeRequestSearchResultsResponse:
        try:
            rows, pagination_response = await self.service.search_in_change_request(
                search_change_request_request, data_policies=get_data_policies(http_request),
            )
            return self.helper.construct_success_response(
                ChangeRequestSearchResultsResponseBody(response_payload=rows),
                search_change_request_request,
                pagination_response=pagination_response,
            )
        except Exception as error_exception:
            _logger.error("Error in search_in_change_request: %s", error_exception)
            return self.helper.construct_error_response(error_exception, search_change_request_request)
