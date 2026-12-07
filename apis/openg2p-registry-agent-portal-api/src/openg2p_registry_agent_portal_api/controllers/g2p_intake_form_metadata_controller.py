import logging

from iam_core.user_auth.decorators import requires_auth
from openg2p_fastapi_common.controller import BaseController
from openg2p_fastapi_common.schemas import G2PResponse
from openg2p_registry_core.controller_services import G2PIntakeFormMetadataControllerService
from openg2p_registry_core.schemas import (
    GetAllIntakeFormSectionsRequest,
    GetAllIntakeFormTabsRequest,
    GetAllIntakeFormsRequest,
    GetIntakeFormRequest,
    GetIntakeFormTabRequest,
    IntakeFormDefinitionDataResponse,
    IntakeFormDefinitionDataResponseBody,
    IntakeFormDefinitionListResponse,
    IntakeFormDefinitionListResponseBody,
    IntakeFormUITabDataResponse,
    IntakeFormUITabDataResponseBody,
    IntakeFormUITabListResponse,
    IntakeFormUITabListResponseBody,
    IntakeFormUITabSectionListResponse,
    IntakeFormUITabSectionListResponseBody,
    RenderIntakeFormDataResponse,
    RenderIntakeFormDataResponseBody,
    RenderIntakeFormRequest,
)

from ..config import Settings
from ..helpers import RequestResponseHelper

_config = Settings.get_config()
_logger = logging.getLogger(_config.logging_default_logger_name)


class G2PIntakeFormMetadataController(BaseController):
    """Read-only intake form definitions. Agents render forms; they do not edit the definition."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.router.tags += ["/intake-form-metadata"]
        self.router.prefix = "/intake-form-metadata"
        self.service = G2PIntakeFormMetadataControllerService.get_component()
        self.helper = RequestResponseHelper.get_component()

        self.router.add_api_route(
            "/get_all_intake_forms",
            self.get_all_intake_forms,
            responses={200: {"model": IntakeFormDefinitionListResponse}},
            methods=["POST"],
        )
        self.router.add_api_route(
            "/get_intake_form",
            self.get_intake_form,
            responses={200: {"model": IntakeFormDefinitionDataResponse}},
            methods=["POST"],
        )
        self.router.add_api_route(
            "/render_intake_form",
            self.render_intake_form,
            responses={200: {"model": RenderIntakeFormDataResponse}},
            methods=["POST"],
        )
        self.router.add_api_route(
            "/get_tab",
            self.get_tab,
            responses={200: {"model": IntakeFormUITabDataResponse}},
            methods=["POST"],
        )
        self.router.add_api_route(
            "/get_all_tabs",
            self.get_all_tabs,
            responses={200: {"model": IntakeFormUITabListResponse}},
            methods=["POST"],
        )
        self.router.add_api_route(
            "/get_all_sections",
            self.get_all_sections,
            responses={200: {"model": IntakeFormUITabSectionListResponse}},
            methods=["POST"],
        )

    @requires_auth
    async def get_all_intake_forms(self, request: GetAllIntakeFormsRequest) -> G2PResponse:
        try:
            data, pagination_response = await self.service.get_all_intake_forms(
                request.request_body.request_payload, request.request_body.pagination_request,
            )
            return self.helper.construct_success_response(
                IntakeFormDefinitionListResponseBody(response_payload=data),
                request,
                pagination_response=pagination_response,
            )
        except Exception as error_exception:
            _logger.error("Error in get_all_intake_forms: %s", error_exception)
            return self.helper.construct_error_response(error_exception, request)

    @requires_auth
    async def get_intake_form(self, request: GetIntakeFormRequest) -> G2PResponse:
        try:
            data, _ = await self.service.get_intake_form(
                request.request_body.request_payload, request.request_body.pagination_request,
            )
            return self.helper.construct_success_response(
                IntakeFormDefinitionDataResponseBody(response_payload=data), request,
            )
        except Exception as error_exception:
            _logger.error("Error in get_intake_form: %s", error_exception)
            return self.helper.construct_error_response(error_exception, request)

    @requires_auth
    async def render_intake_form(self, request: RenderIntakeFormRequest) -> G2PResponse:
        try:
            data, _ = await self.service.render_intake_form(
                request.request_body.request_payload, request.request_body.pagination_request,
            )
            return self.helper.construct_success_response(
                RenderIntakeFormDataResponseBody(response_payload=data), request,
            )
        except Exception as error_exception:
            _logger.error("Error in render_intake_form: %s", error_exception)
            return self.helper.construct_error_response(error_exception, request)

    @requires_auth
    async def get_tab(self, request: GetIntakeFormTabRequest) -> G2PResponse:
        try:
            data, _ = await self.service.get_tab(
                request.request_body.request_payload, request.request_body.pagination_request,
            )
            return self.helper.construct_success_response(
                IntakeFormUITabDataResponseBody(response_payload=data), request,
            )
        except Exception as error_exception:
            _logger.error("Error in get_tab: %s", error_exception)
            return self.helper.construct_error_response(error_exception, request)

    @requires_auth
    async def get_all_tabs(self, request: GetAllIntakeFormTabsRequest) -> G2PResponse:
        try:
            data, pagination_response = await self.service.get_all_tabs(
                request.request_body.request_payload, request.request_body.pagination_request,
            )
            return self.helper.construct_success_response(
                IntakeFormUITabListResponseBody(response_payload=data),
                request,
                pagination_response=pagination_response,
            )
        except Exception as error_exception:
            _logger.error("Error in get_all_tabs: %s", error_exception)
            return self.helper.construct_error_response(error_exception, request)

    @requires_auth
    async def get_all_sections(self, request: GetAllIntakeFormSectionsRequest) -> G2PResponse:
        try:
            data, pagination_response = await self.service.get_all_sections(
                request.request_body.request_payload, request.request_body.pagination_request,
            )
            return self.helper.construct_success_response(
                IntakeFormUITabSectionListResponseBody(response_payload=data),
                request,
                pagination_response=pagination_response,
            )
        except Exception as error_exception:
            _logger.error("Error in get_all_sections: %s", error_exception)
            return self.helper.construct_error_response(error_exception, request)
