
export interface DisplayField {
    field_name: string;
    value: string;
    order: number;
    /** The label the register's search result schema gives the field, e.g. "Cluster ID". */
    display_label?: string | null;
}

export interface RegisterRecord {
    internal_record_id: string;
    functional_record_id: string;
    record_name: string;
    record_image_url: string | null;
    display_fields: DisplayField[];

}

export interface PaginationResponse {
    current_page?: number;
    page_size?: number;
    number_of_items?: number;
    number_of_pages?: number;
}

export interface RegisterRecordsApiResponse {
    records: RegisterRecord[];
    pagination: PaginationResponse;
}

export interface RegisterFlattenedRecord {
    internal_record_id: string;
    functional_record_id: string;
    record_name?: string | null;
    [key: string]: unknown;
}

export interface TabSectionData {
    section_register_id: string;
    records: RegisterFlattenedRecord[];
    is_list: boolean

}

export interface VersionSectionData {
    register_id: string;
    internal_record_id: string;
    tab_id: string;
    truncated_created_date: string;
    section_id: string;
    section_mnemonic: string;
    section_register_id: string;
    is_list: boolean;
    is_primary_section: boolean;
    change_request_id?: string | null;
    submission_id?: string | null;
    created_at?: string | null;
    created_by?: string | null;
    approved_at?: string | null;
    approved_by?: string | null;
    request_id?: string | null;
    records: RegisterFlattenedRecord[];
}

export interface TabSectionNestedData {
    register_id: string;
    section_id: string;
    section_register_id: string;
    is_core_section?: boolean;
    section_mnemonic: string;
    section_description: string;
    documents_required: boolean;
    no_of_verifications_required?: number;
    is_list?: boolean;
    section_weightage?: number;
    section_ui_schema: any; // UISchema
    register_purpose: string;
    register_relation: string;
    [key: string]: unknown;
}

export interface TabSection {
    tab_section_id?: string;
    section_register_id?: string;
    register_id: string;
    section_id: string;
    tab_id: string;
    register_purpose?: string;
    register_relation?: string;
    section_mnemonic?: string;
    section_description?: string;
    documents_required?: boolean;
    section_order: number;
    section_ui_schema?: any; // UISchema
    is_core_section?: boolean;
    is_primary_section?: boolean;
    /** Actual API response wraps section fields inside section_data */
    section_data?: TabSectionNestedData;
}

export interface SectionData {
    internal_record_id: string;
    functional_record_id: string;
    link_internal_record_id: string;
    foundational_id: string;
    link_foundational_id: string;
    created_by: string;
    created_at: string;
    last_approved_at: string;
    last_approved_by: string;
    additionalProp1: Record<string, unknown>;
}
