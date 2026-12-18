import type { JsonValue } from "../types";
import { formatNumberish, humanizeField } from "../utils/labels";

type CodeLabel = (code: JsonValue | undefined) => string | undefined;

/** One value: a code by its label, a number rounded, a list or object as readable pairs (not JSON). */
function readable(value: JsonValue | undefined, codeLabel?: CodeLabel): string {
    if (value === null || value === undefined || value === "") return "—";
    if (typeof value === "boolean") return value ? "Yes" : "No";
    if (Array.isArray(value)) return value.map((v) => readable(v, codeLabel)).join(", ");
    if (typeof value === "object") {
        return Object.entries(value).map(([k, v]) => `${codeLabel?.(k) ?? humanizeField(k)}: ${readable(v, codeLabel)}`).join(", ");
    }
    return codeLabel?.(value) ?? formatNumberish(value);
}

/** An aggregate's values as compact "label: value" pairs; `codeLabel` names codes (e.g. CROP_TEFF → Teff). */
export default function AggregateValues({ value, codeLabel }: { value: Record<string, JsonValue>; codeLabel?: CodeLabel }) {
    const entries = Object.entries(value ?? {});
    if (!entries.length) return <span className="opacity-60">—</span>;
    return (
        <span className="flex flex-wrap gap-x-4 gap-y-1">
            {entries.map(([key, v]) => (
                <span key={key} className="whitespace-nowrap">
                    <span className="opacity-70">{codeLabel?.(key) ?? humanizeField(key)}:</span>{" "}
                    <span className="tabular-nums">{readable(v, codeLabel)}</span>
                </span>
            ))}
        </span>
    );
}
