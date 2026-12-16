"use client";

import { useCallback, useEffect, useState } from "react";
import { toast } from "react-toastify";
import { useRouter } from "@/i18n/navigation";
import { errorMessage, useActivityApi } from "../hooks/useActivityApi";
import { useRegisterHints } from "../hooks/useActivityRegisters";
import type { ActivityContext, PageInfo, JsonValue } from "../types";
import { formatDate, humanize } from "../utils/labels";
import { asGeoDimensions, locationTooltip, lowestLocation } from "../utils/geo";

interface Props {
    registerMnemonic: string;
    hasProjection: boolean;
}

const PAGE_SIZE = 20;

const text = (value: JsonValue | undefined): string =>
    value === null || value === undefined || value === "" ? "—" : typeof value === "object" ? JSON.stringify(value) : String(value);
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
    const router = useRouter();
    const [rows, setRows] = useState<Record<string, JsonValue>[]>([]);
    const [info, setInfo] = useState<PageInfo | null>(null);
    const [page, setPage] = useState(1);
    const [search, setSearch] = useState("");
    const [status, setStatus] = useState<"" | "OPEN" | "CLOSED">("");
    const [loading, setLoading] = useState(true);
    const [picked, setPicked] = useState<string[] | null>(null);

    useEffect(() => {
        try {
            const saved = window.localStorage.getItem(storageKey(registerMnemonic));
            setPicked(saved ? (JSON.parse(saved) as string[]) : null);
        } catch {
            setPicked(null);
        }
    }, [registerMnemonic]);

    const load = useCallback(async () => {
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
            setRows((data ?? []) as unknown as Record<string, JsonValue>[]);
            setInfo(p);
        } catch (error) {
            toast.error(errorMessage(error));
        } finally {
            setLoading(false);
        }
    }, [api, registerMnemonic, hasProjection, page, search, status]);

    useEffect(() => { load(); }, [load]);

    const offered = hasProjection && rows.length
        ? hints.context_columns ?? Object.keys(rows[0]).filter((k) => !BASE.has(k) && !k.endsWith("_id"))
        : [];
    // Where each context is, from the projection's geo dimensions (else its location code).
    const hasLocation = hasProjection && rows.some((r) => asGeoDimensions(r.geo_dimensions) || r.geo_lowest_level_value_id);
    const options = [
        ...offered.map((c) => ({ key: c, label: humanize(c) })),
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
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    onKeyDown={(e) => { if (e.key === "Enter") { setPage(1); load(); } }}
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
                                    {extraColumns.map((c) => <th key={c} className="px-4 py-3 font-medium">{humanize(c)}</th>)}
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
                        {!loading && rows.length === 0 && <tr><td className="px-4 py-6 opacity-70" colSpan={12}>Nothing recorded yet.</td></tr>}
                        {!loading && rows.map((row) => (
                            <tr
                                key={String(row.context_id)}
                                className="border-b border-secondary-second cursor-pointer hover:bg-secondary-first"
                                onClick={() => router.push(`/activity/${registerMnemonic.toLowerCase()}/context/${row.context_id}`)}
                            >
                                {hasProjection ? (
                                    <>
                                        {extraColumns.map((c) => (
                                            <td key={c} className="px-4 py-3 whitespace-nowrap">
                                                {typeof row[c] === "boolean" ? (row[c] ? "Yes" : "No")
                                                    : c.endsWith("_date") ? formatDate(str(row[c]))
                                                    : c === "stage" ? humanize(str(row[c]))
                                                    : text(row[c])}
                                            </td>
                                        ))}
                                        {showLocation && (
                                            <td className="px-4 py-3 whitespace-nowrap" title={locationTooltip(asGeoDimensions(row.geo_dimensions))}>
                                                {lowestLocation(asGeoDimensions(row.geo_dimensions), str(row.geo_lowest_level_value_id))}
                                            </td>
                                        )}
                                        {showActivities && <td className="px-4 py-3">{text(row.activity_count)}</td>}
                                        {showLastActivity && (
                                            <td className="px-4 py-3 whitespace-nowrap">{humanize(str(row.last_activity_type))} · {formatDate(str(row.last_occurred_at))}</td>
                                        )}
                                        <td className="px-4 py-3">{humanize(str(row.context_status))}</td>
                                    </>
                                ) : (
                                    <>
                                        <td className="px-4 py-3">{text(row.context_key)}</td>
                                        <td className="px-4 py-3">{text(row.subject_id)}</td>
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
