"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "react-toastify";
import { useRouter } from "@/i18n/navigation";
import { errorMessage, useActivityApi } from "../hooks/useActivityApi";
import { useRegisterHints } from "../hooks/useActivityRegisters";
import { useActivityTypes } from "../hooks/useActivityTypes";
import type { ActivityContext, PageInfo, JsonValue } from "../types";
import { codeLabelFrom, formatDate, humanize, readableValue, sharedFieldTitle } from "../utils/labels";
import { asGeoDimensions, locationTooltip, lowestLocation } from "../utils/geo";

interface Props {
    registerMnemonic: string;
    hasProjection: boolean;
}

const PAGE_SIZE = 20;
const SEARCH_DELAY_MS = 400;

const str = (value: JsonValue | undefined): string | undefined =>
    value === null || value === undefined ? undefined : String(value);
// Projection columns every register has; the rest are the register's own, shown after these.
const BASE = new Set([
    "context_id", "context_key", "subject_type", "context_status", "activity_count", "last_activity_id",
    "last_activity_type", "last_occurred_at", "last_recorded_at", "projected_at", "geo_code_hierarchy_json",
    "geo_lowest_level_value_id", "geo_dimensions", "replaces_context_id", "replaced_by_context_id",
]);

// Columns that are not projection fields, offered in the Columns menu by these keys.
const LOCATION = "location";
const ACTIVITIES = "activity_count";
const LAST_ACTIVITY = "last_activity";
const MAX_DEFAULT_COLUMNS = 8;

const storageKey = (registerMnemonic: string) => `activity-context-columns:${registerMnemonic}`;

/**
 * The register's contexts (e.g. crop seasons). With a projection, each row is the
 * context's current state; without one, the contexts themselves. Filtered by
 * status; the Columns menu picks the columns shown (remembered in this browser),
 * starting from the register's default columns.
 */
export default function ContextList({ registerMnemonic, hasProjection }: Props) {
    const api = useActivityApi();
    const { hints } = useRegisterHints(registerMnemonic);
    const { types } = useActivityTypes(registerMnemonic);
    const codeLabel = codeLabelFrom(types);
    const router = useRouter();
    const [rows, setRows] = useState<Record<string, JsonValue>[]>([]);
    const [info, setInfo] = useState<PageInfo | null>(null);
    const [page, setPage] = useState(1);
    // What is typed, and the search in force (after a pause or Enter).
    const [searchInput, setSearchInput] = useState("");
    const [search, setSearch] = useState("");
    const [status, setStatus] = useState<"" | "OPEN" | "CLOSED">("");
    const [loading, setLoading] = useState(true);
    const [loadError, setLoadError] = useState<string | null>(null);
    const [picked, setPicked] = useState<string[] | null>(null);
    // The projection's columns from the last page that had rows: a search with no results keeps them.
    const [knownColumns, setKnownColumns] = useState<string[]>([]);
    const requestRef = useRef(0);

    useEffect(() => {
        try {
            const saved = window.localStorage.getItem(storageKey(registerMnemonic));
            setPicked(saved ? (JSON.parse(saved) as string[]) : null);
        } catch {
            setPicked(null);
        }
    }, [registerMnemonic]);

    const load = useCallback(async () => {
        const request = ++requestRef.current;
        setLoading(true);
        try {
            const pagination = { current_page: page, page_size: PAGE_SIZE, search_text: search || undefined };
            const { data, pagination: p } = hasProjection
                ? await api<Record<string, JsonValue>[]>("search_projections", {
                    register_mnemonic: registerMnemonic,
                    filters: status ? { context_status: status } : undefined,
                }, pagination)
                : await api<ActivityContext[]>("search_contexts", {
                    register_mnemonic: registerMnemonic,
                    status: status || undefined,
                }, pagination);
            if (request !== requestRef.current) return;
            const loaded = (data ?? []) as unknown as Record<string, JsonValue>[];
            setRows(loaded);
            setInfo(p);
            setLoadError(null);
            if (loaded.length) setKnownColumns(Object.keys(loaded[0]));
        } catch (error) {
            if (request !== requestRef.current) return;
            setRows([]);
            setInfo(null);
            setLoadError(errorMessage(error));
            toast.error(errorMessage(error));
        } finally {
            if (request === requestRef.current) setLoading(false);
        }
    }, [api, registerMnemonic, hasProjection, page, search, status]);

    useEffect(() => { load(); }, [load]);

    // Typing searches after a pause, from the first page.
    useEffect(() => {
        if (searchInput === search) return;
        const timer = setTimeout(() => { setPage(1); setSearch(searchInput); }, SEARCH_DELAY_MS);
        return () => clearTimeout(timer);
    }, [searchInput, search]);

    const offered = hasProjection
        ? hints.context_columns ?? knownColumns.filter((k) => !BASE.has(k) && !k.endsWith("_id"))
        : [];
    const columnTitle = (c: string) => sharedFieldTitle(types, c);
    // A cell: dates as dates, codes by their labels (e.g. CROP_TEFF → Teff), decimals rounded.
    const cell = (c: string, value: JsonValue | undefined) => {
        if (value === null || value === undefined || value === "") return "—";
        if (typeof value === "boolean") return value ? "Yes" : "No";
        if (c.endsWith("_date")) return formatDate(str(value));
        if (c === "stage" && !codeLabel(value)) return humanize(str(value));
        return readableValue(value, types, codeLabel);
    };
    const typeName = (code: JsonValue | undefined) => types.find((t) => t.activity_type === code)?.display_name ?? humanize(str(code));
    // Where each context is, from the projection's geo dimensions (else its location code).
    const hasLocation = hasProjection && (rows.some((r) => asGeoDimensions(r.geo_dimensions) || r.geo_lowest_level_value_id)
        || knownColumns.includes("geo_dimensions"));
    const options = [
        ...offered.map((c) => ({ key: c, label: columnTitle(c) })),
        ...(hasLocation ? [{ key: LOCATION, label: "Location" }] : []),
        { key: ACTIVITIES, label: "Activities" },
        { key: LAST_ACTIVITY, label: "Last activity" },
    ];
    const defaults = hints.context_default_columns ?? [...offered.slice(0, MAX_DEFAULT_COLUMNS), LOCATION, ACTIVITIES, LAST_ACTIVITY];
    const visible = new Set(picked ?? defaults);
    const extraColumns = offered.filter((c) => visible.has(c));
    const showLocation = hasLocation && visible.has(LOCATION);
    const showActivities = visible.has(ACTIVITIES);
    const showLastActivity = visible.has(LAST_ACTIVITY);

    const pick = (next: string[] | null) => {
        setPicked(next);
        try {
            if (next) window.localStorage.setItem(storageKey(registerMnemonic), JSON.stringify(next));
            else window.localStorage.removeItem(storageKey(registerMnemonic));
        } catch {
            // not remembered; the choice still applies on this page
        }
    };
    const toggle = (key: string) =>
        pick(options.map((o) => o.key).filter((k) => (k === key ? !visible.has(k) : visible.has(k))));

    return (
        <div className="flex flex-col gap-3">
            <div className="flex flex-wrap items-center gap-3">
                <input
                    aria-label="Search"
                    placeholder={hints.context_search_placeholder ?? "Search by key…"}
                    className="border border-secondary-second rounded-md px-2 py-1.5 bg-neutral-second text-sm w-full max-w-md"
                    value={searchInput}
                    onChange={(e) => setSearchInput(e.target.value)}
                    onKeyDown={(e) => { if (e.key === "Enter") { setPage(1); setSearch(searchInput); } }}
                />
                <select
                    aria-label="Status"
                    className="border border-secondary-second rounded-md px-2 py-1.5 bg-neutral-second text-sm"
                    value={status}
                    onChange={(e) => { setPage(1); setStatus(e.target.value as "" | "OPEN" | "CLOSED"); }}
                >
                    <option value="">All statuses</option>
                    <option value="OPEN">Open</option>
                    <option value="CLOSED">Closed</option>
                </select>
                {hasProjection && options.length > 0 && (
                    <details className="relative">
                        <summary className="cursor-pointer list-none border border-secondary-second rounded-md px-3 py-1.5 bg-neutral-second text-sm">
                            Columns
                        </summary>
                        <div className="absolute z-10 mt-1 min-w-52 rounded-md border border-secondary-second bg-neutral-second p-2 shadow-md flex flex-col gap-1 text-sm">
                            {options.map((o) => (
                                <label key={o.key} className="flex items-center gap-2 px-1 py-0.5 cursor-pointer">
                                    <input type="checkbox" checked={visible.has(o.key)} onChange={() => toggle(o.key)} />
                                    {o.label}
                                </label>
                            ))}
                            <button type="button" className="mt-1 self-start px-1 text-xs underline" onClick={() => pick(null)}>
                                Default columns
                            </button>
                        </div>
                    </details>
                )}
            </div>
            <div className="overflow-x-auto rounded-[10px] bg-neutral-second">
                <table className="w-full text-sm">
                    <thead>
                        <tr className="text-left border-b border-secondary-second">
                            {hasProjection ? (
                                <>
                                    {extraColumns.map((c) => <th key={c} className="px-4 py-3 font-medium">{columnTitle(c)}</th>)}
                                    {showLocation && <th className="px-4 py-3 font-medium">Location</th>}
                                    {showActivities && <th className="px-4 py-3 font-medium">Activities</th>}
                                    {showLastActivity && <th className="px-4 py-3 font-medium">Last activity</th>}
                                    <th className="px-4 py-3 font-medium">Status</th>
                                </>
                            ) : (
                                <>
                                    <th className="px-4 py-3 font-medium">Context</th>
                                    <th className="px-4 py-3 font-medium">Subject</th>
                                    <th className="px-4 py-3 font-medium">Opened</th>
                                    <th className="px-4 py-3 font-medium">Status</th>
                                </>
                            )}
                        </tr>
                    </thead>
                    <tbody>
                        {loading && <tr><td className="px-4 py-6 opacity-70" colSpan={12}>Loading…</td></tr>}
                        {!loading && loadError && <tr><td className="px-4 py-6 text-toast-failed" colSpan={12}>Could not load the list: {loadError}</td></tr>}
                        {!loading && !loadError && rows.length === 0 && (
                            <tr><td className="px-4 py-6 opacity-70" colSpan={12}>{search || status ? "Nothing matches." : "Nothing recorded yet."}</td></tr>
                        )}
                        {!loading && rows.map((row) => (
                            <tr
                                key={String(row.context_id)}
                                className="border-b border-secondary-second cursor-pointer hover:bg-secondary-first"
                                onClick={() => router.push(`/activity/${registerMnemonic.toLowerCase()}/context/${row.context_id}`)}
                            >
                                {hasProjection ? (
                                    <>
                                        {extraColumns.map((c) => (
                                            <td key={c} className="px-4 py-3 whitespace-nowrap">{cell(c, row[c])}</td>
                                        ))}
                                        {showLocation && (
                                            <td className="px-4 py-3 whitespace-nowrap" title={locationTooltip(asGeoDimensions(row.geo_dimensions))}>
                                                {lowestLocation(asGeoDimensions(row.geo_dimensions), str(row.geo_lowest_level_value_id))}
                                            </td>
                                        )}
                                        {showActivities && <td className="px-4 py-3">{cell(ACTIVITIES, row.activity_count)}</td>}
                                        {showLastActivity && (
                                            <td className="px-4 py-3 whitespace-nowrap">{typeName(row.last_activity_type)} · {formatDate(str(row.last_occurred_at))}</td>
                                        )}
                                        <td className="px-4 py-3">{humanize(str(row.context_status))}</td>
                                    </>
                                ) : (
                                    <>
                                        <td className="px-4 py-3">{cell("context_key", row.context_key)}</td>
                                        <td className="px-4 py-3">{cell("subject_id", row.subject_id)}</td>
                                        <td className="px-4 py-3">{formatDate(str(row.opened_at))}</td>
                                        <td className="px-4 py-3">{humanize(str(row.status))}</td>
                                    </>
                                )}
                            </tr>
                        ))}
                    </tbody>
                </table>
            </div>
            {info && info.number_of_pages > 1 && (
                <div className="flex items-center justify-end gap-3 text-sm">
                    <span>{info.number_of_items} · page {page} of {info.number_of_pages}</span>
                    <button type="button" className="px-3 py-1 rounded-md border border-secondary-second disabled:opacity-40" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
                    <button type="button" className="px-3 py-1 rounded-md border border-secondary-second disabled:opacity-40" disabled={page >= info.number_of_pages} onClick={() => setPage(page + 1)}>Next</button>
                </div>
            )}
        </div>
    );
}
