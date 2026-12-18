"use client";

import { useEffect, useState } from "react";
import { toast } from "react-toastify";
import { errorMessage, useActivityApi } from "../hooks/useActivityApi";
import { useActivityTypes } from "../hooks/useActivityTypes";
import type { Indicator, IndicatorResult, JsonValue } from "../types";
import { indicatorColumns, type IndicatorColumn } from "../utils/geo";
import { codeLabelFrom, formatNumberish, humanize, humanizeField } from "../utils/labels";

/** A group_by cell: a geo level's name (code in the tooltip), else the code's label (e.g. CROP_TEFF → Teff). */
function GroupCell({ column, row, codeLabel }: { column: IndicatorColumn; row: Record<string, JsonValue>; codeLabel: (code: JsonValue | undefined) => string | undefined }) {
    const value = row[column.key];
    if (column.nameKey) {
        const name = row[column.nameKey];
        const code = value === null || value === undefined ? undefined : String(value);
        return <td className="py-1.5 pr-3" title={code}>{name === null || name === undefined || name === "" ? code ?? "—" : String(name)}</td>;
    }
    return <td className="py-1.5 pr-3">{codeLabel(value) ?? (typeof value === "number" ? formatNumberish(value) : humanize(String(value ?? "—")))}</td>;
}

/** Configured indicators over the register's projection, each as a table with a proportional bar. */
export default function Indicators({ registerMnemonic }: { registerMnemonic: string }) {
    const api = useActivityApi();
    const { types } = useActivityTypes(registerMnemonic);
    const codeLabel = codeLabelFrom(types);
    const [indicators, setIndicators] = useState<Indicator[]>([]);
    const [results, setResults] = useState<Record<string, IndicatorResult>>({});
    const [state, setState] = useState<"loading" | "loaded" | string>("loading");

    useEffect(() => {
        api<Indicator[]>("get_indicators", { register_mnemonic: registerMnemonic })
            .then(async ({ data }) => {
                setIndicators(data ?? []);
                setState("loaded");
                const computed: Record<string, IndicatorResult> = {};
                for (const indicator of data ?? []) {
                    try {
                        const { data: result } = await api<IndicatorResult>("compute_indicator", {
                            register_mnemonic: registerMnemonic, indicator_code: indicator.indicator_code,
                        });
                        computed[indicator.indicator_code] = result;
                    } catch (error) {
                        toast.error(`${indicator.display_name}: ${errorMessage(error)}`);
                    }
                }
                setResults(computed);
            })
            .catch((error) => setState(errorMessage(error)));
    }, [api, registerMnemonic]);

    if (state === "loading") return <p className="text-sm opacity-70">Loading…</p>;
    if (state !== "loaded") return <p className="text-sm text-toast-failed">Could not load the indicators: {state}</p>;
    if (!indicators.length) return <p className="text-sm opacity-70">No indicators are configured for this register.</p>;

    return (
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
            {indicators.map((indicator) => {
                const result = results[indicator.indicator_code];
                const max = Math.max(1, ...(result?.rows ?? []).map((r) => Number(r.value) || 0));
                const columns = result ? indicatorColumns(result.group_by, humanizeField) : [];
                return (
                    <section key={indicator.indicator_code} className="rounded-[10px] bg-neutral-second p-4 flex flex-col gap-3">
                        <h3 className="font-medium">{indicator.display_name}{indicator.unit ? ` (${indicator.unit})` : ""}</h3>
                        {!result && <p className="text-sm opacity-70">Computing…</p>}
                        {result && result.rows.length === 0 && <p className="text-sm opacity-70">No data yet.</p>}
                        {result && result.rows.length > 0 && (
                            <table className="w-full text-sm">
                                <thead>
                                    <tr className="text-left">
                                        {columns.map((c) => <th key={c.key} className="py-1 pr-3 font-medium">{c.header}</th>)}
                                        <th className="py-1 font-medium text-right">Value</th>
                                        <th className="py-1 w-1/3" aria-hidden />
                                    </tr>
                                </thead>
                                <tbody>
                                    {result.rows.map((row, i) => (
                                        <tr key={i} className="border-t border-secondary-second">
                                            {columns.map((c) => <GroupCell key={c.key} column={c} row={row} codeLabel={codeLabel} />)}
                                            <td className="py-1.5 text-right tabular-nums">{Number(row.value ?? 0).toLocaleString(undefined, { maximumFractionDigits: 2 })}</td>
                                            <td className="py-1.5 pl-3">
                                                <div className="h-2 rounded-full bg-primary-first" style={{ width: `${(100 * (Number(row.value) || 0)) / max}%` }} />
                                            </td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        )}
                    </section>
                );
            })}
        </div>
    );
}
