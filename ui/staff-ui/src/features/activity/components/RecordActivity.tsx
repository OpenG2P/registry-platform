"use client";

import { useEffect, useState } from "react";
import { toast } from "react-toastify";
import { Link } from "@/i18n/navigation";
import type { Activity, ActivityInput, ActivityType, AppendResult, JsonValue } from "../types";
import { errorMessage, useActivityApi } from "../hooks/useActivityApi";
import { findRegister, useActivityRegisters } from "../hooks/useActivityRegisters";
import { useLatestActivity } from "../hooks/useLatestActivity";
import { formatEc } from "../utils/ethiopianCalendar";
import { clearDraft, readDraft, recordDraftKey, writeDraft } from "../utils/drafts";
import { locationField } from "../utils/geo";
import { newId } from "../utils/ids";
import { contextTitle, localToday } from "../utils/labels";
import { keepTypeFields, prefillPayload } from "../utils/prefill";
import { existingActivityId, missingRequiredFields, readableActivityError } from "../utils/requiredFields";
import { fieldErrorText, fieldErrors, trimPayload } from "../utils/validation";
import EthiopianDateInput from "./EthiopianDateInput";
import SchemaForm from "./SchemaForm";

/** The registry record an activity is about, when recording from its profile. */
export interface RecordSubject {
    internalRecordId: string;
    registerMnemonic?: string;
    label?: string;
}

/**
 * Whether a record whose profile the form was opened from is this type's subject: one of the
 * type's LOCAL_RECORD reference rules marks its register as the subject (an animal for animal
 * events). Otherwise the record is only referred to (a cluster or a veterinarian), and binding it
 * as the subject would file the activity under it instead of its real subject (G2P-6054).
 * A link that names no register is bound, as before.
 */
export function subjectApplies(type: ActivityType | undefined, subject: RecordSubject | undefined): boolean {
    if (!subject?.internalRecordId) return false;
    if (!subject.registerMnemonic) return true;
    return Object.values(type?.reference_rules ?? {}).some((rule) =>
        String(rule?.kind ?? "").toUpperCase() === "LOCAL_RECORD"
        && rule.register === subject.registerMnemonic
        && String(rule.subject) === "true");
}

interface Props {
    registerMnemonic: string;
    types: ActivityType[];
    /** Prefill (e.g. from a crop-season page); these fields are shown read-only. */
    fixed?: Record<string, JsonValue>;
    contextId?: string;
    subject?: RecordSubject;
    initialType?: string;
    /** Types that cannot be recorded here, with why (e.g. a once-only type already recorded for this context). */
    unavailable?: Record<string, string>;
    /** The context's location (e.g. the crop season's woreda), filled into the type's location field. */
    locationCode?: string;
    /** Everything was saved. */
    onRecorded?: (activity: Activity) => void;
    /** A batch saved only in part: the failed entries stay in the form. */
    onSomeRecorded?: () => void;
    /** Open an activity a message names (e.g. the one an entry would duplicate). */
    onOpenActivity?: (activityId: string) => void;
}

interface Draft {
    activityType: string;
    occurredOn?: string;
    rows: Record<string, JsonValue>[];
}

/** Nothing the user entered: only the context's fields and values filled in for them. */
const isEmptyRow = (row: Record<string, JsonValue>, fixed: Record<string, JsonValue>, filled: string[]) =>
    Object.keys(row).every((field) => field in fixed || filled.includes(field));

/** Whether a date's 00:00 UTC is still ahead: the server, which keeps dates in UTC, refuses it as in the future. */
const notStartedInUtc = (isoDate: string) => Date.parse(`${isoDate}T00:00:00Z`) > Date.now() + 5 * 60 * 1000;

/**
 * Record one activity, or several at once (batch): each batch row shares the
 * type and date and differs only in its own fields — e.g. the same sowing
 * survey across many plots. A single entry is pre-filled with the stable
 * fields (plot, season, crop, location) of the last activity of the same type
 * for the context or subject.
 */
export default function RecordActivity({
    registerMnemonic, types, fixed = {}, contextId, subject, initialType, unavailable = {}, locationCode,
    onRecorded, onSomeRecorded, onOpenActivity,
}: Props) {
    const api = useActivityApi();
    const { registers } = useActivityRegisters(!!registerMnemonic);
    const register = findRegister(registers, registerMnemonic);
    const hints = register?.ui_hints ?? {};
    const contextFields = register?.context_fields ?? [];
    const draftKey = recordDraftKey(registerMnemonic, contextId, subject?.internalRecordId);
    const [restored] = useState(() => (typeof window === "undefined" ? null : readDraft<Draft>(draftKey)));
    const firstAvailable = (initialType && !unavailable[initialType] ? initialType : undefined)
        ?? (types.find((t) => !unavailable[t.activity_type]) ?? types[0])?.activity_type ?? "";
    const [activityType, setActivityType] = useState(restored?.activityType ?? firstAvailable);
    const [occurredOn, setOccurredOn] = useState<string | undefined>(restored?.occurredOn ?? localToday());
    const [rows, setRows] = useState<Record<string, JsonValue>[]>(restored?.rows?.length ? restored.rows : [{ ...fixed }]);
    // One idempotency key per entry, kept until it is saved: a retry after a lost response is the same entry.
    const [rowKeys, setRowKeys] = useState<string[]>(() => rows.map(() => `ui:${newId()}`));
    // Per entry, the server's message from the last save (aligned with rows).
    const [rowErrors, setRowErrors] = useState<(string | null)[]>([]);
    const [showRestored, setShowRestored] = useState(!!restored);
    const [busy, setBusy] = useState(false);
    // Fields filled from the last activity and not edited since: a new type drops them.
    const [prefilled, setPrefilled] = useState<string[]>([]);
    const type = types.find((t) => t.activity_type === activityType);
    const boundSubject = subjectApplies(type, subject) ? subject : undefined;

    // The context's fields arrive after the form opened (the page was still loading): take them in.
    const fixedKey = JSON.stringify(fixed);
    const [appliedFixed, setAppliedFixed] = useState(fixedKey);
    if (fixedKey !== appliedFixed) {
        setAppliedFixed(fixedKey);
        setRows(rows.map((row) => ({ ...row, ...fixed })));
    }

    // The required fields still empty, and the values the server would refuse, per entry.
    const errorsByRow = rows.map((row) => fieldErrors(type, row));
    const missingText = rows
        .map((row, index) => {
            const fields = missingRequiredFields(type, row);
            return fields.length ? `${rows.length > 1 ? `Entry ${index + 1}: ` : ""}${fields.join(", ")}` : "";
        })
        .filter(Boolean)
        .join("; ");
    const invalidText = errorsByRow
        .map((errors, index) => {
            const text = fieldErrorText(type, errors);
            return text ? `${rows.length > 1 ? `Entry ${index + 1}: ` : ""}${text}` : "";
        })
        .filter(Boolean)
        .join("; ");
    const dateAhead = !!occurredOn && notStartedInUtc(occurredOn);

    // Keep unsaved entries in this tab, so a sign-in redirect does not lose them.
    const nothingEntered = rows.every((row) => isEmptyRow(row, fixed, prefilled));
    useEffect(() => {
        if (nothingEntered) clearDraft(draftKey);
        else writeDraft(draftKey, { activityType, occurredOn, rows } satisfies Draft);
    }, [draftKey, activityType, occurredOn, rows, nothingEntered]);

    // Stable fields from the last activity of this type (not observations, dates, photos or documents).
    const typedSubjectId = rows.length === 1 && typeof rows[0]?.subject_id === "string" ? rows[0].subject_id : undefined;
    const latest = useLatestActivity({
        registerMnemonic,
        activityType,
        contextId,
        subjectId: typedSubjectId,
        subjectInternalRecordId: boundSubject?.internalRecordId,
    });
    const [appliedId, setAppliedId] = useState<string | null>(null);
    const [filledFrom, setFilledFrom] = useState<Activity | null>(null);
    if (latest && type && rows.length === 1 && latest.activity_id !== appliedId) {
        setAppliedId(latest.activity_id);
        const stable = [...contextFields, ...(hints.batch_carry_fields ?? []), locationField(type)];
        const filled = prefillPayload(type, latest.payload, stable);
        const added = Object.keys(filled).filter((field) => !(field in rows[0]) && !(field in fixed));
        setRows([{ ...filled, ...rows[0], ...fixed }]);
        setPrefilled([...new Set([...prefilled, ...added])]);
        if (added.length) setFilledFrom(latest);
    }
    // The context's location goes into the type's location field when it is empty (once per type: it can be changed).
    const location = type ? locationField(type) : undefined;
    const [locationFor, setLocationFor] = useState<string | null>(null);
    if (locationCode && type && location && type.payload_schema?.properties?.[location] && locationFor !== activityType) {
        setLocationFor(activityType);
        if (rows.some((row) => row[location] === undefined)) {
            setRows(rows.map((row) => (row[location] === undefined ? { ...row, [location]: locationCode } : row)));
            setPrefilled([...new Set([...prefilled, location])]);
        }
    }

    const clearPrefill = () => {
        setRows(rows.map((row) => Object.fromEntries(Object.entries(row).filter(([field]) => !prefilled.includes(field) || field in fixed))));
        setPrefilled([]);
        setFilledFrom(null);
    };
    // A new type keeps only what the user entered that it has fields for; its own last activity fills the rest.
    const changeType = (next: string) => {
        const nextType = types.find((t) => t.activity_type === next);
        setRows(rows.map((row) => keepTypeFields(
            nextType,
            Object.fromEntries(Object.entries(row).filter(([field]) => !prefilled.includes(field) || field in fixed)),
            fixed,
        )));
        setPrefilled([]);
        setAppliedId(null);
        setFilledFrom(null);
        setRowErrors([]);
        setActivityType(next);
    };
    const editRow = (index: number, value: Record<string, JsonValue>) => {
        const before = rows[index] ?? {};
        const edited = Object.keys({ ...before, ...value }).filter((field) => before[field] !== value[field]);
        if (edited.length) setPrefilled(prefilled.filter((field) => !edited.includes(field)));
        setRows(rows.map((r, i) => (i === index ? value : r)));
    };
    const addRow = () => {
        const carried = Object.fromEntries(Object.entries(rows[rows.length - 1] ?? {}).filter(([k]) => (hints.batch_carry_fields ?? []).includes(k)));
        setRows([...rows, { ...fixed, ...carried }]);
        setRowKeys([...rowKeys, `ui:${newId()}`]);
        setRowErrors([...rowErrors, null]);
    };
    const removeRow = (index: number) => {
        setRows(rows.filter((_, i) => i !== index));
        setRowKeys(rowKeys.filter((_, i) => i !== index));
        setRowErrors(rowErrors.filter((_, i) => i !== index));
    };
    const reset = () => {
        clearDraft(draftKey);
        setRows([{ ...fixed }]);
        setRowKeys([`ui:${newId()}`]);
        setRowErrors([]);
        setPrefilled([]);
        setFilledFrom(null);
        setShowRestored(false);
    };
    const filledFromName = types.find((t) => t.activity_type === filledFrom?.activity_type)?.display_name ?? filledFrom?.activity_type;

    // On the Record tab, whether the entry adds to an existing context (e.g. crop season) or starts a new one.
    const contextNoun = (register?.register_subject ?? "").trim().replace(/s$/i, "").toLowerCase() || "entry";
    const match = useContextMatch(
        api, registerMnemonic, !contextId && rows.length === 1 && !!register?.has_projection ? contextFields : [], rows[0] ?? {},
    );

    const showError = (message: string) => {
        const id = existingActivityId(message);
        const text = readableActivityError(message, type, types);
        toast.error(id && onOpenActivity ? (
            <span>
                {text}{" "}
                <button type="button" className="underline font-medium" onClick={() => onOpenActivity(id)}>Open the existing activity</button>
            </span>
        ) : text);
    };

    const submit = async () => {
        if (!occurredOn || missingText || invalidText || dateAhead) return;
        setBusy(true);
        setRowErrors([]);
        try {
            const activities: ActivityInput[] = rows.map((payload, index) => ({
                register_mnemonic: registerMnemonic,
                activity_type: activityType,
                occurred_at: `${occurredOn}T00:00:00Z`,
                context_id: contextId,
                subject_internal_record_id: boundSubject?.internalRecordId,
                subject_register_mnemonic: boundSubject?.internalRecordId ? boundSubject.registerMnemonic : undefined,
                payload: trimPayload(payload),
                idempotency_key: rowKeys[index] ?? `ui:${newId()}`,
            }));
            if (activities.length === 1) {
                const { data } = await api<{ outcome: string; activity: Activity }>("append_activity", { ...activities[0] });
                const warnings = data.activity.rule_warnings ?? [];
                if (warnings.length) {
                    toast.warning(
                        <span>Recorded, with warnings:<ul className="list-disc pl-5">{warnings.map((w) => <li key={w}>{w}</li>)}</ul></span>,
                    );
                } else {
                    toast.success("Recorded");
                }
                reset();
                onRecorded?.(data.activity);
            } else {
                const submissionId = newId();
                const { data } = await api<AppendResult[]>("append_activities", {
                    activities: activities.map((a) => ({ ...a, submission_id: submissionId })),
                    atomic: false,
                    submission_id: submissionId,
                });
                const failed = data.filter((r) => r.outcome === "FAILED");
                const warned = data.filter((r) => r.activity?.rule_warnings?.length).length;
                if (!failed.length) {
                    toast.success(`${data.length} activities recorded${warned ? `, ${warned} with warnings` : ""}`);
                    reset();
                    const first = data.find((r) => r.activity)?.activity;
                    if (first) onRecorded?.(first);
                    return;
                }
                // Keep each failed entry, with its own message (results are by the entry's position in the batch).
                const kept = failed.map((r) => r.index).filter((i) => rows[i] !== undefined);
                toast.warning(`${data.length - failed.length} recorded, ${failed.length} failed: the failed entries are still below`);
                setRows(kept.map((i) => rows[i]));
                setRowKeys(kept.map((i) => rowKeys[i] ?? `ui:${newId()}`));
                setRowErrors(kept.map((i) => readableActivityError(failed.find((r) => r.index === i)?.error_message ?? "", type, types)));
                if (failed.length < data.length) onSomeRecorded?.();
            }
        } catch (error) {
            showError(errorMessage(error));
        } finally {
            setBusy(false);
        }
    };

    const blockedText = missingText ? `Fill in: ${missingText}` : invalidText ? `Check: ${invalidText}` : undefined;

    return (
        <div className="flex flex-col gap-5">
            {showRestored && (
                <p className="flex flex-wrap items-center gap-2 text-sm rounded-md bg-toast-warning/15 px-3 py-2">
                    Restored the entry you had not saved yet.
                    <button type="button" className="underline" onClick={reset}>Discard it</button>
                </p>
            )}
            {boundSubject ? (
                <p className="rounded-md bg-primary-first/20 px-3 py-2 text-sm">
                    Recording for <span className="font-medium">{boundSubject.label || boundSubject.internalRecordId}</span>
                    {boundSubject.registerMnemonic ? <span className="opacity-70"> ({boundSubject.registerMnemonic})</span> : null}
                </p>
            ) : subject?.internalRecordId ? (
                <p className="rounded-md bg-neutral-second px-3 py-2 text-sm opacity-80">
                    Opened from <span className="font-medium">{subject.label || subject.internalRecordId}</span>
                    {subject.registerMnemonic ? ` (${subject.registerMnemonic})` : ""}. This activity is not about
                    that record, so it is recorded without linking it.
                </p>
            ) : null}
            <div className="flex flex-wrap items-end gap-6">
                <label className="flex flex-col gap-1 text-sm font-medium">
                    Activity
                    <select className="border border-secondary-second rounded-md px-3 py-2 bg-neutral-second text-sm min-w-60"
                        value={activityType} onChange={(e) => changeType(e.target.value)}>
                        {types.map((t) => (
                            <option key={t.activity_type} value={t.activity_type} disabled={!!unavailable[t.activity_type]}>
                                {t.display_name}{unavailable[t.activity_type] ? ` (${unavailable[t.activity_type]})` : ""}
                            </option>
                        ))}
                    </select>
                </label>
                <div className="flex flex-col gap-1 text-sm font-medium">
                    When it happened
                    <EthiopianDateInput id="occurred-on" value={occurredOn} onChange={setOccurredOn} />
                </div>
            </div>
            {dateAhead && (
                <p className="text-xs text-toast-failed">
                    Dates are kept in UTC, where {occurredOn} has not started yet: pick the day before, or save it later today.
                </p>
            )}
            {unavailable[activityType] && (
                <p className="text-sm rounded-md bg-toast-warning/15 px-3 py-2">{type?.display_name ?? activityType} cannot be recorded here: {unavailable[activityType]}.</p>
            )}
            {type?.description && <p className="text-sm opacity-80">{type.description}</p>}
            {type?.requires_prior_types?.length ? (
                <p className="text-xs opacity-70">
                    Expected after: {type.requires_prior_types.map((t) => types.find((x) => x.activity_type === t)?.display_name ?? t).join(", ")}
                    {type.requires_verified_prior ? ", verified" : ""}
                    {type.sequence_enforcement === "BLOCK" ? " (required)" : " (a warning otherwise)"}
                    {type.requires_verification ? " · A supervisor verifies it" : ""}
                </p>
            ) : null}

            {filledFrom && rows.length === 1 && (
                <p className="flex flex-wrap items-center gap-2 text-xs rounded-md bg-secondary-first px-3 py-2">
                    Plot, season and similar fields filled from the last {filledFromName} on {formatEc(filledFrom.occurred_at) || filledFrom.occurred_on_ec}
                    <span className="opacity-60">({filledFrom.occurred_at.slice(0, 10)})</span>
                    <button type="button" className="underline" onClick={clearPrefill}>Clear</button>
                </p>
            )}

            {type && rows.map((row, index) => (
                <div key={rowKeys[index] ?? index} className="rounded-[10px] bg-neutral-second p-4 flex flex-col gap-3">
                    {rows.length > 1 && (
                        <div className="flex justify-between text-sm">
                            <span className="font-medium">Entry {index + 1}</span>
                            <button type="button" className="text-toast-failed" onClick={() => removeRow(index)}>Remove</button>
                        </div>
                    )}
                    <SchemaForm
                        type={type}
                        value={row}
                        lockedFields={Object.keys(fixed)}
                        errors={errorsByRow[index]}
                        onChange={(value) => editRow(index, value)}
                    />
                    {rowErrors[index] && <p className="text-sm text-toast-failed">{rowErrors[index]}</p>}
                </div>
            ))}

            {match && (
                <p className="text-sm rounded-md bg-secondary-first px-3 py-2">
                    {match.kind === "existing" ? (
                        <>
                            Adds to the existing {contextNoun}{" "}
                            {match.contextId ? (
                                <Link className="font-medium underline" href={`/activity/${registerMnemonic.toLowerCase()}/context/${match.contextId}`}>
                                    {contextTitle(contextFields.map((f) => rows[0]?.[f] ?? null), types)}
                                </Link>
                            ) : (
                                <span className="font-medium">{contextTitle(contextFields.map((f) => rows[0]?.[f] ?? null), types)}</span>
                            )}.
                        </>
                    ) : (
                        <>No {contextNoun} with these values yet: saving starts a new one.</>
                    )}
                </p>
            )}

            <div className="flex flex-wrap gap-3">
                <button type="button" disabled={busy || !type || !!unavailable[activityType] || !occurredOn || !!blockedText || dateAhead} onClick={submit}
                    title={blockedText}
                    className="px-5 py-2 rounded-md bg-primary-first text-neutral-second text-sm disabled:opacity-50">
                    {busy ? "Saving…" : rows.length > 1 ? `Save ${rows.length} activities` : "Save"}
                </button>
                {!contextId && (
                    <button type="button" className="px-4 py-2 rounded-md border border-secondary-second text-sm" onClick={addRow}>
                        + Add another entry
                    </button>
                )}
                {occurredOn && <span className="self-center text-xs opacity-70">{formatEc(occurredOn)}</span>}
            </div>
            {type && missingText && (
                <p className="text-xs opacity-80">
                    Fill in the required fields (<span className="text-toast-failed">*</span>) to save: {missingText}
                </p>
            )}
        </div>
    );
}

type Api = ReturnType<typeof useActivityApi>;

/**
 * Whether a context with these context-field values exists (null until every field is filled, or when it
 * cannot be told, e.g. a field that is not a projection column).
 */
function useContextMatch(api: Api, registerMnemonic: string, fields: string[], row: Record<string, JsonValue>) {
    const values = fields.map((f) => row[f]);
    const complete = fields.length > 0 && values.every((v) => v !== undefined && v !== null && v !== "");
    const key = complete ? JSON.stringify(values) : "";
    const [found, setFound] = useState<{ key: string; kind: "existing" | "new"; contextId?: string } | null>(null);

    useEffect(() => {
        if (!key) return;
        let cancelled = false;
        const timer = setTimeout(() => {
            const filters = Object.fromEntries(fields.map((f) => [f, typeof row[f] === "string" ? String(row[f]).trim() : row[f]]));
            api<Record<string, JsonValue>[]>("search_projections", { register_mnemonic: registerMnemonic, filters }, { current_page: 1, page_size: 1 })
                .then(({ data }) => {
                    if (cancelled) return;
                    const contextId = data?.[0]?.context_id;
                    setFound({ key, kind: data?.length ? "existing" : "new", contextId: typeof contextId === "string" ? contextId : undefined });
                })
                .catch(() => { if (!cancelled) setFound(null); });
        }, 400);
        return () => { cancelled = true; clearTimeout(timer); };
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [api, registerMnemonic, key]);

    return key && found?.key === key ? found : null;
}
