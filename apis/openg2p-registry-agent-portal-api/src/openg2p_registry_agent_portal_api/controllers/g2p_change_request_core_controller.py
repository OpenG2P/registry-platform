import logging

from fastapi import Request
from iam_core.user_auth.decorators import requires_auth
from openg2p_fastapi_common.controller import BaseController
from openg2p_registry_core.controller_services import G2PChangeRequestCoreControllerService
from openg2p_registry_core.helpers.auth_token import bearer_from_request, requester_sub_from_request
from openg2p_registry_core.schemas.change_request import (
    ChangeRequestRequest,
    ChangeRequestResponse,
    ChangeRequestResponseBody,
    ChangeRequestResponsePayload,
)

from ..config import Settings
from ..helpers import RequestResponseHelper

_config = Settings.get_config()
_logger = logging.getLogger(_config.logging_default_logger_name)


class G2PChangeRequestCoreController(BaseController):
    """Create core-data change requests. Approve and reject stay on the staff API."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.router.tags += ["/change-requests-core-data"]
        self.router.prefix = "/change-requests-core-data"
        self.service = G2PChangeRequestCoreControllerService.get_component()
        self.helper = RequestResponseHelper.get_component()

        self.router.add_api_route(
            "/create_change_request_for_core_data",
            self.create_change_request_for_core_data,
            responses={200: {"model": ChangeRequestResponse}},
            methods=["POST"],
        )

    @requires_auth
    async def create_change_request_for_core_data(
        self,
        request: Request,
        change_request_request: ChangeRequestRequest,
    ) -> ChangeRequestResponse:
        try:
            change_request_request.request_body.request_payload.created_by = getattr(
                request.state.auth, "name", "Unknown"
            )
            payload: ChangeRequestResponsePayload = await self.service.create_change_request_for_core_data(
                change_request_request,
                bearer_token=bearer_from_request(request),
                requester_sub=requester_sub_from_request(request),
            )
            return self.helper.construct_success_response(
                ChangeRequestResponseBody(response_payload=payload),
                change_request_request,
            )
        except Exception as error_exception:
            _logger.error("Error in create_change_request_for_core_data: %s", error_exception)
            return self.helper.construct_error_response(error_exception, change_request_request)
