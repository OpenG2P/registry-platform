'use client';

import { useState } from 'react';
import { useParams, useSearchParams } from 'next/navigation';
import { BreadcrumbBar } from '@/components/shared';
import Can from '@/components/shared/Can';
import { useRbac } from '@/context/RbacContext';
import { usePathname, useRouter } from '@/i18n/navigation';
import { ACTIVITY_ACTIONS } from '@/features/shared/permissions';
import { useActivityRegisters, findRegister } from '@/features/activity/hooks/useActivityRegisters';
import { useActivityTypes } from '@/features/activity/hooks/useActivityTypes';
import ActivityList from '@/features/activity/components/ActivityList';
import ContextList from '@/features/activity/components/ContextList';
import WorkList from '@/features/activity/components/WorkList';
import Indicators from '@/features/activity/components/Indicators';
import AdminPanel from '@/features/activity/components/AdminPanel';
import RecordActivity, { type RecordSubject } from '@/features/activity/components/RecordActivity';
import Summaries from '@/features/activity/components/Summaries';
import { registerLabel } from '@/features/activity/utils/labels';

type Tab = 'activities' | 'contexts' | 'work' | 'summaries' | 'indicators' | 'record' | 'admin';
const TABS: readonly Tab[] = ['activities', 'contexts', 'work', 'summaries', 'indicators', 'record', 'admin'];
const isTab = (value: string | null): value is Tab => !!value && (TABS as readonly string[]).includes(value);

/** One activity register: its activities, contexts, work list, indicators and settings. */
export default function ActivityRegisterPage() {
    const { type } = useParams<{ type: string }>();
    const { registers, loading, error } = useActivityRegisters();
    const register = findRegister(registers, type);
    const mnemonic = register?.register_mnemonic ?? '';
    const { types, byType, loading: typesLoading, error: typesError } = useActivityTypes(mnemonic);
    const { can, loading: rbacLoading } = useRbac();
    const searchParams = useSearchParams();
    const router = useRouter();
    const pathname = usePathname();
    const [tab, setTabState] = useState<Tab>(() => {
        const fromUrl = searchParams.get('tab');
        return isTab(fromUrl) ? fromUrl : 'activities';
    });
    // An activity to open (?activity=<id>, or one a message names).
    const [openActivityId, setOpenActivityId] = useState<string | undefined>(searchParams.get('activity') ?? undefined);
    // The tab goes in the address, so a reload or the back button returns to it.
    const setTab = (next: Tab) => {
        setTabState(next);
        const params = new URLSearchParams(searchParams.toString());
        params.set('tab', next);
        params.delete('activity');
        router.replace(`${pathname}?${params.toString()}`, { scroll: false });
    };
    const openActivity = (activityId: string) => {
        setOpenActivityId(activityId);
        if (tab !== 'activities') setTab('activities');
    };
    // Recording from a registry record's profile (?tab=record&subject_internal_record_id=…).
    const subjectInternalRecordId = searchParams.get('subject_internal_record_id') ?? undefined;
    const subject: RecordSubject | undefined = subjectInternalRecordId
        ? {
            internalRecordId: subjectInternalRecordId,
            registerMnemonic: searchParams.get('subject_register_mnemonic') ?? undefined,
            label: searchParams.get('subject_label') ?? undefined,
        }
        : undefined;
    const contextId = searchParams.get('context_id') ?? undefined;
    const [refreshKey, setRefreshKey] = useState(0);

    if (loading) return <div className="p-8 text-sm opacity-70">Loading…</div>;
    if (error) return <div className="p-8 text-sm text-toast-failed">Could not load the activity registers: {error}</div>;
    if (!register) return <div className="p-8 text-sm">No activity register named “{type}”.</div>;
    const typesNote = typesLoading
        ? <p className="text-sm opacity-70">Loading…</p>
        : typesError
            ? <p className="text-sm text-toast-failed">Could not load the activity types: {typesError}</p>
            : types.length === 0 ? <p className="text-sm opacity-70">No activity types are set up for this register.</p> : null;
    const notAllowed = (action: string) => !rbacLoading && !can(action);

    const tabs: { id: Tab; label: string; action?: string }[] = [
        { id: 'activities', label: 'Activities' },
        { id: 'contexts', label: register.has_projection ? 'Current state' : 'Contexts' },
        { id: 'work', label: 'Work list' },
        { id: 'summaries', label: 'Summaries' },
        { id: 'indicators', label: 'Indicators' },
        { id: 'record', label: 'Record', action: ACTIVITY_ACTIONS.create },
        { id: 'admin', label: 'Settings', action: ACTIVITY_ACTIONS.configure },
    ];

    return (
        <div className="min-h-screen bg-secondary-first pb-10">
            <div className="px-7.5 pt-5 flex flex-col gap-2">
                <BreadcrumbBar breadcrumb={[{ label: 'Activity registers', href: '/activity' }, { label: registerLabel(register) }]} />
                {register.register_description && <p className="text-sm opacity-80">{register.register_description}</p>}
            </div>

            <nav className="mx-7.5 mt-4 flex flex-wrap gap-1 border-b border-secondary-second" aria-label="Sections">
                {tabs.map((t) => {
                    const button = (
                        <button
                            key={t.id}
                            type="button"
                            onClick={() => setTab(t.id)}
                            className={`px-4 py-2 text-sm rounded-t-md ${tab === t.id ? 'bg-neutral-second font-semibold border border-b-0 border-secondary-second' : 'opacity-80 hover:opacity-100'}`}
                            aria-current={tab === t.id ? 'page' : undefined}
                        >
                            {t.label}
                        </button>
                    );
                    return t.action ? <Can key={t.id} action={t.action}>{button}</Can> : button;
                })}
            </nav>

            <main className="mx-7.5 mt-4">
                {tab === 'activities' && (
                    <ActivityList
                        registerMnemonic={mnemonic}
                        types={types}
                        byType={byType}
                        refreshKey={refreshKey}
                        initialSearch={searchParams.get('search') ?? undefined}
                        openActivityId={openActivityId}
                    />
                )}
                {tab === 'contexts' && <ContextList registerMnemonic={mnemonic} hasProjection={register.has_projection} />}
                {tab === 'work' && <WorkList registerMnemonic={mnemonic} types={types} byType={byType} typesLoading={typesLoading} />}
                {tab === 'summaries' && <Summaries registerMnemonic={mnemonic} />}
                {tab === 'indicators' && <Indicators registerMnemonic={mnemonic} />}
                {tab === 'record' && (notAllowed(ACTIVITY_ACTIONS.create)
                    ? <p className="text-sm">You do not have permission to record activities.</p>
                    : typesNote ?? (
                        <Can action={ACTIVITY_ACTIONS.create}>
                            <RecordActivity
                                registerMnemonic={mnemonic}
                                types={types}
                                contextId={contextId}
                                subject={subject}
                                onRecorded={() => { setRefreshKey((k) => k + 1); setTab('activities'); }}
                                onSomeRecorded={() => setRefreshKey((k) => k + 1)}
                                onOpenActivity={openActivity}
                            />
                        </Can>
                    ))}
                {tab === 'admin' && (notAllowed(ACTIVITY_ACTIONS.configure)
                    ? <p className="text-sm">You do not have permission to change these settings.</p>
                    : (
                        <Can action={ACTIVITY_ACTIONS.configure}>
                            <AdminPanel registerMnemonic={mnemonic} types={types} hasProjection={register.has_projection} />
                        </Can>
                    ))}
            </main>
        </div>
    );
}
