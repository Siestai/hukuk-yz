"use client";

import { createApiClient } from "@hukuk/web-core/api/client";
import { useCallback, useEffect, useMemo, useState } from "react";

import { getQuota } from "./chat-client";
import type { ChatQuota } from "./chat-types";

/** Just past the reset, so the server already counts the new day. */
const RESET_MARGIN_MS = 2000;
/** setTimeout fires at once above 2^31-1 ms; a longer wait is simply not scheduled. */
const MAX_TIMER_MS = 2 ** 31 - 1;

/**
 * The day's remaining questions. It is read on load, each time an answer has finished (`busy` goes
 * back to false), once `resets_at` has passed, and when the tab becomes visible or focused again,
 * so an exhausted composer opens after midnight without a reload. A failed read leaves the last
 * value: the server still refuses with `chat_daily_limit` when the limit is reached.
 */
export function useQuota(busy: boolean): ChatQuota | null {
    const api = useMemo(() => createApiClient(), []);
    const [quota, setQuota] = useState<ChatQuota | null>(null);
    const [wake, setWake] = useState(0);
    const refresh = useCallback(() => setWake((n) => n + 1), []);

    useEffect(() => {
        if (busy) return;
        let current = true;
        getQuota(api).then(
            (next) => {
                if (current) setQuota(next);
            },
            () => undefined,
        );
        return () => {
            current = false;
        };
    }, [api, busy, wake]);

    const resetsAt = quota?.resets_at;
    useEffect(() => {
        if (!resetsAt) return;
        const target = Date.parse(resetsAt);
        if (Number.isNaN(target)) return;
        const wait = target - Date.now() + RESET_MARGIN_MS;
        // A reset already past would loop on a stale value; the visibility events still cover it.
        if (wait <= 0 || wait > MAX_TIMER_MS) return;
        const timer = setTimeout(refresh, wait);
        return () => clearTimeout(timer);
    }, [resetsAt, refresh]);

    useEffect(() => {
        const onVisible = () => {
            if (document.visibilityState === "visible") refresh();
        };
        document.addEventListener("visibilitychange", onVisible);
        window.addEventListener("focus", refresh);
        return () => {
            document.removeEventListener("visibilitychange", onVisible);
            window.removeEventListener("focus", refresh);
        };
    }, [refresh]);

    return quota;
}
