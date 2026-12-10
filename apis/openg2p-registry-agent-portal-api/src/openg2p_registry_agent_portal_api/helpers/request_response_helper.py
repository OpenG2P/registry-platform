from datetime import datetime
from typing import Any, List, Optional

from openg2p_fastapi_common.schemas import (
    G2PPaginationResponse,
    G2PRequest,
    G2PResponse,
    G2PResponseBody,
    G2PResponseHeader,
    G2PResponseStatus,
)
from openg2p_fastapi_common.service import BaseService
from openg2p_registry_core.errors import G2PRegistryErrorCodes, G2PRegistryException
from openg2p_registry_core.schemas import (
    AllRegistersRegisterData,
    AllRegistersResponse,
    AllRegistersResponseBody,
    AllowedParentsData,
    AllowedParentsDataResponse,
    AllowedParentsDataResponseBody,
    ChangesForDateDataResponse,
    ChangesForDateDataResponseBody,
    ChildRegisterData,
    ChildRegistersResponse,
    ChildRegistersResponseBody,
    DashboardRegistersResponse,
    DashboardRegistersResponseBody,
    G2PRegisterSectionData,
    G2PRegisterUITabData,
    G2PRegisterUITabSectionData,
    IntakeFormSubmissionsSummaryData,
    IntakeFormSubmissionsSummaryResponse,
    IntakeFormSubmissionsSummaryResponseBody,
    NumberOfVersionsData,
    NumberOfVersionsResponse,
    NumberOfVersionsResponseBody,
    RecordData,
    RecordDataResponse,
    RecordDataResponseBody,
    RecordHistoryDataResponse,
    RecordHistoryDataResponseBody,
    RecordHistoryListData,
    RegisterData,
    RegisterDataResponse,
    RegisterDataResponseBody,
    RegisterFieldsData,
    RegisterFieldsDataResponse,
    RegisterFieldsDataResponseBody,
    RegisterSchemaData,
    RegisterSchemaDataResponse,
    RegisterSchemaDataResponseBody,
    RegisterSectionData,
    RegisterSectionDataResponse,
    RegisterSectionDataResponseBody,
    RegisterSectionIdData,
    RegisterSectionMetadataDataResponse,
    RegisterSectionMetadataDataResponseBody,
    RegisterSectionMetadataListResponse,
    RegisterSectionMetadataListResponseBody,
    RegisterSectionMetadataUISchemaDataResponse,
    RegisterSectionMetadataUISchemaDataResponseBody,
    RegisterSectionUISchemaData,
    RegisterSummaryData,
    RegisterSummaryDataResponse,
    RegisterSummaryDataResponseBody,
    RegisterTabMetadataDataResponse,
    RegisterTabMetadataDataResponseBody,
    RegisterTabMetadataListResponse,
    RegisterTabMetadataListResponseBody,
    RegisterTabRecordData,
    RegisterTabRecordsDataResponse,
    RegisterTabRecordsDataResponseBody,
    RegisterTabSectionsDataResponse,
    RegisterTabSectionsDataResponseBody,
    SearchResultData,
    SearchResultsResponse,
    SearchResultsResponseBody,
    SectionRecordsDataResponse,
    SectionRecordsDataResponseBody,
    VersionDatesData,
    VersionDatesDataResponse,
    VersionDatesDataResponseBody,
    VersionSectionDataData,
    VersionSectionDataResponse,
    VersionSectionDataResponseBody,
    VersionsForDateData,
)


class RequestResponseHelper(BaseService):
    """Builds the standard G2P response envelope."""

    @staticmethod
    def _header(
        request: Optional[G2PRequest],
        status: G2PResponseStatus,
        code: str = "",
        message: str = "",
    ) -> G2PResponseHeader:
        return G2PResponseHeader(
            request_id=request.request_header.request_id if request else "",
            response_status=status,
            response_error_code=code,
            response_error_message=message,
            response_timestamp=datetime.now(),
        )

    def success(self, response_cls: Any, body_cls: Any, payload: Any, request=None) -> Any:
        return response_cls(
            response_header=self._header(request, G2PResponseStatus.SUCCESS),
            response_body=body_cls(response_payload=payload),
        )

    def error(
        self, response_cls: Any, body_cls: Any, code: str, message: str, request=None
    ) -> Any:
        return response_cls(
            response_header=self._header(
                # G2PResponseStatus has exactly two members, SUCCESS and ERROR.
                # FAILURE does not exist, and referencing it raised AttributeError
                # from inside the error path itself — so every handled error
                # (record not found, not eligible, authentication expired) was
                # returned to the agent as a bare HTTP 500 "Unknown Error."
                request, G2PResponseStatus.ERROR, code, message
            ),
            response_body=body_cls(response_payload=None),
        )

    def construct_error_response(self, error: Exception, g2p_request: G2PRequest = None) -> G2PResponse:
        if isinstance(error, G2PRegistryException):
            error_code = error.code
            error_message = error.message
        else:
            error_code = G2PRegistryErrorCodes.UNEXPECTED_ERROR.value[1]
            error_message = G2PRegistryErrorCodes.UNEXPECTED_ERROR.value[0]

        request_id = g2p_request.request_header.request_id if g2p_request else ""
        return G2PResponse(
            response_header=G2PResponseHeader(
                request_id=request_id,
                response_status=G2PResponseStatus.ERROR,
                response_error_code=error_code,
                response_error_message=error_message,
                response_timestamp=datetime.now(),
            ),
            response_body=G2PResponseBody(
                pagination_response=None,
                response_payload=None,
            ),
        )

    def construct_success_response(
        self,
        response_body: G2PResponseBody,
        request: G2PRequest,
        pagination_response: Optional[G2PPaginationResponse] = None,
    ) -> G2PResponse:
        request_id = request.request_header.request_id if request else ""
        if pagination_response is not None:
            response_body.pagination_response = pagination_response
        return G2PResponse(
            response_header=G2PResponseHeader(
                request_id=request_id,
                response_status=G2PResponseStatus.SUCCESS,
                response_error_code="",
                response_error_message="",
                response_timestamp=datetime.now(),
            ),
            response_body=response_body,
        )

    def _ok(self, response_cls, body_cls, payload, g2p_request=None, pagination=None):
        request_id = g2p_request.request_header.request_id if g2p_request else ""
        return response_cls(
            response_header=G2PResponseHeader(
                request_id=request_id,
                response_status=G2PResponseStatus.SUCCESS,
                response_error_code="",
                response_error_message="",
                response_timestamp=datetime.now(),
            ),
            response_body=body_cls(
                response_payload=payload,
                pagination_response=pagination,
            ),
        )

    def _pages(self, number_of_items, number_of_pages):
        if number_of_items is None or number_of_pages is None:
            return None
        return G2PPaginationResponse(
            number_of_items=number_of_items,
            number_of_pages=number_of_pages,
        )

    def construct_all_registers_success_response(
        self, all_registers_list: List[AllRegistersRegisterData], g2p_request=None,
        number_of_items: int = None, number_of_pages: int = None,
    ) -> AllRegistersResponse:
        return self._ok(
            AllRegistersResponse, AllRegistersResponseBody, all_registers_list, g2p_request,
            self._pages(number_of_items, number_of_pages),
        )

    def construct_dashboard_registers_success_response(
        self, dashboard_registers_list: List[RegisterData], g2p_request=None,
    ) -> DashboardRegistersResponse:
        return self._ok(DashboardRegistersResponse, DashboardRegistersResponseBody, dashboard_registers_list, g2p_request)

    def construct_child_registers_success_response(
        self, child_registers_list: List[ChildRegisterData], g2p_request=None,
    ) -> ChildRegistersResponse:
        return self._ok(ChildRegistersResponse, ChildRegistersResponseBody, child_registers_list, g2p_request)

    def construct_register_data_success_response(self, register_data: RegisterData, g2p_request=None) -> RegisterDataResponse:
        return self._ok(RegisterDataResponse, RegisterDataResponseBody, register_data, g2p_request)

    def construct_register_schema_success_response(
        self, register_schema_data: RegisterSchemaData, g2p_request=None,
    ) -> RegisterSchemaDataResponse:
        return self._ok(RegisterSchemaDataResponse, RegisterSchemaDataResponseBody, register_schema_data, g2p_request)

    def construct_register_fields_success_response(
        self, register_fields_data: RegisterFieldsData, g2p_request=None,
        number_of_items: int = None, number_of_pages: int = None,
    ) -> RegisterFieldsDataResponse:
        return self._ok(
            RegisterFieldsDataResponse, RegisterFieldsDataResponseBody, register_fields_data, g2p_request,
            self._pages(number_of_items, number_of_pages),
        )

    def construct_search_results_success_response(
        self, search_results_list: List[SearchResultData], g2p_request=None,
        number_of_items: int = 0, number_of_pages: int = 0,
    ) -> SearchResultsResponse:
        pagination = None
        if number_of_items > 0 or number_of_pages > 0:
            pagination = G2PPaginationResponse(number_of_items=number_of_items, number_of_pages=number_of_pages)
        return self._ok(SearchResultsResponse, SearchResultsResponseBody, search_results_list, g2p_request, pagination)

    def construct_record_success_response(self, record_data: RecordData, g2p_request=None) -> RecordDataResponse:
        return self._ok(RecordDataResponse, RecordDataResponseBody, record_data, g2p_request)

    def construct_register_summary_data_success_response(
        self, register_summary_data_list: List[RegisterSummaryData], g2p_request=None,
    ) -> RegisterSummaryDataResponse:
        return self._ok(
            RegisterSummaryDataResponse, RegisterSummaryDataResponseBody, register_summary_data_list, g2p_request,
        )

    def construct_register_section_success_response(
        self, register_section_data: RegisterSectionData, g2p_request=None,
    ) -> RegisterSectionDataResponse:
        return self._ok(RegisterSectionDataResponse, RegisterSectionDataResponseBody, register_section_data, g2p_request)

    def construct_section_records_success_response(
        self, section_records: List[RecordData], g2p_request=None,
    ) -> SectionRecordsDataResponse:
        return self._ok(SectionRecordsDataResponse, SectionRecordsDataResponseBody, section_records, g2p_request)

    def construct_register_tab_records_success_response(
        self, tab_records: List[RegisterTabRecordData], g2p_request=None,
    ) -> RegisterTabRecordsDataResponse:
        return self._ok(RegisterTabRecordsDataResponse, RegisterTabRecordsDataResponseBody, tab_records, g2p_request)

    def construct_allowed_parents_success_response(
        self, allowed_parents_data: AllowedParentsData, g2p_request=None,
    ) -> AllowedParentsDataResponse:
        return self._ok(AllowedParentsDataResponse, AllowedParentsDataResponseBody, allowed_parents_data, g2p_request)

    def construct_number_of_versions_success_response(
        self, number_of_versions_data: NumberOfVersionsData, g2p_request=None,
    ) -> NumberOfVersionsResponse:
        return self._ok(NumberOfVersionsResponse, NumberOfVersionsResponseBody, number_of_versions_data, g2p_request)

    def construct_record_history_success_response(
        self, record_history_data: RecordHistoryListData, g2p_request=None,
    ) -> RecordHistoryDataResponse:
        return self._ok(RecordHistoryDataResponse, RecordHistoryDataResponseBody, record_history_data, g2p_request)

    def construct_version_dates_success_response(
        self, version_dates_data: VersionDatesData, g2p_request=None,
    ) -> VersionDatesDataResponse:
        return self._ok(VersionDatesDataResponse, VersionDatesDataResponseBody, version_dates_data, g2p_request)

    def construct_changes_for_date_success_response(
        self, changes_for_date_data: VersionsForDateData, g2p_request=None,
    ) -> ChangesForDateDataResponse:
        return self._ok(ChangesForDateDataResponse, ChangesForDateDataResponseBody, changes_for_date_data, g2p_request)

    def construct_version_section_data_success_response(
        self, version_section_data: VersionSectionDataData, g2p_request=None,
    ) -> VersionSectionDataResponse:
        return self._ok(VersionSectionDataResponse, VersionSectionDataResponseBody, version_section_data, g2p_request)

    def construct_intake_form_submissions_summary_success_response(
        self, summary_data: IntakeFormSubmissionsSummaryData, g2p_request=None,
    ) -> IntakeFormSubmissionsSummaryResponse:
        return self._ok(
            IntakeFormSubmissionsSummaryResponse, IntakeFormSubmissionsSummaryResponseBody, summary_data, g2p_request,
        )

    def construct_register_tab_metadata_success_response(
        self, register_tab_data, g2p_request=None,
    ) -> RegisterTabMetadataDataResponse:
        return self._ok(RegisterTabMetadataDataResponse, RegisterTabMetadataDataResponseBody, register_tab_data, g2p_request)

    def construct_register_tab_metadata_list_success_response(
        self, register_tabs_list: List[G2PRegisterUITabData], g2p_request=None,
        number_of_items: int = None, number_of_pages: int = None,
    ) -> RegisterTabMetadataListResponse:
        return self._ok(
            RegisterTabMetadataListResponse, RegisterTabMetadataListResponseBody, register_tabs_list, g2p_request,
            self._pages(number_of_items, number_of_pages),
        )

    def construct_register_tab_sections_success_response(
        self, register_tab_sections_list: List[G2PRegisterUITabSectionData], g2p_request=None,
        number_of_items: int = None, number_of_pages: int = None,
    ) -> RegisterTabSectionsDataResponse:
        return self._ok(
            RegisterTabSectionsDataResponse, RegisterTabSectionsDataResponseBody, register_tab_sections_list,
            g2p_request, self._pages(number_of_items, number_of_pages),
        )

    def construct_register_section_metadata_success_response(
        self, register_section_data: G2PRegisterSectionData | RegisterSectionIdData | None, g2p_request=None,
    ) -> RegisterSectionMetadataDataResponse:
        return self._ok(
            RegisterSectionMetadataDataResponse, RegisterSectionMetadataDataResponseBody, register_section_data, g2p_request,
        )

    def construct_register_section_metadata_list_success_response(
        self, register_sections_list: List[G2PRegisterSectionData], g2p_request=None,
        number_of_items: int = None, number_of_pages: int = None,
    ) -> RegisterSectionMetadataListResponse:
        return self._ok(
            RegisterSectionMetadataListResponse, RegisterSectionMetadataListResponseBody, register_sections_list,
            g2p_request, self._pages(number_of_items, number_of_pages),
        )

    def construct_register_section_metadata_ui_schema_success_response(
        self, register_section_ui_schema_data: RegisterSectionUISchemaData, g2p_request=None,
    ) -> RegisterSectionMetadataUISchemaDataResponse:
        return self._ok(
            RegisterSectionMetadataUISchemaDataResponse,
            RegisterSectionMetadataUISchemaDataResponseBody,
            register_section_ui_schema_data,
            g2p_request,
        )
