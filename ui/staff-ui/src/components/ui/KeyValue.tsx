'use client';

import Image from 'next/image';
import Link from 'next/link';

export type KeyValueVariant = 'split' | 'deduplication' | 'message';

export interface KeyValueProps {
    label: string;
    value: string;
    href?: string;
    valueClassName?: string;
    variant?: KeyValueVariant;
    className?: string;
    /** Split variant: wrap a long value onto more lines instead of cutting it off. */
    wrap?: boolean;
}

/**
 * Label/value row used across cards (submissions, change requests, messages, deduplication).
 */
export function KeyValue({
    label,
    value,
    href,
    valueClassName,
    variant = 'split',
    className = '',
    wrap = false,
}: KeyValueProps) {
    const root = className.trim();

    if (variant === 'deduplication') {
        return (
            <div
                className={`flex w-full overflow-hidden font-normal leading-[26px] text-neutral-first${root ? ` ${root}` : ''}`}
            >
                <span className="w-1/2 min-w-0 truncate text-[16px] text-neutral-first/50" title={label}>
                    {label} :{' '}
                </span>
                <span
                    className="w-1/2 min-w-0 truncate pl-4 text-[16px] font-normal text-neutral-first"
                    title={value}
                >
                    {value}
                </span>
            </div>
        );
    }

    if (variant === 'message') {
        return (
            <div className={`text-neutral-first${root ? ` ${root}` : ''}`}>
                <span className="text-[16px] text-neutral-first/50">{label}: </span>
                <span className={`text-[14px] font-medium ${valueClassName ?? 'text-neutral-first'}`}>{value}</span>
            </div>
        );
    }

    // items-baseline: the label (16px) and the value (14px) sit on one line instead of the value riding high.
    return (
        <div
            className={`flex w-full items-baseline overflow-hidden leading-relaxed text-neutral-first${root ? ` ${root}` : ''}`}
        >
            <span
                className="w-1/2 min-w-0 truncate text-[16px] font-normal text-neutral-first/50"
                title={label}
            >
                {label}:{' '}
            </span>
            <span className={`w-1/2 min-w-0 text-[14px] font-medium ${wrap && !href ? 'wrap-anywhere' : 'truncate'}`}>
                {href ? (
                    <Link
                        href={href}
                        className={`inline-flex max-w-full items-center truncate ${valueClassName ?? 'text-neutral-first'}`}
                        title={value}
                    >
                        <span className="truncate">{value}</span>
                        <Image
                            src="/images/common/arrow_next_01.png"
                            alt=""
                            width={14}
                            height={14}
                            className="ml-1 inline-block shrink-0"
                        />
                    </Link>
                ) : (
                    <span
                        className={`${wrap ? '' : 'truncate '}${valueClassName ?? 'text-neutral-first'}`}
                        title={value}
                    >
                        {value}
                    </span>
                )}
            </span>
        </div>
    );
}
