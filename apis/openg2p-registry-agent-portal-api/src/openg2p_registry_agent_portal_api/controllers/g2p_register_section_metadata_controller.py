import logging

from iam_core.user_auth.decorators import requires_auth
from openg2p_fastapi_common.controller import BaseController
from openg2p_registry_core.controller_services import G2PRegisterSectionMetadataControllerService
from openg2p_registry_core.schemas import (
    G2PRegisterSectionData,
    GetRegisterSectionMetadataRequest,
    GetRegisterSectionMetadataUISchemaRequest,
    GetRegisterSectionsMetadataRequest,
    RegisterSectionMetadataDataResponse,
    RegisterSectionMetadataListResponse,
    RegisterSectionMetadataUISchemaDataResponse,
    RegisterSectionUISchemaData,
)

from ..config import Settings
from ..helpers import RequestResponseHelper

_config = Settings.get_config()
_logger = logging.getLogger(_config.logging_default_logger_name)


class G2PRegisterSectionMetadataController(BaseController):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.router.tags += ["/register-section-metadata"]
        self.router.prefix = "/register-section-metadata"
        self.helper = RequestResponseHelper.get_component()
        self.service = G2PRegisterSectionMetadataControllerService.get_component()

        self.router.add_api_route(
            "/get_all_sections_brief", self.get_all_sections_brief,
            responses={200: {"model": RegisterSectionMetadataListResponse}}, methods=["POST"],
        )
        self.router.add_api_route(
            "/get_all_sections", self.get_all_sections,
            responses={200: {"model": RegisterSectionMetadataListResponse}}, methods=["POST"],
        )
        self.router.add_api_route(
            "/get_section", self.get_section,
            responses={200: {"model": RegisterSectionMetadataDataResponse}}, methods=["POST"],
        )
        self.router.add_api_route(
            "/get_section_ui_schema", self.get_section_ui_schema,
            responses={200: {"model": RegisterSectionMetadataUISchemaDataResponse}}, methods=["POST"],
        )

    @requires_auth
    async def get_all_sections_brief(self, request: GetRegisterSectionsMetadataRequest):
        try:
            data = await self.service.get_all_sections_brief(request)
            return self.helper.construct_register_section_metadata_list_success_response(data, request)
        except Exception as error_exception:
            _logger.error("Error in get_all_sections_brief: %s", error_exception)
            return self.helper.construct_error_response(error_exception, request)

    @requires_auth
    async def get_all_sections(self, request: GetRegisterSectionsMetadataRequest):
        try:
            data, total_items, number_of_pages = await self.service.get_all_sections(request)
            return self.helper.construct_register_section_metadata_list_success_response(
                data, request, number_of_items=total_items, number_of_pages=number_of_pages,
            )
        except Exception as error_exception:
            _logger.error("Error in get_all_sections: %s", error_exception)
            return self.helper.construct_error_response(error_exception, request)

    @requires_auth
    async def get_section(self, request: GetRegisterSectionMetadataRequest):
        try:
            data: G2PRegisterSectionData = await self.service.get_section(request)
            return self.helper.construct_register_section_metadata_success_response(data, request)
        except Exception as error_exception:
            _logger.error("Error in get_section: %s", error_exception)
            return self.helper.construct_error_response(error_exception, request)

    @requires_auth
    async def get_section_ui_schema(self, request: GetRegisterSectionMetadataUISchemaRequest):
        try:
            data: RegisterSectionUISchemaData = await self.service.get_section_ui_schema(request)
            return self.helper.construct_register_section_metadata_ui_schema_success_response(data, request)
        except Exception as error_exception:
            _logger.error("Error in get_section_ui_schema: %s", error_exception)
            return self.helper.construct_error_response(error_exception, request)
