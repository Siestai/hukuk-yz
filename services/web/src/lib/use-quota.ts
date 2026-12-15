"use client";

import { createApiClient } from "@hukuk/web-core/api/client";
import { useEffect, useMemo, useState } from "react";

import { getQuota } from "./chat-client";
import type { ChatQuota } from "./chat-types";

/**
 * The day's remaining questions. It is read on load and again each time an answer has finished
 * (`busy` goes back to false), so a sent question is counted on screen. A failed read leaves the
 * last value: the server still refuses with `chat_daily_limit` when the limit is reached.
 */
export function useQuota(busy: boolean): ChatQuota | null {
    const api = useMemo(() => createApiClient(), []);
    const [quota, setQuota] = useState<ChatQuota | null>(null);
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
    }, [api, busy]);
    return quota;
}
