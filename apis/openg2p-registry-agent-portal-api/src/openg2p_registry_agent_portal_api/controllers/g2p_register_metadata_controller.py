import logging

from iam_core.user_auth.decorators import requires_auth
from openg2p_fastapi_common.controller import BaseController
from openg2p_registry_core.controller_services import G2PRegisterMetadataControllerService
from openg2p_registry_core.schemas import (
    AllRegistersResponse,
    ChildRegisterData,
    ChildRegistersResponse,
    DashboardRegistersResponse,
    GetAllRegistersRequest,
    GetChildRegistersRequest,
    GetDashboardRegistersRequest,
    GetMasterRegisterRequest,
    GetRegisterFieldsRequest,
    GetRegisterSchemaRequest,
    RegisterData,
    RegisterDataResponse,
    RegisterFieldsDataResponse,
    RegisterSchemaData,
    RegisterSchemaDataResponse,
)

from ..config import Settings
from ..helpers import RequestResponseHelper

_config = Settings.get_config()
_logger = logging.getLogger(_config.logging_default_logger_name)


class G2PRegisterMetadataController(BaseController):
    """Read-only register definition metadata for the agent portal."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.router.tags += ["/register-metadata"]
        self.router.prefix = "/register-metadata"
        self.service = G2PRegisterMetadataControllerService.get_component()
        self.helper = RequestResponseHelper.get_component()

        self.router.add_api_route(
            "/get_all_registers",
            self.get_all_registers,
            responses={200: {"model": AllRegistersResponse}},
            methods=["POST"],
        )
        self.router.add_api_route(
            "/get_dashboard_registers",
            self.get_dashboard_registers,
            responses={200: {"model": DashboardRegistersResponse}},
            methods=["POST"],
        )
        self.router.add_api_route(
            "/get_child_registers",
            self.get_child_registers,
            responses={200: {"model": ChildRegistersResponse}},
            methods=["POST"],
        )
        self.router.add_api_route(
            "/get_master_register",
            self.get_master_register,
            responses={200: {"model": RegisterDataResponse}},
            methods=["POST"],
        )
        self.router.add_api_route(
            "/get_register_schema",
            self.get_register_schema,
            responses={200: {"model": RegisterSchemaDataResponse}},
            methods=["POST"],
        )
        self.router.add_api_route(
            "/get_register_fields",
            self.get_register_fields,
            responses={200: {"model": RegisterFieldsDataResponse}},
            methods=["POST"],
        )

    @requires_auth
    async def get_all_registers(self, request: GetAllRegistersRequest) -> AllRegistersResponse:
        try:
            rows, total_items, number_of_pages = await self.service.get_all_registers(request)
            return self.helper.construct_all_registers_success_response(
                all_registers_list=rows, g2p_request=request,
                number_of_items=total_items, number_of_pages=number_of_pages,
            )
        except Exception as error_exception:
            _logger.error("Error in get_all_registers: %s", error_exception)
            return self.helper.construct_error_response(error_exception, request)

    @requires_auth
    async def get_dashboard_registers(self, request: GetDashboardRegistersRequest) -> DashboardRegistersResponse:
        try:
            rows: list[RegisterData] = await self.service.get_dashboard_registers(request)
            return self.helper.construct_dashboard_registers_success_response(
                dashboard_registers_list=rows, g2p_request=request,
            )
        except Exception as error_exception:
            _logger.error("Error in get_dashboard_registers: %s", error_exception)
            return self.helper.construct_error_response(error_exception, request)

    @requires_auth
    async def get_child_registers(self, request: GetChildRegistersRequest) -> ChildRegistersResponse:
        try:
            rows: list[ChildRegisterData] = await self.service.get_child_registers(request)
            return self.helper.construct_child_registers_success_response(
                child_registers_list=rows, g2p_request=request,
            )
        except Exception as error_exception:
            _logger.error("Error in get_child_registers: %s", error_exception)
            return self.helper.construct_error_response(error_exception, request)

    @requires_auth
    async def get_master_register(self, request: GetMasterRegisterRequest) -> RegisterDataResponse:
        try:
            data: RegisterData | None = await self.service.get_master_register(request)
            return self.helper.construct_register_data_success_response(register_data=data, g2p_request=request)
        except Exception as error_exception:
            _logger.error("Error in get_master_register: %s", error_exception)
            return self.helper.construct_error_response(error_exception, request)

    @requires_auth
    async def get_register_schema(self, request: GetRegisterSchemaRequest) -> RegisterSchemaDataResponse:
        try:
            data: RegisterSchemaData = await self.service.get_register_schema(request)
            return self.helper.construct_register_schema_success_response(register_schema_data=data, g2p_request=request)
        except Exception as error_exception:
            _logger.error("Error in get_register_schema: %s", error_exception)
            return self.helper.construct_error_response(error_exception, request)

    @requires_auth
    async def get_register_fields(self, request: GetRegisterFieldsRequest) -> RegisterFieldsDataResponse:
        try:
            data, total_items, number_of_pages = await self.service.get_register_fields(request)
            return self.helper.construct_register_fields_success_response(
                register_fields_data=data, g2p_request=request,
                number_of_items=total_items, number_of_pages=number_of_pages,
            )
        except Exception as error_exception:
            _logger.error("Error in get_register_fields: %s", error_exception)
            return self.helper.construct_error_response(error_exception, request)
