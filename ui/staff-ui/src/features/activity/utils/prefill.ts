import type { ActivityType, JsonValue } from "../types";

const FILE_LIKE = /photo|document/i;

/**
 * The part of an earlier payload worth carrying into a new entry: only the
 * fields that stay the same from one activity to the next — the register's
 * context fields (farmer, plot, season, crop), its batch carry fields and the
 * location — when the form has them. Observations (condition, severity, loss,
 * estimated yield), remarks, dates, photos and computed values are left for
 * the user to enter again: copying them would record the last visit's data.
 */
export function prefillPayload(type: ActivityType, payload: Record<string, JsonValue>, stableFields: string[]): Record<string, JsonValue> {
    const properties = type.payload_schema?.properties;
    const ethiopian = new Set(type.ethiopian_date_fields ?? []);
    const stable = new Set(stableFields);
    return Object.fromEntries(
        Object.entries(payload ?? {}).filter(([field, value]) => {
            if (value === null || value === undefined || value === "") return false;
            if (!stable.has(field)) return false;
            if (properties && !properties[field]) return false;
            if (properties?.[field]?.readOnly) return false;
            const format = properties?.[field]?.format;
            if (format === "date" || format === "date-time") return false;
            if (field.endsWith("_ec") || ethiopian.has(field)) return false;
            return !FILE_LIKE.test(field);
        }),
    );
}

/**
 * The part of a form entry another activity type can take, when the type is
 * changed: the fields in its schema, and the fixed ones. The form shows only
 * the type's own fields, so any other would be sent unseen, and a schema with
 * `additionalProperties: false` refuses it (e.g. a crop plan's planned seed in
 * a Sown entry).
 */
export function keepTypeFields(
    type: ActivityType | undefined,
    row: Record<string, JsonValue>,
    fixed: Record<string, JsonValue> = {},
): Record<string, JsonValue> {
    const properties = type?.payload_schema?.properties;
    if (!properties) return { ...row };
    return Object.fromEntries(Object.entries(row).filter(([field]) => properties[field] !== undefined || field in fixed));
}
