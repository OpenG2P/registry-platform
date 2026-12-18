/**
 * Unsaved form entries kept in this browser tab (sessionStorage), so a sign-in
 * redirect when the session expires during Save does not lose them.
 */
export function readDraft<T>(key: string): T | null {
    try {
        const raw = window.sessionStorage.getItem(key);
        return raw ? (JSON.parse(raw) as T) : null;
    } catch {
        return null;
    }
}

export function writeDraft(key: string, value: unknown): void {
    try {
        window.sessionStorage.setItem(key, JSON.stringify(value));
    } catch {
        // storage full or blocked: the entry is only lost on a redirect
    }
}

export function clearDraft(key: string): void {
    try {
        window.sessionStorage.removeItem(key);
    } catch {
        // nothing to clear
    }
}

export const recordDraftKey = (registerMnemonic: string, contextId?: string, subjectId?: string) =>
    `activity-draft:${registerMnemonic}:${contextId ?? ""}:${subjectId ?? ""}`;

export const correctionDraftKey = (activityId: string) => `activity-correction:${activityId}`;
