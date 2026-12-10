import logging

from iam_core.user_auth.decorators import requires_auth
from openg2p_fastapi_common.controller import BaseController
from openg2p_registry_core.controller_services import G2PRegisterTabMetadataControllerService
from openg2p_registry_core.schemas import (
    G2PRegisterUITabData,
    GetRegisterTabMetadataListRequest,
    GetRegisterTabMetadataRequest,
    GetRegisterTabSectionsMetadataRequest,
    RegisterTabMetadataDataResponse,
    RegisterTabMetadataListResponse,
    RegisterTabSectionsDataResponse,
)

from ..config import Settings
from ..helpers import RequestResponseHelper

_config = Settings.get_config()
_logger = logging.getLogger(_config.logging_default_logger_name)


class G2PRegisterTabMetadataController(BaseController):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.router.tags += ["/register-tab-metadata"]
        self.router.prefix = "/register-tab-metadata"
        self.helper = RequestResponseHelper.get_component()
        self.service = G2PRegisterTabMetadataControllerService.get_component()

        self.router.add_api_route(
            "/get_all_tabs", self.get_all_tabs,
            responses={200: {"model": RegisterTabMetadataListResponse}}, methods=["POST"],
        )
        self.router.add_api_route(
            "/get_tab", self.get_tab,
            responses={200: {"model": RegisterTabMetadataDataResponse}}, methods=["POST"],
        )
        self.router.add_api_route(
            "/get_sections", self.get_sections,
            responses={200: {"model": RegisterTabSectionsDataResponse}}, methods=["POST"],
        )

    @requires_auth
    async def get_all_tabs(self, request: GetRegisterTabMetadataListRequest):
        try:
            data, total_items, number_of_pages = await self.service.get_all_tabs(request)
            return self.helper.construct_register_tab_metadata_list_success_response(
                data, request, number_of_items=total_items, number_of_pages=number_of_pages,
            )
        except Exception as error_exception:
            _logger.error("Error in get_all_tabs: %s", error_exception)
            return self.helper.construct_error_response(error_exception, request)

    @requires_auth
    async def get_tab(self, request: GetRegisterTabMetadataRequest):
        try:
            data: G2PRegisterUITabData = await self.service.get_tab(request)
            return self.helper.construct_register_tab_metadata_success_response(data, request)
        except Exception as error_exception:
            _logger.error("Error in get_tab: %s", error_exception)
            return self.helper.construct_error_response(error_exception, request)

    @requires_auth
    async def get_sections(self, request: GetRegisterTabSectionsMetadataRequest):
        try:
            data = await self.service.get_sections(request)
            return self.helper.construct_register_tab_sections_success_response(data, request)
        except Exception as error_exception:
            _logger.error("Error in get_sections: %s", error_exception)
            return self.helper.construct_error_response(error_exception, request)
