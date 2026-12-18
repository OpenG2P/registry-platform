import type { ActivityType, JsonSchema, JsonValue } from "../types";
import { conditionalFields } from "./validation";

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
    // The schema's required fields and those a condition asks for (e.g. "Crop (if other)" when the crop is Other);
    // a field the server fills (readOnly) is never the user's to fill.
    const required = [...new Set([...(schema.required ?? []), ...conditionalFields(type, payload).required])]
        .filter((field) => !properties[field]?.readOnly);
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

/** The activity a duplicate or "already recorded" message names ("… (activity <id>): correct that activity …"). */
export function existingActivityId(message: string): string | undefined {
    return message.match(/\(activity ([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\)/i)?.[1];
}

/**
 * A server message about an activity's payload in the form's words:
 * "payload: 'agent_id' is a required property" becomes "Agent ID is required",
 * "agent_id: no Agent record '…'" becomes "Agent ID: no Agent record '…'",
 * "planned_fertilizers.0.quantity_kg: -1 is less than the minimum of 0" becomes
 * "Planned fertilisers 1: Quantity (kg): -1 is less than the minimum of 0", a pattern
 * becomes "is not in the expected format", an activity type's code its name, and the
 * id of an activity named in the message is left out (the caller offers to open it).
 */
export function readableActivityError(message: string, type?: ActivityType, types: ActivityType[] = []): string {
    const properties = type?.payload_schema?.properties ?? {};
    const title = (field: string) => titleOf(properties[field], field);
    const pathTitle = (path: string) => {
        const [field, index, key] = path.split(".");
        if (index === undefined) return title(field);
        if (key === undefined) return `${title(field)} ${Number(index) + 1}`;
        return `${title(field)} ${Number(index) + 1}: ${titleOf(properties[field]?.items?.properties?.[key], key)}`;
    };
    const typeName = (code: string) => types.find((t) => t.activity_type === code)?.display_name ?? (type?.activity_type === code ? type.display_name : code);
    const parts = message
        .replace(/\s*\(activity [0-9a-f-]{36}\)/gi, "")
        .replace(/would bring back activity [0-9a-f-]{36}/i, "would bring back the activity it corrected")
        .split("; ").map((raw) => {
        const part = raw
            .replace(/'[^']*' does not match '[^']*'/, "is not in the expected format")
            .replace(/^occurred_at is in the future$/, "“When it happened” is in the future")
            .replace(/^([A-Z][A-Z0-9_]+)(?= may be recorded| is already| was rejected| with the same| recorded before| needs)/, (code) => typeName(code));
        const required = part.match(/^payload[^:]*: '([^']+)' is a required property$/);
        if (required) return `${title(required[1])} is required`;
        const nestedRequired = part.match(/^([a-z][a-z0-9_]*\.\d+): '([^']+)' is a required property$/);
        if (nestedRequired) return `${pathTitle(`${nestedRequired[1]}.${nestedRequired[2]}`)} is required`;
        const fieldMessage = part.match(/^([a-z][a-z0-9_]*(?:\.\d+(?:\.[a-z][a-z0-9_]*)?)?): (.+)$/);
        if (fieldMessage && fieldMessage[1].split(".")[0] in properties) return `${pathTitle(fieldMessage[1])}: ${fieldMessage[2]}`;
        return part;
    });
    return [...new Set(parts)].join("; ");
}
