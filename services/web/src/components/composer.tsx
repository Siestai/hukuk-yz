"use client";

import { Button, Textarea } from "@hukuk/ui";
import { useResetTime } from "@hukuk/web-core/hooks/use-reset-time";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";

import type { ChatQuota } from "@/lib/chat-types";

/** Text to put into the box (an example question); a new `id` puts it again, even the same text. */
export type Draft = { text: string; id: number };

/** The question box at the bottom. Enter sends, Shift+Enter starts a new line. */
export function Composer({
    disabled,
    onSend,
    quota = null,
    draft = null,
}: {
    disabled: boolean;
    onSend: (text: string) => void;
    /** The day's allowance; null (not read yet, or an unlimited role) shows nothing and blocks nothing. */
    quota?: ChatQuota | null;
    /** Fills the box and moves the focus into it; it is never sent for the user. */
    draft?: Draft | null;
}) {
    const t = useTranslations("chat.composer");
    const resetTime = useResetTime();
    const limit = quota?.limit ?? null;
    const remaining = quota?.remaining ?? null;
    const limited = limit !== null && remaining !== null;
    const exhausted = remaining === 0;
    const blocked = disabled || exhausted;
    const [text, setText] = useState("");
    const box = useRef<HTMLTextAreaElement>(null);
    const [shown, setShown] = useState(draft?.id ?? 0);
    if (draft && draft.id !== shown) {
        setShown(draft.id);
        // An example never replaces what the user has typed.
        if (!text.trim()) setText(draft.text);
    }
    const draftId = draft?.id;
    useEffect(() => {
        const field = box.current;
        if (draftId === undefined || !field) return;
        field.focus();
        field.setSelectionRange(field.value.length, field.value.length);
    }, [draftId]);

    function send(event?: FormEvent) {
        event?.preventDefault();
        const trimmed = text.trim();
        if (!trimmed || blocked) return;
        setText("");
        onSend(trimmed);
    }

    function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
        if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
            event.preventDefault();
            send();
        }
    }

    return (
        <form
            onSubmit={send}
            className="border-t border-line bg-bg px-safe-4 pt-3 pb-safe-5 md:px-safe-6"
        >
            <div className="mx-auto flex max-w-read items-end gap-2 rounded-card border border-input bg-surface p-2 pl-4 focus-within:border-primary focus-within:ring-3 focus-within:ring-primary-soft">
                <Textarea
                    ref={box}
                    value={text}
                    onChange={(event) => setText(event.target.value)}
                    onKeyDown={onKeyDown}
                    aria-label={t("label")}
                    placeholder={exhausted ? t("placeholderExhausted") : t("placeholder")}
                    rows={1}
                    disabled={exhausted}
                    maxLength={4000}
                    className="max-h-44 min-h-11 flex-1 resize-none border-0 bg-transparent px-0 py-2.5 text-base focus-visible:outline-none"
                />
                <Button
                    type="submit"
                    size="lg"
                    className="min-h-12 text-base font-semibold"
                    disabled={blocked || !text.trim()}
                >
                    {t("send")}
                </Button>
            </div>
            {/* Always in the DOM: a live region added later is not announced by many screen readers. */}
            <p
                role="status"
                className={`mx-auto max-w-read text-sm text-ink-2 ${limited ? "mt-2" : ""}`}
            >
                {!limited
                    ? null
                    : exhausted
                      ? t("quotaExhausted", { time: resetTime(quota?.resets_at) })
                      : t("quota", { remaining, limit })}
            </p>
            <p className="mx-auto mt-1 max-w-read text-xs text-ink-2">{t("notice")}</p>
        </form>
    );
}
