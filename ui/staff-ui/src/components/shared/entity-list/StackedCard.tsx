'use client';

import { ReactNode } from 'react';
import Image from 'next/image';
import { useTranslations } from 'next-intl';
import { KeyValue } from '@/components/ui/KeyValue';

export interface StackedCardField {
    label: string;
    value: string;
    valueClassName?: string;
}

export interface StackedCardColumn {
    fields?: StackedCardField[];
    content?: ReactNode;
}

export interface StackedCardProps {
    title: string;
    columns: StackedCardColumn[];
    onViewDetails?: () => void;
    viewDetailsDisabled?: boolean;
    selectable?: boolean;
    selected?: boolean;
    onSelectChange?: (selected: boolean) => void;
}

// Literal class names, so Tailwind keeps them: as many columns as the card has, with no empty column on the right.
const XL_GRID_COLS: Record<number, string> = {
    1: 'xl:grid-cols-1',
    2: 'xl:grid-cols-2',
    3: 'xl:grid-cols-3',
    4: 'xl:grid-cols-4',
};

export default function StackedCard({
    title,
    columns,
    onViewDetails,
    viewDetailsDisabled = false,
    selectable = false,
    selected = false,
    onSelectChange,
}: StackedCardProps) {
    const t = useTranslations();
    const heading = title?.trim() || '—';

    return (
        <div className="rounded-[10px] bg-neutral-second px-4 py-5 sm:px-6 lg:px-10">
            <div className="mb-4 flex items-start gap-3">
                {selectable ? (
                    <label
                        className="mt-1.5 shrink-0 flex items-center cursor-pointer"
                        onClick={(event) => event.stopPropagation()}
                    >
                        <input
                            type="checkbox"
                            checked={selected}
                            onChange={(event) => onSelectChange?.(event.target.checked)}
                            className="size-4 accent-primary-second"
                            aria-label={heading}
                        />
                    </label>
                ) : null}
                <h3
                    className="min-w-0 flex-1 text-[20px] font-semibold leading-snug tracking-tight text-neutral-first line-clamp-2 md:text-[22px]"
                    title={heading !== '—' ? heading : undefined}
                >
                    {heading}
                </h3>
            </div>

            <div
                className={`grid grid-cols-1 items-stretch gap-4 text-[16px] text-neutral-first/50 sm:grid-cols-2 sm:gap-6 ${
                    XL_GRID_COLS[Math.min(Math.max(columns.length, 1), 4)]
                }`}
            >
                {columns.map((column, index) => (
                    <div key={index} className="flex h-full min-h-0 min-w-0 flex-col">
                        <div
                            className={`flex flex-1 flex-col space-y-2 ${
                                index % 2 === 1 ? 'sm:border-l-2 sm:border-secondary-second sm:pl-6' : ''
                            } ${
                                index > 0 ? 'xl:border-l-2 xl:border-secondary-second xl:pl-6' : 'xl:border-l-0 xl:pl-0'
                            }`}
                        >
                            {column.content ??
                                column.fields?.map((field, fieldIndex) => (
                                    <KeyValue
                                        key={`${field.label}-${fieldIndex}`}
                                        label={field.label}
                                        value={field.value}
                                        valueClassName={field.valueClassName}
                                        wrap
                                    />
                                ))}
                        </div>
                    </div>
                ))}
            </div>

            <div className="my-4 border-t border-secondary-second" />

            <div className="flex items-center justify-between">
                <button
                    type="button"
                    disabled={viewDetailsDisabled || !onViewDetails}
                    onClick={() => onViewDetails?.()}
                    className="flex items-center gap-2 whitespace-nowrap text-[14px] font-normal text-neutral-first opacity-60 transition hover:opacity-100 disabled:cursor-default disabled:opacity-40 disabled:hover:opacity-40"
                >
                    {t.has('view_details') ? t('view_details') : 'View details'}
                    <Image
                        src="/images/common/arrow_next_01.png"
                        alt=""
                        width={14}
                        height={14}
                        className="h-2.5 w-2.5 sm:h-3.5 sm:w-3.5"
                    />
                </button>
            </div>
        </div>
    );
}
