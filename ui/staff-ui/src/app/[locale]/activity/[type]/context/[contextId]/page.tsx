'use client';

import { useEffect, useState } from 'react';
import { useParams, useSearchParams } from 'next/navigation';
import { toast } from 'react-toastify';
import { BreadcrumbBar } from '@/components/shared';
import { Link } from '@/i18n/navigation';
import Can from '@/components/shared/Can';
import { ACTIVITY_ACTIONS } from '@/features/shared/permissions';
import { errorMessage, useActivityApi } from '@/features/activity/hooks/useActivityApi';
import { useActivityRegisters, findRegister } from '@/features/activity/hooks/useActivityRegisters';
import { useActivityTypes } from '@/features/activity/hooks/useActivityTypes';
import ActivityList from '@/features/activity/components/ActivityList';
import RecordActivity from '@/features/activity/components/RecordActivity';
import ReasonDialog from '@/features/activity/components/ReasonDialog';
import type { Activity, ActivityContext, ContextStatusChange, JsonValue } from '@/features/activity/types';
import {
    codeLabelFrom, contextTitle, formatDate, formatDateTime, humanize, readableValue, registerLabel, sharedFieldTitle,
} from '@/features/activity/utils/labels';
import { asGeoDimensions, formatLocation, locationTooltip } from '@/features/activity/utils/geo';
import { clearDraft, readDraft, recordDraftKey } from '@/features/activity/utils/drafts';

const HIDDEN = new Set([
    'context_id', 'context_key', 'subject_type', 'projected_at', 'geo_code_hierarchy_json', 'last_activity_id',
    'geo_dimensions', 'geo_lowest_level_value_id', 'replaces_context_id', 'replaced_by_context_id',
]);

/** One context (e.g. a crop season): current state, full timeline, and recording the next activity. */
export default function ActivityContextPage() {
    const { type, contextId } = useParams<{ type: string; contextId: string }>();
    const searchParams = useSearchParams();
    // A due item opens the form for its type (?record=<type>).
    const recordType = searchParams.get('record') ?? undefined;
    const api = useActivityApi();
    const { registers, loading: registersLoading, error: registersError } = useActivityRegisters();
    const register = findRegister(registers, type);
    const mnemonic = register?.register_mnemonic ?? '';
    const { types, byType } = useActivityTypes(mnemonic);
    const [context, setContext] = useState<ActivityContext | null>(null);
    // loading, loaded, or why it could not be loaded
    const [contextState, setContextState] = useState<'loading' | 'loaded' | 'missing' | string>('loading');
    const [projection, setProjection] = useState<Record<string, JsonValue> | null>(null);
    const [refreshKey, setRefreshKey] = useState(0);
    // Opens by itself for ?record=<type>, or when an unsaved entry for this context is kept (e.g. across a sign-in).
    const [recording, setRecording] = useState<boolean | null>(null);
    const [statusDialog, setStatusDialog] = useState<'close' | 'reopen' | null>(null);
    const [statusHistory, setStatusHistory] = useState<ContextStatusChange[]>([]);
    const [current, setCurrent] = useState<Activity[]>([]);
    const [openActivityId, setOpenActivityId] = useState<string | undefined>(undefined);

    if (recording === null && mnemonic) {
        setRecording(!!recordType || !!readDraft(recordDraftKey(mnemonic, contextId)));
    }

    const hasProjection = register?.has_projection ?? false;

    useEffect(() => {
        if (!mnemonic) return;
        let cancelled = false;
        api<ActivityContext[]>('search_contexts', { register_mnemonic: mnemonic, context_id: contextId })
            .then(({ data }) => {
                if (cancelled) return;
                setContext(data?.[0] ?? null);
                setContextState(data?.[0] ? 'loaded' : 'missing');
            })
            .catch((error) => { if (!cancelled) setContextState(errorMessage(error)); });
        if (hasProjection) {
            api<Record<string, JsonValue>>('get_projection', { register_mnemonic: mnemonic, context_id: contextId })
                .then(({ data }) => { if (!cancelled) setProjection(data); })
                .catch(() => { if (!cancelled) setProjection(null); });
        }
        api<ContextStatusChange[]>('get_context_status_history', { register_mnemonic: mnemonic, context_id: contextId })
            .then(({ data }) => { if (!cancelled) setStatusHistory(data ?? []); })
            .catch(() => { if (!cancelled) setStatusHistory([]); });
        // The context's active activities: a once-only type already here cannot be recorded again.
        api<Activity[]>('search_activities', { register_mnemonic: mnemonic, context_id: contextId }, { current_page: 1, page_size: 200 })
            .then(({ data }) => { if (!cancelled) setCurrent(data ?? []); })
            .catch(() => { if (!cancelled) setCurrent([]); });
        return () => { cancelled = true; };
    }, [api, mnemonic, hasProjection, contextId, refreshKey]);

    const geo = asGeoDimensions(projection?.geo_dimensions);
    const locationCode = projection?.geo_lowest_level_value_id;
    const location = geo || locationCode ? formatLocation(geo, locationCode ? String(locationCode) : undefined) : null;

    // What the server would refuse here, said before the form is filled: a once-only type already recorded
    // (correct that activity instead) or rejected (correct or void it first), and a type whose required earlier
    // activity is missing or, when it must be verified, not verified yet.
    const counted = current.filter((a) => a.verification_status !== 'REJECTED');
    const typeName = (code: string) => byType[code]?.display_name ?? humanize(code);
    const unavailable: Record<string, string> = {};
    for (const t of types) {
        const here = current.filter((a) => a.activity_type === t.activity_type);
        if (!t.is_repeatable && here.some((a) => a.verification_status !== 'REJECTED')) {
            unavailable[t.activity_type] = 'already recorded';
            continue;
        }
        if (!t.is_repeatable && here.length) {
            unavailable[t.activity_type] = 'rejected: correct or void it first';
            continue;
        }
        if ((t.sequence_enforcement ?? '').toUpperCase() !== 'BLOCK') continue;
        const prior = t.requires_prior_types ?? [];
        const missing = prior.filter((p) => !counted.some((a) => a.activity_type === p));
        const unverified = prior.filter((p) => !missing.includes(p)
            && !counted.some((a) => a.activity_type === p && (a.verification_status === 'VERIFIED' || a.verification_status === 'NOT_REQUIRED')));
        if (missing.length) unavailable[t.activity_type] = `needs ${missing.map(typeName).join(', ')} first`;
        else if (t.requires_verified_prior && unverified.length) unavailable[t.activity_type] = `needs ${unverified.map(typeName).join(', ')} verified first`;
    }

    const fixed = Object.fromEntries(
        Object.entries(context?.attributes ?? {}).filter(([, v]) => v !== null && v !== undefined && v !== ''),
    );
    const closed = context?.status === 'CLOSED';

    // A readable name ("Teff · Meher 2019 · PLOT-1 · …") from the context's own fields; the key stays below it.
    const title = context
        ? contextTitle((register?.context_fields?.length ? register.context_fields : Object.keys(fixed)).map((f) => fixed[f] ?? null), types)
            || context.context_key
        : '';
    const shown = Object.entries(projection ?? context?.attributes ?? {})
        .filter(([k, v]) => !HIDDEN.has(k) && v !== null && v !== undefined && v !== '');
    // The subject is often one of the fields already shown (the farmer): it is shown once.
    const subjectDuplicate = (k: string, v: JsonValue) => k === 'subject_id' && shown.some(([other, value]) => other !== k && String(value) === String(v));
    const codeLabel = codeLabelFrom(types);

    return (
        <div className="min-h-screen bg-secondary-first pb-10">
            <div className="px-7.5 pt-5 flex flex-col gap-2">
                <BreadcrumbBar breadcrumb={[
                    { label: 'Activity registers', href: '/activity' },
                    { label: register ? registerLabel(register) : type, href: `/activity/${type}?tab=contexts` },
                    { label: title || contextId },
                ]} />
            </div>

            {(registersError || (!registersLoading && !register) || (contextState !== 'loading' && contextState !== 'loaded')) && (
                <p className="mx-7.5 mt-4 rounded-[10px] bg-neutral-second p-5 text-sm">
                    {registersError ? `Could not load the activity registers: ${registersError}`
                        : !register ? `No activity register named “${type}”.`
                        : contextState === 'missing' ? 'This record was not found. It may belong to another register, or the link may be out of date.'
                        : `Could not load this record: ${contextState}`}
                </p>
            )}

            <div className="mx-7.5 mt-4 grid grid-cols-1 xl:grid-cols-3 gap-4">
                <section className="rounded-[10px] bg-neutral-second p-5 flex flex-col gap-3 xl:col-span-1">
                    <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0">
                            <h1 className="text-lg font-semibold wrap-anywhere">{context ? title : contextState === 'loading' ? 'Loading…' : '—'}</h1>
                            {context && title !== context.context_key && <p className="text-xs opacity-60 wrap-anywhere">{context.context_key}</p>}
                            {context && <p className="text-sm opacity-70">{humanize(context.context_type)} · {closed ? 'Closed' : 'Open'}</p>}
                        </div>
                        <Can action={ACTIVITY_ACTIONS.correct}>
                            {context && (
                                <button type="button" className="text-sm underline shrink-0" onClick={() => setStatusDialog(context.status === 'CLOSED' ? 'reopen' : 'close')}>
                                    {context.status === 'CLOSED' ? 'Reopen' : 'Close'}
                                </button>
                            )}
                        </Can>
                    </div>
                    {context?.status === 'CLOSED' && (
                        <p className="text-sm rounded-md bg-secondary-first p-2">Closed {formatDateTime(context.closed_at)} by {context.closed_by}: {context.close_reason}</p>
                    )}
                    {statusHistory.length > 0 && (
                        <div className="text-sm flex flex-col gap-1">
                            <h2 className="font-medium">Status history</h2>
                            <ol className="flex flex-col gap-1">
                                {statusHistory.map((change, index) => (
                                    <li key={`${change.changed_at}-${index}`} className="opacity-80">
                                        {change.status === 'CLOSED' ? 'Closed' : 'Reopened'} {formatDateTime(change.changed_at)}
                                        {change.changed_by ? ` by ${change.changed_by}` : ''}
                                        {change.reason ? `: ${change.reason}` : ''}
                                    </li>
                                ))}
                            </ol>
                        </div>
                    )}
                    {(context?.replaces_context_id || context?.replaced_by_context_id) && (
                        <p className="text-sm rounded-md bg-secondary-first p-2 flex flex-col gap-1">
                            {context.replaced_by_context_id && (
                                <span>Replaced by <Link className="underline" href={`/activity/${type}/context/${context.replaced_by_context_id}`}>a later context</Link> (e.g. the crop was changed).</span>
                            )}
                            {context.replaces_context_id && (
                                <span>Replaces <Link className="underline" href={`/activity/${type}/context/${context.replaces_context_id}`}>an earlier context</Link>.</span>
                            )}
                        </p>
                    )}
                    <dl className="grid grid-cols-2 gap-x-3 gap-y-2 text-sm">
                        {location && (
                            <>
                                <dt className="opacity-70">Location</dt>
                                <dd className="min-w-0 wrap-anywhere" title={locationTooltip(geo)}>{location}</dd>
                            </>
                        )}
                        {shown
                            .filter(([k, v]) => !subjectDuplicate(k, v))
                            .map(([k, v]) => (
                                <div key={k} className="contents">
                                    <dt className="opacity-70">{k === 'subject_id' ? 'Subject' : sharedFieldTitle(types, k)}</dt>
                                    <dd className="min-w-0 wrap-anywhere">
                                        {k.endsWith('_date') || k.endsWith('_at') ? formatDate(String(v))
                                            : k === 'stage' && !codeLabel(v) ? humanize(String(v))
                                            : readableValue(v, types, codeLabel)}
                                    </dd>
                                </div>
                            ))}
                    </dl>
                </section>

                <section className="xl:col-span-2 flex flex-col gap-4">
                    <div className="flex items-center justify-between">
                        <h2 className="font-semibold">Timeline</h2>
                        <Can action={ACTIVITY_ACTIONS.create}>
                            {context && !closed && (
                                <button type="button" className="px-4 py-2 rounded-md bg-primary-first text-neutral-second text-sm" onClick={() => {
                                    // Cancel discards the entry (a draft is kept only for a reload or sign-in).
                                    if (recording) clearDraft(recordDraftKey(mnemonic, contextId));
                                    setRecording(!recording);
                                }}>
                                    {recording ? 'Cancel' : 'Record next activity'}
                                </button>
                            )}
                        </Can>
                    </div>
                    {closed && recording && (
                        <p className="text-sm rounded-md bg-neutral-second px-3 py-2">This record is closed: reopen it to record more activities.</p>
                    )}
                    <Can action={ACTIVITY_ACTIONS.create}>
                        {recording && context && !closed && types.length > 0 && (
                            <RecordActivity
                                registerMnemonic={mnemonic}
                                types={types}
                                fixed={fixed}
                                contextId={contextId}
                                initialType={recordType}
                                unavailable={unavailable}
                                locationCode={locationCode ? String(locationCode) : undefined}
                                onRecorded={() => { setRecording(false); setRefreshKey((k) => k + 1); }}
                                onOpenActivity={setOpenActivityId}
                            />
                        )}
                    </Can>
                    {mnemonic && (
                        <ActivityList
                            registerMnemonic={mnemonic}
                            types={types}
                            byType={byType}
                            contextId={contextId}
                            timeline
                            refreshKey={refreshKey}
                            sameForAll={fixed}
                            contextClosed={context ? closed : undefined}
                            openActivityId={openActivityId}
                            onChanged={() => setRefreshKey((k) => k + 1)}
                        />
                    )}
                </section>
            </div>

            <ReasonDialog
                open={!!statusDialog}
                title={statusDialog === 'close' ? 'Close this context?' : 'Reopen this context?'}
                description={statusDialog === 'close' ? 'No further activities can be recorded until it is reopened.' : undefined}
                confirmText={statusDialog === 'close' ? 'Close' : 'Reopen'}
                required={statusDialog === 'close'}
                onCancel={() => setStatusDialog(null)}
                onConfirm={async (reason) => {
                    try {
                        await api(statusDialog === 'close' ? 'close_context' : 'reopen_context',
                            { register_mnemonic: mnemonic, context_id: contextId, reason: reason || undefined });
                        toast.success(statusDialog === 'close' ? 'Closed' : 'Reopened');
                        setStatusDialog(null);
                        setRefreshKey((k) => k + 1);
                        return true;
                    } catch (error) {
                        toast.error(errorMessage(error));
                        return false;
                    }
                }}
            />
        </div>
    );
}
