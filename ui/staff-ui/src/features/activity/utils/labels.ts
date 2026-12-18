import type { ActivityType, JsonValue } from "../types";

/** Human label for a payload field from the type's JSON Schema, falling back to the field name. */
export function fieldLabel(type: ActivityType | undefined, field: string): string {
    const title = type?.payload_schema?.properties?.[field]?.title;
    return title || field.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

/** Display a payload value: code-list label if known, then the reference label, then the raw value. */
export function displayValue(type: ActivityType | undefined, field: string, value: JsonValue | undefined, display?: Record<string, JsonValue>): string {
    if (value === null || value === undefined || value === "") return "—";
    const options = type?.reference_options?.[field];
    const label = (code: JsonValue) => options?.find((o) => o.code === code)?.label ?? String(display?.[field] ?? code);
    if (Array.isArray(value)) {
        if (value.length && value[0] !== null && typeof value[0] === "object") {
            // List rows (e.g. fertilisers): each column by its label, codes by their code-list label.
            const columns = type?.payload_schema?.properties?.[field]?.items?.properties ?? {};
            return value.map((row) => Object.entries(row as Record<string, JsonValue>)
                .filter(([, v]) => v !== null && v !== undefined && v !== "")
                .map(([key, v]) => {
                    const rowOptions = type?.reference_options?.[`${field}.${key}`];
                    const shown = rowOptions?.find((o) => o.code === v)?.label ?? formatNumberish(v);
                    return `${columns[key]?.title || humanize(key)}: ${shown}`;
                })
                .join(", ")).join("; ");
        }
        // Without loaded options the reference label is already the whole list: show it once.
        if (!options && typeof display?.[field] === "string" && display[field]) return String(display[field]);
        return value.map((code) => options?.find((o) => o.code === code)?.label ?? String(code)).join(", ");
    }
    if (typeof value === "boolean") return value ? "Yes" : "No";
    if (typeof value === "object") return JSON.stringify(value);
    return typeof value === "number" ? formatNumberish(value) : label(value);
}

/** The app's language (the page's lang attribute), for dates and numbers; the browser's when unset. */
export function appLocale(): string | undefined {
    if (typeof document === "undefined") return undefined;
    return document.documentElement.lang || undefined;
}

/** A number, or a decimal the API sent as a string ("2.5000"), shown with at most 2 decimals; anything else as is. */
export function formatNumberish(value: JsonValue | undefined): string {
    if (value === null || value === undefined || value === "") return "—";
    const number = typeof value === "number" ? value
        : typeof value === "string" && /^-?\d+(\.\d+)?$/.test(value.trim()) ? Number(value) : null;
    if (number === null || !Number.isFinite(number)) return String(value);
    return number.toLocaleString(appLocale(), { maximumFractionDigits: 2 });
}

/**
 * A code's label from any code list of the register's types (codes are list-prefixed, e.g.
 * CROP_TEFF, GS_FLOWERING), or undefined when no list has it.
 */
export function codeLabelFrom(types: ActivityType[]): (code: JsonValue | undefined) => string | undefined {
    const labels = new Map<string, string>();
    for (const t of types) {
        for (const options of Object.values(t.reference_options ?? {})) {
            for (const o of options ?? []) if (!labels.has(o.code)) labels.set(o.code, o.label);
        }
    }
    return (code) => (code === null || code === undefined ? undefined : labels.get(String(code)));
}

/** A value from a projection or aggregate: its code label, an activity type's name, a formatted number, else as is. */
export function readableValue(value: JsonValue | undefined, types: ActivityType[], codeLabel = codeLabelFrom(types)): string {
    if (value === null || value === undefined || value === "") return "—";
    if (typeof value === "boolean") return value ? "Yes" : "No";
    const label = codeLabel(value);
    if (label) return label;
    const type = types.find((t) => t.activity_type === value);
    if (type) return type.display_name;
    if (typeof value === "object") return JSON.stringify(value);
    return formatNumberish(value);
}

const UNIT_SUFFIXES: [RegExp, string][] = [
    [/_qt_per_ha$/, " (qt/ha)"], [/_kg_per_ha$/, " (kg/ha)"], [/_ha$/, " (ha)"], [/_qt$/, " (qt)"],
    [/_kg$/, " (kg)"], [/_percent$/, " (%)"], [/_pct$/, " (%)"],
];

/** "area_sown_ha" → "Area sown (ha)", "yield_qt_per_ha" → "Yield (qt/ha)". */
export function humanizeField(field: string): string {
    for (const [suffix, unit] of UNIT_SUFFIXES) {
        if (suffix.test(field)) return `${humanize(field.replace(suffix, ""))}${unit}`;
    }
    return humanize(field);
}

/**
 * A field's title as the register's forms give it, when every form with the field gives the same one
 * ("area_ha" is "Planned area" in one form and "Area sown" in another, so it stays "Area (ha)"); else
 * the humanised name with its unit.
 */
export function sharedFieldTitle(types: ActivityType[], field: string): string {
    const titles = [...new Set(types.map((t) => t.payload_schema?.properties?.[field]?.title).filter((title): title is string => !!title))];
    return titles.length === 1 && titles[0] ? titles[0] : humanizeField(field);
}

/**
 * A readable name for a context from its key or field values: code labels first, most specific first,
 * with a year joined to the last of them, then the other values, most specific first.
 * E.g. "FARMER-1|PLOT-1|2019|SEASON_MEHER|CROP_TEFF" → "Teff · Meher 2019 · PLOT-1 · FARMER-1".
 */
export function contextTitle(parts: JsonValue[], types: ActivityType[]): string {
    const codeLabel = codeLabelFrom(types);
    const shown = parts.filter((p) => p !== null && p !== undefined && p !== "").map(String);
    const labelled = shown.map((p) => codeLabel(p)).filter((l): l is string => !!l).reverse();
    const plain = shown.filter((p) => !codeLabel(p));
    const years = labelled.length ? plain.filter((p) => /^\d{4}$/.test(p)) : [];
    const others = plain.filter((p) => !years.includes(p)).reverse();
    if (years.length) labelled[labelled.length - 1] = `${labelled[labelled.length - 1]} ${years.join(" ")}`;
    return [...labelled, ...others].join(" · ");
}

/** A context key's parts ("PLOT-1|2019|SEASON_MEHER|CROP_TEFF"). */
export function contextKeyParts(key?: string | null): string[] {
    return key ? key.split("|") : [];
}

export function humanize(code?: string | null): string {
    if (!code) return "—";
    return code.replace(/_/g, " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase());
}

export function formatDateTime(iso?: string | null): string {
    if (!iso) return "—";
    const d = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`);
    return d.toLocaleString(appLocale(), { year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

export function formatDate(iso?: string | null): string {
    if (!iso) return "—";
    return new Date(`${iso.slice(0, 10)}T00:00:00Z`).toLocaleDateString(appLocale(), { year: "numeric", month: "short", day: "numeric", timeZone: "UTC" });
}

/** "CropSown" → "Crop Sown", "crop_sown" → "Crop Sown". */
export function humanizeMnemonic(mnemonic: string): string {
    return mnemonic
        .replace(/[_-]+/g, " ")
        .replace(/([a-z0-9])([A-Z])/g, "$1 $2")
        .replace(/\b\w/g, (c) => c.toUpperCase())
        .trim();
}

/** Short name of an activity register: its register_subject, else the humanised mnemonic. */
export function registerLabel(register: { register_mnemonic: string; register_subject?: string | null }): string {
    return register.register_subject || humanizeMnemonic(register.register_mnemonic);
}

/** URL of an activity register page (lower-case mnemonic). */
export function activityRegisterPath(mnemonic: string): string {
    return `/activity/${mnemonic.toLowerCase()}`;
}

/** Today's date where the user is (not in UTC), as YYYY-MM-DD. */
export function localToday(): string {
    const now = new Date();
    return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}
