"use client";

import { useEffect, useState } from "react";
import { errorMessage, useActivityApi } from "./useActivityApi";
import type { ActivityRegister, RegisterUiHints } from "../types";

const NONE: ActivityRegister[] = [];

// One request for the page, shared by every list, drawer and form that needs the registers;
// a failed request is not kept, so the next mount asks again.
let shared: { promise: Promise<ActivityRegister[]>; value?: ActivityRegister[] } | null = null;

/**
 * Activity registers in this instance (empty when the user may not view
 * activities). Pass enabled=false to skip the call, e.g. without activity:view.
 * `error` is set when they could not be loaded (not the same as having none).
 */
export function useActivityRegisters(enabled = true) {
    const api = useActivityApi();
    const [registers, setRegisters] = useState<ActivityRegister[]>(shared?.value ?? NONE);
    const [loading, setLoading] = useState(!shared?.value);
    const [error, setError] = useState<string | null>(null);

    useEffect(() => {
        if (!enabled) return;
        let cancelled = false;
        if (!shared) {
            const entry: { promise: Promise<ActivityRegister[]>; value?: ActivityRegister[] } = {
                promise: api<ActivityRegister[]>("get_activity_registers", {}).then(({ data }) => data ?? []),
            };
            entry.promise.then((value) => { entry.value = value; }, () => { if (shared === entry) shared = null; });
            shared = entry;
        }
        shared.promise
            .then((value) => { if (!cancelled) { setRegisters(value); setError(null); } })
            .catch((e) => { if (!cancelled) { setRegisters(NONE); setError(errorMessage(e)); } })
            .finally(() => { if (!cancelled) setLoading(false); });
        return () => { cancelled = true; };
    }, [api, enabled]);

    return { registers: enabled ? registers : NONE, loading: enabled && loading, error: enabled ? error : null };
}

/** A register's presentation hints (empty until loaded, or when it sets none). */
export function useRegisterHints(registerMnemonic: string): { hints: RegisterUiHints; contextFields: string[]; loading: boolean } {
    const { registers, loading } = useActivityRegisters(!!registerMnemonic);
    const register = findRegister(registers, registerMnemonic);
    return { hints: register?.ui_hints ?? {}, contextFields: register?.context_fields ?? [], loading };
}

/** Register from the URL segment (lower-case mnemonic). */
export function findRegister(registers: ActivityRegister[], segment: string) {
    return registers.find((r) => r.register_mnemonic.toLowerCase() === segment.toLowerCase());
}
