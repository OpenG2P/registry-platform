"use client";

import { useEffect, useState } from "react";
import { toast } from "react-toastify";
import Can from "@/components/shared/Can";
import { ACTIVITY_ACTIONS } from "@/features/shared/permissions";
import { errorMessage, useActivityApi } from "../hooks/useActivityApi";
import { useRegisterHints } from "../hooks/useActivityRegisters";
import type { Activity, ActivityContext, ActivityType, JsonValue } from "../types";
import { displayValue, fieldLabel, formatDateTime, humanize } from "../utils/labels";
import { formatEc } from "../utils/ethiopianCalendar";
import { clearDraft, correctionDraftKey, readDraft, writeDraft } from "../utils/drafts";
import { newId } from "../utils/ids";
import { fieldErrorText, fieldErrors, samePayload, trimPayload } from "../utils/validation";
import EthiopianDateInput from "./EthiopianDateInput";
import { activityLocationFallback, formatLocation, locationTooltip } from "../utils/geo";
import ReasonDialog from "./ReasonDialog";
import SchemaForm from "./SchemaForm";
import { existingActivityId, missingRequiredFields, readableActivityError } from "../utils/requiredFields";
import { StatusBadge, VerificationBadge } from "./StatusBadges";

interface Props {
    registerMnemonic: string;
    activity: Activity;
    type?: ActivityType;
    /** All the register's types, to word messages that name another type. */
    types?: ActivityType[];
    /** Whether the activity's context is closed; looked up when not given. */
    contextClosed?: boolean;
    onChanged: (activity: Activity) => void;
    onClose: () => void;
    /** Open another activity (the one this corrects, or the one that corrected it). */
    onOpenActivity?: (activityId: string) => void;
}

interface CorrectionDraft {
    payload: Record<string, JsonValue>;
    occurredOn?: string;
    reason: string;
}

type Pending = "void" | "reject" | "verify" | null;

/** One activity: what was recorded, how it was checked, and the actions allowed on it. */
export default function ActivityDetail({ registerMnemonic, activity, type, types = [], contextClosed, onChanged, onClose, onOpenActivity }: Props) {
    const api = useActivityApi();
    const originalDate = activity.occurred_at.slice(0, 10);
    const draftKey = correctionDraftKey(activity.activity_id);
    // A correction left unsaved by a sign-in redirect comes back with the drawer.
    const [draft] = useState(() => (typeof window === "undefined" ? null : readDraft<CorrectionDraft>(draftKey)));
    const [pending, setPending] = useState<Pending>(null);
    const [correcting, setCorrecting] = useState(!!draft);
    const [correction, setCorrection] = useState<Record<string, JsonValue>>(draft?.payload ?? activity.payload);
    const [correctedOn, setCorrectedOn] = useState<string | undefined>(draft?.occurredOn ?? originalDate);
    const [correctionReason, setCorrectionReason] = useState(draft?.reason ?? "");
    // One idempotency key per correction form: a retry after a lost response is the same correction.
    const [correctionKey] = useState(() => `ui:${newId()}`);
    const [busy, setBusy] = useState(false);
    // The register's context fields (e.g. a crop season's plot, year, season and crop):
    // a correction stays in its context, so they are read-only in the correction form.
    const { contextFields, loading: hintsLoading } = useRegisterHints(registerMnemonic);
    const [lookedUpClosed, setLookedUpClosed] = useState<boolean | null>(null);
    const closed = contextClosed ?? lookedUpClosed ?? false;

    useEffect(() => {
        if (contextClosed !== undefined || !activity.context_id) return;
        let cancelled = false;
        api<ActivityContext[]>("search_contexts", { register_mnemonic: registerMnemonic, context_id: activity.context_id })
            .then(({ data }) => { if (!cancelled) setLookedUpClosed(data?.[0]?.status === "CLOSED"); })
            .catch(() => { if (!cancelled) setLookedUpClosed(null); });
        return () => { cancelled = true; };
    }, [api, registerMnemonic, activity.context_id, contextClosed]);

    // Esc closes the drawer (a dialog on top handles its own Esc first).
    useEffect(() => {
        const onKey = (event: KeyboardEvent) => { if (event.key === "Escape" && !pending) onClose(); };
        window.addEventListener("keydown", onKey);
        return () => window.removeEventListener("keydown", onKey);
    }, [onClose, pending]);

    const changed = correctedOn !== originalDate || !samePayload(correction, activity.payload);
    useEffect(() => {
        if (correcting && (changed || correctionReason.trim())) {
            writeDraft(draftKey, { payload: correction, occurredOn: correctedOn, reason: correctionReason } satisfies CorrectionDraft);
        } else {
            clearDraft(draftKey);
        }
    }, [draftKey, correcting, changed, correction, correctedOn, correctionReason]);

    const showError = (message: string) => {
        const id = existingActivityId(message);
        const text = readableActivityError(message, type, types);
        toast.error(id && onOpenActivity && id !== activity.activity_id ? (
            <span>
                {text}{" "}
                <button type="button" className="underline font-medium" onClick={() => onOpenActivity(id)}>Open the existing activity</button>
            </span>
        ) : text);
    };

    // A failed action keeps its dialog open with the reason as typed.
    const run = async (action: string, payload: Record<string, unknown>, done: string): Promise<boolean> => {
        try {
            const { data } = await api<Activity>(action, { register_mnemonic: registerMnemonic, ...payload });
            toast.success(done);
            setPending(null);
            onChanged(data);
            return true;
        } catch (error) {
            showError(errorMessage(error));
            return false;
        }
    };

    const submitCorrection = async () => {
        setBusy(true);
        try {
            const { data } = await api<Activity>("supersede_activity", {
                register_mnemonic: registerMnemonic,
                activity_id: activity.activity_id,
                reason: correctionReason.trim(),
                payload: trimPayload(correction),
                // Only a changed date is sent: the server keeps the original otherwise.
                occurred_at: correctedOn && correctedOn !== originalDate ? `${correctedOn}T00:00:00Z` : undefined,
                idempotency_key: correctionKey,
            });
            toast.success("Correction recorded; the original is kept as superseded");
            clearDraft(draftKey);
            setCorrecting(false);
            onChanged(data);
        } catch (error) {
            showError(errorMessage(error));
        } finally {
            setBusy(false);
        }
    };

    const cancelCorrection = () => {
        clearDraft(draftKey);
        setCorrection(activity.payload);
        setCorrectedOn(originalDate);
        setCorrectionReason("");
        setCorrecting(false);
    };

    const isActive = activity.status === "ACTIVE";
    const missingInCorrection = missingRequiredFields(type, correction).join(", ");
    const correctionErrors = fieldErrors(type, correction);
    const invalidInCorrection = fieldErrorText(type, correctionErrors);
    const correctionBlocked = !changed ? "Change something to save a correction"
        : missingInCorrection ? `Fill in: ${missingInCorrection}`
        : invalidInCorrection ? `Check: ${invalidInCorrection}`
        : !correctionReason.trim() ? "Give the reason for the correction"
        : undefined;
    // In the form's order, then anything else the payload holds.
    const schemaOrder = Object.keys(type?.payload_schema?.properties ?? {});
    const payloadFields = [
        ...schemaOrder.filter((field) => field in (activity.payload ?? {})),
        ...Object.keys(activity.payload ?? {}).filter((field) => !schemaOrder.includes(field)),
    ];
    const rejected = activity.verification_status === "REJECTED";
    // Made current again because its correction was rejected (the server's reason says so).
    const restored = isActive && /^Restored/.test(activity.status_reason ?? "");
    const restoredFrom = restored ? activity.status_reason?.match(/[0-9a-f]{8}-[0-9a-f-]{27}/i)?.[0] : undefined;
    const location = formatLocation(activity.geo_dimensions, activityLocationFallback(type, activity.payload, activity.display));

    return (
        <>
        {/* Blocks the list behind while the drawer is open; a click outside closes it. */}
        <div className="fixed inset-0 z-[89] bg-neutral-first/20" aria-hidden onClick={onClose} />
        <aside className="fixed inset-y-0 right-0 w-full max-w-2xl bg-neutral-second shadow-2xl z-[90] flex flex-col" aria-label="Activity details">
            <header className="flex items-start justify-between gap-4 px-6 py-4 border-b border-secondary-second">
                <div className="flex flex-col gap-1">
                    <h2 className="text-lg font-semibold">{type?.display_name ?? activity.activity_type}</h2>
                    <p className="text-sm opacity-80">
                        {formatEc(activity.occurred_at)} · {activity.occurred_at.slice(0, 10)}
                    </p>
                    <p className="text-sm" title={locationTooltip(activity.geo_dimensions)}>
                        <span className="opacity-70">Location:</span> {location}
                    </p>
                    <div className="flex gap-2">
                        <StatusBadge status={activity.status} />
                        <VerificationBadge status={activity.verification_status} current={isActive} />
                    </div>
                </div>
                <button type="button" onClick={onClose} className="text-sm underline">Close</button>
            </header>

            <div className="flex-1 overflow-y-auto px-6 py-4 flex flex-col gap-6">
                {!!activity.rule_warnings?.length && (
                    <section className="rounded-md bg-toast-warning/15 p-3 text-sm">
                        <h3 className="font-medium mb-1">
                            {isActive && !rejected ? "Accepted with warnings" : "Warnings when it was recorded"}
                        </h3>
                        <ul className="list-disc pl-5">
                            {activity.rule_warnings.map((w) => <li key={w}>{w}</li>)}
                        </ul>
                    </section>
                )}

                {correcting ? (
                    <section className="flex flex-col gap-4">
                        <h3 className="font-medium">Correct this activity</h3>
                        <p className="text-sm opacity-80">
                            Saving records a new activity that supersedes this one. The original stays in the history.
                            {activity.status === "ACTIVE" && activity.verification_status !== "NOT_REQUIRED"
                                ? " If a supervisor rejects the correction, this one becomes current again."
                                : ""}
                        </p>
                        <div className="flex flex-col gap-1 text-sm font-medium">
                            When it happened
                            <EthiopianDateInput id="corrected-on" value={correctedOn} onChange={setCorrectedOn} />
                        </div>
                        {type && !hintsLoading && (
                            <SchemaForm
                                type={type}
                                value={correction}
                                onChange={setCorrection}
                                lockedFields={contextFields}
                                errors={correctionErrors}
                            />
                        )}
                        <label htmlFor="correction-reason" className="text-sm font-medium">Reason for the correction *</label>
                        <textarea
                            id="correction-reason"
                            rows={2}
                            className="border border-secondary-second rounded-md px-3 py-2 bg-neutral-second text-sm"
                            value={correctionReason}
                            onChange={(e) => setCorrectionReason(e.target.value)}
                        />
                        <div className="flex gap-3">
                            <button
                                type="button"
                                disabled={busy || !!correctionBlocked || !correctedOn}
                                title={correctionBlocked}
                                onClick={submitCorrection}
                                className="px-4 py-2 rounded-md bg-primary-first text-neutral-second text-sm disabled:opacity-50"
                            >
                                {busy ? "Saving…" : "Save correction"}
                            </button>
                            <button type="button" onClick={cancelCorrection} className="px-4 py-2 rounded-md border border-secondary-second text-sm">
                                Cancel
                            </button>
                        </div>
                        {correctionBlocked && <p className="text-xs opacity-80">{correctionBlocked}.</p>}
                    </section>
                ) : (
                    <section>
                        <h3 className="font-medium mb-2">Recorded</h3>
                        <dl className="grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)] gap-x-4 gap-y-2 text-sm">
                            {payloadFields.map((field) => (
                                <div key={field} className="contents">
                                    <dt className="opacity-70">{fieldLabel(type, field)}</dt>
                                    <dd>{displayValue(type, field, activity.payload[field], activity.display)}</dd>
                                </div>
                            ))}
                        </dl>
                    </section>
                )}

                {activity.enrichment && Object.keys(activity.enrichment).length > 0 && (
                    <section>
                        <h3 className="font-medium mb-1">Enrichment</h3>
                        <p className="text-xs opacity-70 mb-2">Derived or external data added after the activity was recorded.</p>
                        <dl className="grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)] gap-x-4 gap-y-2 text-sm">
                            {Object.entries(activity.enrichment).map(([key, value]) => (
                                <div key={key} className="contents">
                                    <dt className="opacity-70">{humanize(key)}</dt>
                                    <dd className="break-words">{displayValue(undefined, key, value)}</dd>
                                </div>
                            ))}
                        </dl>
                    </section>
                )}

                {!!activity.participants?.length && (
                    <section>
                        <h3 className="font-medium mb-2">Participants</h3>
                        <dl className="grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)] gap-x-4 gap-y-2 text-sm">
                            {activity.participants.map((p) => (
                                <div key={`${p.role}:${p.ref_id}`} className="contents">
                                    <dt className="opacity-70">{humanize(p.role)}{p.is_primary ? " (primary)" : ""}</dt>
                                    <dd>
                                        {p.ref_id}{" "}
                                        <span className="opacity-70">
                                            · {p.ref_kind === "LOCAL" ? `${p.ref_register ?? "this registry"} record` : p.ref_system ?? "external"}
                                        </span>
                                    </dd>
                                </div>
                            ))}
                        </dl>
                    </section>
                )}

                <section>
                    <h3 className="font-medium mb-2">Checks</h3>
                    <ul className="text-sm flex flex-col gap-1">
                        {Object.entries(activity.reference_checks ?? {}).map(([field, check]) => (
                            <li key={field}>
                                <span className="opacity-70">{fieldLabel(type, field.split(".")[0])}:</span>{" "}
                                {check.status.toLowerCase().replace("_", " ")}
                                {check.message ? ` — ${check.message}` : ""}
                            </li>
                        ))}
                        {!Object.keys(activity.reference_checks ?? {}).length && <li className="opacity-70">No reference checks for this type.</li>}
                    </ul>
                </section>

                <section>
                    <h3 className="font-medium mb-2">History</h3>
                    <dl className="grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)] gap-x-4 gap-y-2 text-sm">
                        <dt className="opacity-70">Recorded</dt>
                        <dd>{formatDateTime(activity.recorded_at)} by {activity.recorded_by} ({activity.channel.replace("_", " ").toLowerCase()})</dd>
                        {activity.schema_version != null && (<><dt className="opacity-70">Form</dt><dd>Form version {activity.schema_version}</dd></>)}
                        {activity.submission_id && (<><dt className="opacity-70">Submission</dt><dd className="break-all">{activity.submission_id}</dd></>)}
                        {activity.source_record_id && (<><dt className="opacity-70">Source record</dt><dd className="break-all">{activity.source_record_id}</dd></>)}
                        {activity.supersedes_activity_id && (
                            <>
                                <dt className="opacity-70">Corrects</dt>
                                <dd>{onOpenActivity
                                    ? <button type="button" className="underline" onClick={() => onOpenActivity(activity.supersedes_activity_id!)}>the earlier activity</button>
                                    : <span className="break-all">{activity.supersedes_activity_id}</span>}</dd>
                            </>
                        )}
                        {activity.status !== "ACTIVE" && (
                            <>
                                <dt className="opacity-70">{activity.status === "VOIDED" ? "Voided" : "Superseded"}</dt>
                                <dd>{formatDateTime(activity.status_changed_at)} by {activity.status_changed_by}: {activity.status_reason}</dd>
                            </>
                        )}
                        {activity.superseded_by_activity_id && (
                            <>
                                <dt className="opacity-70">Corrected by</dt>
                                <dd>{onOpenActivity
                                    ? <button type="button" className="underline" onClick={() => onOpenActivity(activity.superseded_by_activity_id!)}>the correction</button>
                                    : <span className="break-all">{activity.superseded_by_activity_id}</span>}</dd>
                            </>
                        )}
                        {isActive && !restored && activity.supersedes_activity_id && activity.status_reason && (
                            <>
                                <dt className="opacity-70">Reason for the correction</dt>
                                <dd>{activity.status_reason}</dd>
                            </>
                        )}
                        {restored && (
                            <>
                                <dt className="opacity-70">Restored</dt>
                                <dd>
                                    {formatDateTime(activity.status_changed_at)} by {activity.status_changed_by}: its{" "}
                                    {onOpenActivity && restoredFrom
                                        ? <button type="button" className="underline" onClick={() => onOpenActivity(restoredFrom)}>correction</button>
                                        : "correction"} was rejected
                                </dd>
                            </>
                        )}
                        {activity.verified_at && (
                            <>
                                <dt className="opacity-70">{activity.verification_status === "REJECTED" ? "Rejected" : "Verified"}</dt>
                                <dd>{formatDateTime(activity.verified_at)} by {activity.verified_by}{activity.verification_remarks ? `: ${activity.verification_remarks}` : ""}</dd>
                            </>
                        )}
                    </dl>
                </section>
            </div>

            {isActive && !correcting && (
                <footer className="flex flex-wrap items-center gap-3 px-6 py-4 border-t border-secondary-second">
                    {activity.verification_status === "SUBMITTED" && (
                        <Can action={ACTIVITY_ACTIONS.verify}>
                            <button type="button" className="px-4 py-2 rounded-md bg-primary-first text-neutral-second text-sm" onClick={() => setPending("verify")}>
                                Verify
                            </button>
                            <button type="button" className="px-4 py-2 rounded-md border border-toast-failed text-toast-failed text-sm" onClick={() => setPending("reject")}>
                                Reject
                            </button>
                        </Can>
                    )}
                    <Can action={ACTIVITY_ACTIONS.correct}>
                        {closed ? (
                            <span className="text-sm opacity-70">Closed context: reopen it to correct this activity.</span>
                        ) : (
                            <button type="button" className="px-4 py-2 rounded-md border border-secondary-second text-sm" onClick={() => setCorrecting(true)}>
                                Correct
                            </button>
                        )}
                        <button type="button" className="px-4 py-2 rounded-md border border-toast-failed text-toast-failed text-sm" onClick={() => setPending("void")}>
                            Void
                        </button>
                    </Can>
                </footer>
            )}

            <ReasonDialog
                open={pending === "void"}
                title="Void this activity?"
                description="A voided activity stays in the history but no longer counts. Use this for entries made by mistake."
                confirmText="Void activity"
                danger
                onCancel={() => setPending(null)}
                onConfirm={(reason) => run("void_activity", { activity_id: activity.activity_id, reason }, "Activity voided")}
            />
            <ReasonDialog
                open={pending === "reject"}
                title="Reject this activity?"
                description="A rejected activity no longer counts. A user who can correct activities (e.g. a supervisor) must then correct it, or void it if it was recorded by mistake."
                confirmText="Reject"
                danger
                onCancel={() => setPending(null)}
                onConfirm={(reason) => run("reject_activity", { activity_id: activity.activity_id, reason }, "Activity rejected")}
            />
            <ReasonDialog
                open={pending === "verify"}
                title="Verify this activity?"
                confirmText="Verify"
                required={false}
                onCancel={() => setPending(null)}
                onConfirm={(reason) => run("verify_activity", { activity_id: activity.activity_id, reason: reason || undefined }, "Activity verified")}
            />
        </aside>
        </>
    );
}
