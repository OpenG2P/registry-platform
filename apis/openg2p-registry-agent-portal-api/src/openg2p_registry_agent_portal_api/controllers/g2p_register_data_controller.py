import logging

from fastapi import Request
from iam_core.user_auth.decorators import data_policy, requires_auth
from openg2p_fastapi_common.controller import BaseController
from openg2p_registry_core.controller_services import G2PRegisterDataControllerService
from openg2p_registry_core.helpers.data_policy_request_helper import get_data_policies
from openg2p_registry_core.schemas import (
    AllowedParentsData,
    AllowedParentsDataResponse,
    ChangesForDateDataResponse,
    GetAllowedParentsForChildSectionRequest,
    GetChangesForDateRequest,
    GetNumberOfVersionsRequest,
    GetRecordHistoryRequest,
    GetRegisterSectionRequest,
    GetRegisterSummaryDataRequest,
    GetRegisterTabRecordsRequest,
    GetSectionRecordsRequest,
    GetSubjectRecordRequest,
    GetVersionDatesRequest,
    GetVersionSectionDataRequest,
    NumberOfVersionsData,
    NumberOfVersionsResponse,
    RecordData,
    RecordDataResponse,
    RecordHistoryDataResponse,
    RecordHistoryListData,
    RegisterSectionData,
    RegisterSectionDataResponse,
    RegisterSummaryData,
    RegisterSummaryDataResponse,
    RegisterTabRecordData,
    RegisterTabRecordsDataResponse,
    SearchRegisterRequest,
    SearchResultsResponse,
    SectionRecordsDataResponse,
    VersionDatesData,
    VersionDatesDataResponse,
    VersionSectionDataData,
    VersionSectionDataResponse,
    VersionsForDateData,
)

from ..config import Settings
from ..helpers import RequestResponseHelper

_config = Settings.get_config()
_logger = logging.getLogger(_config.logging_default_logger_name)


class G2PRegisterDataController(BaseController):
    """Agent register search, open-record, and history reads.

    Published rows are not updated here. An edit is a change request.
    """

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.router.tags += ["/register-data"]
        self.router.prefix = "/register-data"
        self.service = G2PRegisterDataControllerService.get_component()
        self.helper = RequestResponseHelper.get_component()

        self.router.add_api_route(
            "/search_in_a_register",
            self.search_in_a_register,
            responses={200: {"model": SearchResultsResponse}},
            methods=["POST"],
        )
        self.router.add_api_route(
            "/get_subject_record",
            self.get_subject_record,
            responses={200: {"model": RecordDataResponse}},
            methods=["POST"],
        )
        self.router.add_api_route(
            "/get_section_records",
            self.get_section_records,
            responses={200: {"model": SectionRecordsDataResponse}},
            methods=["POST"],
        )
        self.router.add_api_route(
            "/get_tab_records",
            self.get_tab_records,
            responses={200: {"model": RegisterTabRecordsDataResponse}},
            methods=["POST"],
        )
        self.router.add_api_route(
            "/get_schema_definition_for_register_section",
            self.get_schema_definition_for_register_section,
            responses={200: {"model": RegisterSectionDataResponse}},
            methods=["POST"],
        )
        self.router.add_api_route(
            "/get_allowed_parents_for_a_child_section",
            self.get_allowed_parents_for_a_child_section,
            responses={200: {"model": AllowedParentsDataResponse}},
            methods=["POST"],
        )
        self.router.add_api_route(
            "/get_register_summary_data",
            self.get_register_summary_data,
            responses={200: {"model": RegisterSummaryDataResponse}},
            methods=["POST"],
        )
        self.router.add_api_route(
            "/get_number_of_versions",
            self.get_number_of_versions,
            responses={200: {"model": NumberOfVersionsResponse}},
            methods=["POST"],
        )
        self.router.add_api_route(
            "/get_record_history",
            self.get_record_history,
            responses={200: {"model": RecordHistoryDataResponse}},
            methods=["POST"],
        )
        self.router.add_api_route(
            "/get_version_dates",
            self.get_version_dates,
            responses={200: {"model": VersionDatesDataResponse}},
            methods=["POST"],
        )
        self.router.add_api_route(
            "/get_versions_for_a_date",
            self.get_versions_for_a_date,
            responses={200: {"model": ChangesForDateDataResponse}},
            methods=["POST"],
        )
        self.router.add_api_route(
            "/get_version_section_data",
            self.get_version_section_data,
            responses={200: {"model": VersionSectionDataResponse}},
            methods=["POST"],
        )

    @requires_auth
    @data_policy
    async def search_in_a_register(self, http_request: Request, search_register_request: SearchRegisterRequest) -> SearchResultsResponse:
        try:
            search_results_list, total_items, number_of_pages = await self.service.search_in_a_register(
                search_register_request,
                data_policies=get_data_policies(http_request),
            )
            return self.helper.construct_search_results_success_response(
                search_results_list=search_results_list,
                g2p_request=search_register_request,
                number_of_items=total_items,
                number_of_pages=number_of_pages,
            )
        except Exception as error_exception:
            _logger.error("Error in search_in_a_register: %s", error_exception)
            return self.helper.construct_error_response(error_exception, search_register_request)

    @requires_auth
    @data_policy
    async def get_subject_record(self, http_request: Request, get_subject_record_request: GetSubjectRecordRequest) -> RecordDataResponse:
        try:
            record_data: RecordData = await self.service.get_subject_record(
                get_subject_record_request,
                data_policies=get_data_policies(http_request),
            )
            return self.helper.construct_record_success_response(record_data=record_data, g2p_request=get_subject_record_request)
        except Exception as error_exception:
            _logger.error("Error in get_subject_record: %s", error_exception)
            return self.helper.construct_error_response(error_exception, get_subject_record_request)

    @requires_auth
    async def get_section_records(self, get_section_records_request: GetSectionRecordsRequest) -> SectionRecordsDataResponse:
        try:
            section_records: list[RecordData] = await self.service.get_section_records(get_section_records_request)
            return self.helper.construct_section_records_success_response(
                section_records=section_records, g2p_request=get_section_records_request,
            )
        except Exception as error_exception:
            _logger.error("Error in get_section_records: %s", error_exception)
            return self.helper.construct_error_response(error_exception, get_section_records_request)

    @requires_auth
    @data_policy
    async def get_tab_records(
        self, http_request: Request, get_register_tab_records_request: GetRegisterTabRecordsRequest,
    ) -> RegisterTabRecordsDataResponse:
        try:
            tab_records: list[RegisterTabRecordData] = await self.service.get_tab_records(
                get_register_tab_records_request,
                data_policies=get_data_policies(http_request),
            )
            return self.helper.construct_register_tab_records_success_response(
                tab_records=tab_records, g2p_request=get_register_tab_records_request,
            )
        except Exception as error_exception:
            _logger.error("Error in get_tab_records: %s", error_exception)
            return self.helper.construct_error_response(error_exception, get_register_tab_records_request)

    @requires_auth
    async def get_schema_definition_for_register_section(
        self, get_register_section_request: GetRegisterSectionRequest,
    ) -> RegisterSectionDataResponse:
        try:
            register_section_data: RegisterSectionData = await self.service.get_register_section(get_register_section_request)
            return self.helper.construct_register_section_success_response(
                register_section_data=register_section_data, g2p_request=get_register_section_request,
            )
        except Exception as error_exception:
            _logger.error("Error in get_schema_definition_for_register_section: %s", error_exception)
            return self.helper.construct_error_response(error_exception, get_register_section_request)

    @requires_auth
    async def get_allowed_parents_for_a_child_section(
        self, get_allowed_parents_request: GetAllowedParentsForChildSectionRequest,
    ) -> AllowedParentsDataResponse:
        try:
            allowed_parents_data: AllowedParentsData = await self.service.get_allowed_parents_for_child_section(
                get_allowed_parents_request,
            )
            return self.helper.construct_allowed_parents_success_response(
                allowed_parents_data=allowed_parents_data, g2p_request=get_allowed_parents_request,
            )
        except Exception as error_exception:
            _logger.error("Error in get_allowed_parents_for_a_child_section: %s", error_exception)
            return self.helper.construct_error_response(error_exception, get_allowed_parents_request)

    @requires_auth
    @data_policy
    async def get_register_summary_data(
        self, http_request: Request, get_register_summary_data_request: GetRegisterSummaryDataRequest,
    ) -> RegisterSummaryDataResponse:
        try:
            register_summary_data_list: list[RegisterSummaryData] = await self.service.get_register_summary_data(
                get_register_summary_data_request,
                data_policies=get_data_policies(http_request),
            )
            return self.helper.construct_register_summary_data_success_response(
                register_summary_data_list=register_summary_data_list, g2p_request=get_register_summary_data_request,
            )
        except Exception as error_exception:
            _logger.error("Error in get_register_summary_data: %s", error_exception)
            return self.helper.construct_error_response(error_exception, get_register_summary_data_request)

    @requires_auth
    async def get_number_of_versions(self, request: GetNumberOfVersionsRequest) -> NumberOfVersionsResponse:
        try:
            data: NumberOfVersionsData = await self.service.get_number_of_versions(request)
            return self.helper.construct_number_of_versions_success_response(number_of_versions_data=data, g2p_request=request)
        except Exception as error_exception:
            _logger.error("Error in get_number_of_versions: %s", error_exception)
            return self.helper.construct_error_response(error_exception, request)

    @requires_auth
    @data_policy
    async def get_record_history(self, http_request: Request, request: GetRecordHistoryRequest) -> RecordHistoryDataResponse:
        try:
            data: RecordHistoryListData = await self.service.get_record_history(
                request, data_policies=get_data_policies(http_request),
            )
            return self.helper.construct_record_history_success_response(record_history_data=data, g2p_request=request)
        except Exception as error_exception:
            _logger.error("Error in get_record_history: %s", error_exception)
            return self.helper.construct_error_response(error_exception, request)

    @requires_auth
    async def get_version_dates(self, request: GetVersionDatesRequest) -> VersionDatesDataResponse:
        try:
            data: VersionDatesData = await self.service.get_version_dates(request)
            return self.helper.construct_version_dates_success_response(version_dates_data=data, g2p_request=request)
        except Exception as error_exception:
            _logger.error("Error in get_version_dates: %s", error_exception)
            return self.helper.construct_error_response(error_exception, request)

    @requires_auth
    async def get_versions_for_a_date(self, request: GetChangesForDateRequest) -> ChangesForDateDataResponse:
        try:
            data: VersionsForDateData = await self.service.get_versions_for_a_date(request)
            return self.helper.construct_changes_for_date_success_response(changes_for_date_data=data, g2p_request=request)
        except Exception as error_exception:
            _logger.error("Error in get_versions_for_a_date: %s", error_exception)
            return self.helper.construct_error_response(error_exception, request)

    @requires_auth
    async def get_version_section_data(self, request: GetVersionSectionDataRequest) -> VersionSectionDataResponse:
        try:
            data: VersionSectionDataData = await self.service.get_version_section_data(request)
            return self.helper.construct_version_section_data_success_response(version_section_data=data, g2p_request=request)
        except Exception as error_exception:
            _logger.error("Error in get_version_section_data: %s", error_exception)
            return self.helper.construct_error_response(error_exception, request)
