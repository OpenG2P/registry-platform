import type { ActivityType, JsonSchema, JsonValue } from "../types";

type Payload = Record<string, JsonValue>;

const isBlank = (value: JsonValue | undefined): boolean =>
    value === undefined ||
    value === null ||
    (typeof value === "string" && value.trim() === "") ||
    (Array.isArray(value) && value.length === 0);

const titleOf = (schema: JsonSchema | undefined, field: string): string => schema?.title || field;

/**
 * The labels of the required fields a payload leaves empty, in the form's order:
 * the activity type's required fields, then the required columns of each list
 * row (e.g. "Inputs 2: Crop"). Empty means the form can be saved.
 */
export function missingRequiredFields(type: ActivityType | undefined, payload: Payload): string[] {
    const schema = type?.payload_schema;
    if (!schema) return [];
    const properties = schema.properties ?? {};
    const required = schema.required ?? [];
    const ordered = [
        ...Object.keys(properties).filter((field) => required.includes(field)),
        ...required.filter((field) => !(field in properties)),
    ];
    const missing = ordered.filter((field) => isBlank(payload[field])).map((field) => titleOf(properties[field], field));

    for (const [field, fieldSchema] of Object.entries(properties)) {
        const rows = payload[field];
        const item = fieldSchema.items;
        if (!Array.isArray(rows) || !item?.required?.length) continue;
        rows.forEach((row, index) => {
            if (!row || typeof row !== "object" || Array.isArray(row)) return;
            for (const key of item.required ?? []) {
                if (isBlank((row as Payload)[key])) {
                    missing.push(`${titleOf(fieldSchema, field)} ${index + 1}: ${titleOf(item.properties?.[key], key)}`);
                }
            }
        });
    }
    return missing;
}

/**
 * A server message about an activity's payload in the form's words:
 * "payload: 'agent_id' is a required property" becomes "Agent ID is required",
 * and "agent_id: no Agent record '…'" becomes "Agent ID: no Agent record '…'".
 */
export function readableActivityError(message: string, type?: ActivityType): string {
    const properties = type?.payload_schema?.properties ?? {};
    const title = (field: string) => titleOf(properties[field], field);
    const parts = message.split("; ").map((part) => {
        const required = part.match(/^payload[^:]*: '([^']+)' is a required property$/);
        if (required) return `${title(required[1])} is required`;
        const fieldMessage = part.match(/^([a-z][a-z0-9_]*): (.+)$/);
        if (fieldMessage && fieldMessage[1] in properties) return `${title(fieldMessage[1])}: ${fieldMessage[2]}`;
        return part;
    });
    return [...new Set(parts)].join("; ");
}
