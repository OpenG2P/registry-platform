"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "react-toastify";
import { errorMessage, useActivityApi } from "../hooks/useActivityApi";
import { useRegisterHints } from "../hooks/useActivityRegisters";
import type { Activity, ActivityType, JsonValue, PageInfo } from "../types";
import { formatEc } from "../utils/ethiopianCalendar";
import { displayValue, fieldLabel, formatDateTime } from "../utils/labels";
import { activityLocationFallback, locationTooltip, lowestLocation } from "../utils/geo";
import ActivityDetail from "./ActivityDetail";
import { StatusBadge, VerificationBadge, WarningCount, isInactive } from "./StatusBadges";

interface Props {
    registerMnemonic: string;
    types: ActivityType[];
    byType: Record<string, ActivityType>;
    /** Restrict to one context (the crop-season page) or one subject. */
    contextId?: string;
    subjectId?: string;
    /** Show superseded and voided activities too (timeline view). */
    timeline?: boolean;
    refreshKey?: number;
    /** Values every row shares (a context's own fields): a row's details leave out a field with that value. */
    sameForAll?: Record<string, JsonValue>;
    /** An activity was verified, rejected, corrected or voided here (e.g. the page shows state that depends on it). */
    onChanged?: () => void;
    /** Whether the context is closed (the crop-season page knows; elsewhere the drawer looks it up). */
    contextClosed?: boolean;
    /** Search text to start with (e.g. from the home page's search). */
    initialSearch?: string;
    /** Open this activity's details (e.g. one a message named); changes each time it is asked. */
    openActivityId?: string;
}

const PAGE_SIZE = 20;
const SEARCH_DELAY_MS = 400;

/** Activities as a filterable, paged list; a row opens the detail panel. */
export default function ActivityList({
    registerMnemonic, types, byType, contextId, subjectId, timeline, refreshKey, sameForAll, onChanged,
    contextClosed, initialSearch = "", openActivityId,
}: Props) {
    const api = useActivityApi();
    const { hints } = useRegisterHints(registerMnemonic);
    const isShared = (field: string, value: JsonValue | undefined) => {
        const shared = sameForAll?.[field];
        return shared !== undefined && shared !== null && typeof shared !== "object" && value !== undefined
            && value !== null && typeof value !== "object" && String(value) === String(shared);
    };
    // The register's summary fields; otherwise the first few plain payload fields. Either way, not the
    // fields every row shares (on a crop season's timeline: its farmer, plot and crop).
    const summaryFields = (a: Activity) => (hints.summary_fields
        ?? Object.keys(a.payload ?? {}).filter((f) => typeof a.payload[f] !== "object").slice(0, 4))
        .filter((f) => !isShared(f, a.payload?.[f]));
    const [rows, setRows] = useState<Activity[]>([]);
    const [page, setPage] = useState(1);
    const [info, setInfo] = useState<PageInfo | null>(null);
    const [loading, setLoading] = useState(true);
    const [loadError, setLoadError] = useState<string | null>(null);
    const [typeFilter, setTypeFilter] = useState("");
    const [verification, setVerification] = useState("");
    const [includeInactive, setIncludeInactive] = useState(!!timeline);
    // What is typed, and the search in force (after a pause or Enter).
    const [searchInput, setSearchInput] = useState(initialSearch);
    const [search, setSearch] = useState(initialSearch);
    const [selected, setSelected] = useState<Activity | null>(null);
    // Only the latest request's answer is shown: an earlier, slower one is ignored.
    const requestRef = useRef(0);

    const load = useCallback(async () => {
        const request = ++requestRef.current;
        setLoading(true);
        try {
            if (timeline && (contextId || subjectId)) {
                const { data } = await api<Activity[]>("get_timeline", {
                    register_mnemonic: registerMnemonic, context_id: contextId, subject_id: subjectId,
                    include_inactive: includeInactive,
                });
                if (request !== requestRef.current) return;
                setRows(data ?? []);
                setInfo(null);
            } else {
                const { data, pagination } = await api<Activity[]>(
                    "search_activities",
                    {
                        register_mnemonic: registerMnemonic,
                        activity_types: typeFilter ? [typeFilter] : undefined,
                        verification_statuses: verification ? [verification] : undefined,
                        statuses: includeInactive ? ["ACTIVE", "SUPERSEDED", "VOIDED"] : undefined,
                        context_id: contextId,
                        subject_id: subjectId,
                    },
                    { current_page: page, page_size: PAGE_SIZE, search_text: search || undefined },
                );
                if (request !== requestRef.current) return;
                setRows(data ?? []);
                setInfo(pagination);
            }
            setLoadError(null);
        } catch (error) {
            if (request !== requestRef.current) return;
            // Not the old rows under the new filter: say the list could not be loaded.
            setRows([]);
            setInfo(null);
            setLoadError(errorMessage(error));
        } finally {
            if (request === requestRef.current) setLoading(false);
        }
    }, [api, registerMnemonic, typeFilter, verification, includeInactive, contextId, subjectId, timeline, page, search]);

    useEffect(() => { load(); }, [load, refreshKey]);

    // Typing searches after a pause, from the first page.
    useEffect(() => {
        if (searchInput === search) return;
        const timer = setTimeout(() => { setPage(1); setSearch(searchInput); }, SEARCH_DELAY_MS);
        return () => clearTimeout(timer);
    }, [searchInput, search]);

    const openActivity = useCallback(async (activityId: string) => {
        const here = rows.find((a) => a.activity_id === activityId);
        if (here) { setSelected(here); return; }
        try {
            const { data } = await api<Activity>("get_activity", { register_mnemonic: registerMnemonic, activity_id: activityId });
            setSelected(data);
        } catch (error) {
            toast.error(errorMessage(error));
        }
    }, [api, registerMnemonic, rows]);

    // An activity the page asks to open (e.g. the one a duplicate message names).
    useEffect(() => {
        if (!openActivityId) return;
        let cancelled = false;
        api<Activity>("get_activity", { register_mnemonic: registerMnemonic, activity_id: openActivityId })
            .then(({ data }) => { if (!cancelled) setSelected(data); })
            .catch((error) => { if (!cancelled) toast.error(errorMessage(error)); });
        return () => { cancelled = true; };
    }, [api, registerMnemonic, openActivityId]);

    const selectClass = "border border-secondary-second rounded-md px-2 py-1.5 bg-neutral-second text-sm";
    const filtered = !!(search || typeFilter || verification);

    return (
        <div className="flex flex-col gap-3">
            <div className="flex flex-wrap items-center gap-3">
                {!timeline && (
                    <>
                        <input
                            aria-label="Search activities"
                            placeholder={hints.search_placeholder ?? "Search…"}
                            className={`${selectClass} min-w-56`}
                            value={searchInput}
                            onChange={(e) => setSearchInput(e.target.value)}
                            onKeyDown={(e) => { if (e.key === "Enter") { setPage(1); setSearch(searchInput); } }}
                        />
                        <select aria-label="Activity type" className={selectClass} value={typeFilter} onChange={(e) => { setTypeFilter(e.target.value); setPage(1); }}>
                            <option value="">All activity types</option>
                            {types.map((t) => <option key={t.activity_type} value={t.activity_type}>{t.display_name}</option>)}
                        </select>
                        <select aria-label="Verification" className={selectClass} value={verification} onChange={(e) => { setVerification(e.target.value); setPage(1); }}>
                            <option value="">Any verification state</option>
                            <option value="SUBMITTED">Awaiting verification</option>
                            <option value="VERIFIED">Verified</option>
                            <option value="REJECTED">Rejected</option>
                        </select>
                    </>
                )}
                <label className="flex items-center gap-2 text-sm">
                    <input type="checkbox" checked={includeInactive} onChange={(e) => { setIncludeInactive(e.target.checked); setPage(1); }} />
                    Show superseded and voided
                </label>
            </div>

            <div className="overflow-x-auto rounded-[10px] bg-neutral-second">
                <table className="w-full text-sm">
                    <thead>
                        <tr className="text-left border-b border-secondary-second">
                            <th className="px-4 py-3 font-medium">Activity</th>
                            <th className="px-4 py-3 font-medium">Happened</th>
                            <th className="px-4 py-3 font-medium">Location</th>
                            <th className="px-4 py-3 font-medium">Details</th>
                            <th className="px-4 py-3 font-medium">Recorded</th>
                            <th className="px-4 py-3 font-medium">State</th>
                        </tr>
                    </thead>
                    <tbody>
                        {loading && (
                            <tr><td colSpan={6} className="px-4 py-6 opacity-70">Loading…</td></tr>
                        )}
                        {!loading && loadError && (
                            <tr><td colSpan={6} className="px-4 py-6 text-toast-failed">Could not load the activities: {loadError}</td></tr>
                        )}
                        {!loading && !loadError && rows.length === 0 && (
                            <tr><td colSpan={6} className="px-4 py-6 opacity-70">{filtered ? "No activities match." : "No activities recorded yet."}</td></tr>
                        )}
                        {!loading && rows.map((a) => {
                            const type = byType[a.activity_type];
                            return (
                                <tr
                                    key={a.activity_id}
                                    className={`border-b border-secondary-second cursor-pointer hover:bg-secondary-first ${isInactive(a) ? "opacity-60" : ""}`}
                                    onClick={() => setSelected(a)}
                                >
                                    <td className="px-4 py-3 font-medium">{type?.display_name ?? a.activity_type}</td>
                                    <td className="px-4 py-3 whitespace-nowrap">
                                        <div>{formatEc(a.occurred_at)}</div>
                                        <div className="text-xs opacity-60">{a.occurred_at.slice(0, 10)}</div>
                                    </td>
                                    <td className="px-4 py-3 whitespace-nowrap" title={locationTooltip(a.geo_dimensions)}>
                                        {lowestLocation(a.geo_dimensions, activityLocationFallback(type, a.payload, a.display))}
                                    </td>
                                    <td className="px-4 py-3">
                                        <div className="flex flex-wrap gap-x-3 gap-y-1">
                                            {summaryFields(a).filter((f) => a.payload?.[f] !== undefined).map((f) => (
                                                <span key={f} className="whitespace-nowrap">
                                                    <span className="opacity-60">{fieldLabel(type, f)}:</span> {displayValue(type, f, a.payload[f], a.display)}
                                                </span>
                                            ))}
                                        </div>
                                    </td>
                                    <td className="px-4 py-3 whitespace-nowrap">
                                        <div>{a.recorded_by}</div>
                                        <div className="text-xs opacity-60">{formatDateTime(a.recorded_at)} · {a.channel.replace("_", " ").toLowerCase()}</div>
                                    </td>
                                    <td className="px-4 py-3">
                                        <div className="flex flex-wrap gap-1">
                                            <StatusBadge status={a.status} />
                                            <VerificationBadge status={a.verification_status} current={a.status === "ACTIVE"} />
                                            <WarningCount warnings={a.rule_warnings} />
                                        </div>
                                    </td>
                                </tr>
                            );
                        })}
                    </tbody>
                </table>
            </div>

            {info && info.number_of_pages > 1 && (
                <div className="flex items-center justify-end gap-3 text-sm">
                    <span>{info.number_of_items} activities · page {page} of {info.number_of_pages}</span>
                    <button type="button" className="px-3 py-1 rounded-md border border-secondary-second disabled:opacity-40" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
                    <button type="button" className="px-3 py-1 rounded-md border border-secondary-second disabled:opacity-40" disabled={page >= info.number_of_pages} onClick={() => setPage(page + 1)}>Next</button>
                </div>
            )}

            {selected && (
                <ActivityDetail
                    // A new drawer per activity: its correction form starts from that activity's values.
                    key={selected.activity_id}
                    registerMnemonic={registerMnemonic}
                    activity={selected}
                    type={byType[selected.activity_type]}
                    types={types}
                    contextClosed={contextClosed}
                    onClose={() => setSelected(null)}
                    onChanged={() => { setSelected(null); load(); onChanged?.(); }}
                    onOpenActivity={(id) => { void openActivity(id); }}
                />
            )}
        </div>
    );
}
