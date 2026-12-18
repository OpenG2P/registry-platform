import type { ActivityType, JsonSchema, JsonValue } from "../types";

type Payload = Record<string, JsonValue>;

const isBlank = (value: JsonValue | undefined): boolean =>
    value === undefined || value === null || (typeof value === "string" && value.trim() === "")
    || (Array.isArray(value) && value.length === 0);

/** The if/then pairs of a schema (its own and those in allOf). */
function conditions(schema: JsonSchema | null | undefined): { when: JsonSchema; then: JsonSchema }[] {
    if (!schema) return [];
    const own = schema.if && schema.then ? [{ when: schema.if, then: schema.then }] : [];
    return [...own, ...(schema.allOf ?? []).flatMap((part) => conditions(part))];
}

/** Whether a payload meets an `if` that checks field values with const or enum. */
function matches(when: JsonSchema, payload: Payload): boolean {
    const checks = Object.entries(when.properties ?? {});
    if (!checks.length) return false;
    return checks.every(([field, check]) => {
        const value = payload[field];
        if (check.const !== undefined) return value === check.const;
        if (check.enum) return check.enum.some((v) => v === value);
        return !isBlank(value);
    }) && (when.required ?? []).every((field) => !isBlank(payload[field]));
}

/**
 * Conditional fields: those a `then` requires while its `if` holds (e.g. "Crop (if other)" when the
 * crop is Other), and those to hide because no condition asking for them holds.
 */
export function conditionalFields(type: ActivityType | undefined, payload: Payload): { required: Set<string>; hidden: Set<string> } {
    const schema = type?.payload_schema;
    const base = new Set(schema?.required ?? []);
    const required = new Set<string>();
    const asked = new Set<string>();
    const shown = new Set<string>();
    for (const { when, then } of conditions(schema)) {
        const fields = [...(then.required ?? []), ...Object.keys(then.properties ?? {})];
        fields.forEach((f) => asked.add(f));
        if (matches(when, payload)) {
            (then.required ?? []).forEach((f) => required.add(f));
            fields.forEach((f) => shown.add(f));
        }
    }
    const hidden = new Set([...asked].filter((f) => !base.has(f) && !shown.has(f) && isBlank(payload[f])));
    return { required, hidden };
}

function checkValue(schema: JsonSchema, value: JsonValue | undefined): string | null {
    if (isBlank(value)) return null;
    if (typeof value === "number") {
        if (schema.minimum !== undefined && value < schema.minimum) return `must be at least ${schema.minimum}`;
        if (schema.exclusiveMinimum !== undefined && value <= schema.exclusiveMinimum) return `must be more than ${schema.exclusiveMinimum}`;
        if (schema.maximum !== undefined && value > schema.maximum) return `must be at most ${schema.maximum}`;
        if (schema.exclusiveMaximum !== undefined && value >= schema.exclusiveMaximum) return `must be less than ${schema.exclusiveMaximum}`;
        if ((schema.type === "integer" || (Array.isArray(schema.type) && schema.type.includes("integer"))) && !Number.isInteger(value)) {
            return "must be a whole number";
        }
    }
    if (typeof value === "string") {
        const text = value.trim();
        if (schema.minLength !== undefined && text.length < schema.minLength) return `must be at least ${schema.minLength} characters`;
        if (schema.maxLength !== undefined && text.length > schema.maxLength) return `must be at most ${schema.maxLength} characters`;
        if (schema.pattern) {
            try {
                if (!new RegExp(schema.pattern, "u").test(text)) return "is not in the expected format";
            } catch {
                // a pattern the browser cannot read: the server checks it
            }
        }
    }
    return null;
}

/**
 * Field errors the server would refuse, by field (list rows as "field.index.column"): minimum and maximum
 * (exclusive too), whole numbers, length and pattern. Required fields are checked separately.
 */
export function fieldErrors(type: ActivityType | undefined, payload: Payload): Record<string, string> {
    const errors: Record<string, string> = {};
    for (const [field, schema] of Object.entries(type?.payload_schema?.properties ?? {})) {
        const value = payload[field];
        if (Array.isArray(value) && schema.items?.properties) {
            value.forEach((row, index) => {
                if (!row || typeof row !== "object" || Array.isArray(row)) return;
                for (const [key, column] of Object.entries(schema.items?.properties ?? {})) {
                    const error = checkValue(column, (row as Payload)[key]);
                    if (error) errors[`${field}.${index}.${key}`] = error;
                }
            });
            continue;
        }
        if (Array.isArray(value) || (value !== null && typeof value === "object")) continue;
        const error = checkValue(schema, value);
        if (error) errors[field] = error;
    }
    return errors;
}

/** Field errors as one line for a button's tooltip: "Area (ha) must be more than 0; …". */
export function fieldErrorText(type: ActivityType | undefined, errors: Record<string, string>): string {
    const properties = type?.payload_schema?.properties ?? {};
    return Object.entries(errors).map(([path, error]) => {
        const [field, index, key] = path.split(".");
        const title = properties[field]?.title || field;
        if (key !== undefined) {
            const column = properties[field]?.items?.properties?.[key]?.title || key;
            return `${title} ${Number(index) + 1}: ${column} ${error}`;
        }
        return `${title} ${error}`;
    }).join("; ");
}

/** A payload with its text trimmed ("PLOT-1 " is PLOT-1), list rows included; empty text dropped. */
export function trimPayload(payload: Payload): Payload {
    const trim = (value: JsonValue): JsonValue | undefined => {
        if (typeof value === "string") {
            const text = value.trim();
            return text === "" ? undefined : text;
        }
        if (Array.isArray(value)) return value.map((v) => trim(v)).filter((v): v is JsonValue => v !== undefined);
        if (value && typeof value === "object") {
            return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, trim(v)]).filter(([, v]) => v !== undefined)) as Payload;
        }
        return value;
    };
    return trim(payload) as Payload;
}

/** Whether two payloads hold the same values (key order ignored). */
export function samePayload(a: Payload | undefined, b: Payload | undefined): boolean {
    const norm = (value: JsonValue | undefined): string => {
        if (Array.isArray(value)) return `[${value.map(norm).join(",")}]`;
        if (value && typeof value === "object") {
            return `{${Object.keys(value).sort().map((k) => `${k}:${norm((value as Payload)[k])}`).join(",")}}`;
        }
        return JSON.stringify(value ?? null);
    };
    return norm(trimPayload(a ?? {})) === norm(trimPayload(b ?? {}));
}
