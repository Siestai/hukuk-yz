"use client";

import { Button } from "@hukuk/ui";
import { createApiClient } from "@hukuk/web-core/api/client";
import { ApiFailure } from "@hukuk/web-core/api/unwrap";
import { useErrorMessage } from "@hukuk/web-core/hooks/use-error-message";
import { useTranslations } from "next-intl";
import { useState } from "react";

import {
    type FeedbackItem,
    type FeedbackList as FeedbackPage,
    type FeedbackParams,
    loadFeedback,
} from "@/lib/feedback";
import { FeedbackCards } from "./feedback-cards";
import { FeedbackTable } from "./feedback-table";

/** The first page from the server, then "Daha fazla yükle" reads the next ones; one row is open at a time. */
export function FeedbackList({ first, params }: { first: FeedbackPage; params: FeedbackParams }) {
    const t = useTranslations("feedback");
    const errorMessage = useErrorMessage();
    const [items, setItems] = useState<FeedbackItem[]>(first.items);
    const [cursor, setCursor] = useState(first.next_cursor);
    const [openId, setOpenId] = useState<string>();
    const [busy, setBusy] = useState(false);
    const [failure, setFailure] = useState<string>();
    const [announcement, setAnnouncement] = useState("");

    async function more() {
        if (!cursor) return;
        setBusy(true);
        setFailure(undefined);
        try {
            const next = await loadFeedback(createApiClient(), params, cursor);
            const added = next.items.filter((item) => !items.some((s) => s.id === item.id));
            setItems((seen) => [
                ...seen,
                ...added.filter((item) => !seen.some((s) => s.id === item.id)),
            ]);
            setAnnouncement(t("loadedMore", { count: added.length }));
            setCursor(next.next_cursor);
        } catch (cause) {
            const failed = cause instanceof ApiFailure ? cause : null;
            setFailure(errorMessage(failed?.code ?? "upstream_unavailable", failed?.params));
        }
        setBusy(false);
    }

    const toggle = (id: string) => setOpenId((open) => (open === id ? undefined : id));

    return (
        <div className="grid grid-cols-1 gap-4">
            <div className="hidden xl:block">
                <FeedbackTable items={items} openId={openId} onToggle={toggle} />
            </div>
            <div className="xl:hidden">
                <FeedbackCards items={items} openId={openId} onToggle={toggle} />
            </div>
            <p role="status" className="sr-only">
                {announcement}
            </p>
            {failure ? (
                <p role="alert" className="text-sm text-destructive wrap-anywhere">
                    {failure}
                </p>
            ) : null}
            {cursor ? (
                <div className="flex justify-center">
                    <Button type="button" variant="outline" disabled={busy} onClick={more}>
                        {busy ? t("loading") : t("loadMore")}
                    </Button>
                </div>
            ) : null}
        </div>
    );
}
