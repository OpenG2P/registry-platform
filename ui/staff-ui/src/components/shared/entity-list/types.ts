import { ReactNode } from 'react';
import { FilterConfig, FilterRule } from '@/features/filter/types';

export type ViewMode = 'card' | 'list';
export type SortDir = 'asc' | 'desc' | null;

export interface MoreMenuItem {
    id: string;
    label?: string;
    icon?: ReactNode;
    disabled?: boolean;
    divider?: boolean;
    onClick?: () => void;
    children?: MoreMenuItem[];
}

export interface ColumnDef<T> {
    key: string;
    header: string;
    getValue?: (item: T) => string | number | null | undefined;
    render?: (item: T) => ReactNode;
    sortable?: boolean;
    sortKey?: string;
    /**
     * Let the column's header and text wrap onto more lines when the table is short of
     * room, instead of widening the table past the screen. Leave it off for IDs and
     * codes: a line can break at a hyphen.
     */
    wrap?: boolean;
}

export interface EntityListPageProps<T> {
    breadcrumb: { label: string; href?: string }[];

    showPagination?: boolean;
    pageStart?: number;
    pageEnd?: number;
    total?: number;
    onPrev?: () => void;
    onNext?: () => void;

    defaultView?: ViewMode;
    viewStorageKey?: string;

    showSearch?: boolean;
    searchValue?: string;
    searchPlaceholder?: string;
    onSearch?: (value: string) => void;

    showFilters?: boolean;
    appliedFilters?: FilterRule[];
    filterConfig?: FilterConfig[];
    filterLoading?: boolean;
    onApplyFilters?: (filters: FilterRule[]) => void;
    removeFilter?: (index: number) => void;
    clearAllFilters?: () => void;

    items: T[];
    loading?: boolean;
    emptyMessage?: ReactNode;
    skeleton?: ReactNode;

    renderCard: (item: T, index: number) => ReactNode;
    cardLayout?: 'compact' | 'stacked';

    columns: ColumnDef<T>[];
    onRowClick?: (item: T) => void;

    sortBy?: string | null;
    onSortChange?: (sortBy: string | null) => void;

    actions?: ReactNode;
    moreMenuItems?: MoreMenuItem[];

    selectable?: boolean;
    selectedIds?: Set<string>;
    getItemId?: (item: T) => string;
    onToggleSelect?: (id: string) => void;
    onTogglePageSelect?: (ids: string[], selected: boolean) => void;
}
