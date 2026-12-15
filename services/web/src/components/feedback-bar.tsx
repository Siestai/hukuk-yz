"use client";

import { Button } from "@hukuk/ui";
import { createApiClient } from "@hukuk/web-core/api/client";
import { ApiFailure } from "@hukuk/web-core/api/unwrap";
import { useErrorMessage } from "@hukuk/web-core/hooks/use-error-message";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";

import { answerPlainText } from "@/lib/answer-text";
import { postFeedback } from "@/lib/chat-client";
import type { Answer } from "@/lib/chat-types";
import { signedInCode } from "@/lib/signed-in-code";
import { FeedbackDialog } from "./feedback-dialog";

/**
 * Under every answer: thumbs up and down, "Hata bildir", and copying the answer as plain text.
 * A turn that ended in an error (`answer` null) takes the same feedback, with nothing to copy.
 */
export function FeedbackBar({ turnId, answer }: { turnId: string; answer: Answer | null }) {
    const t = useTranslations("chat.feedback");
    const errorMessage = useErrorMessage();
    const api = useMemo(() => createApiClient(), []);
    const [dialog, setDialog] = useState<"down" | "report" | null>(null);
    // What has been sent: one rating per answer, then the buttons stay as they are.
    const [sent, setSent] = useState<"up" | "down" | "report" | null>(null);
    const [pending, setPending] = useState(false);
    const [copied, setCopied] = useState(false);
    const [error, setError] = useState<string | null>(null);

    useEffect(() => {
        if (!copied) return;
        const timer = setTimeout(() => setCopied(false), 2000);
        return () => clearTimeout(timer);
    }, [copied]);

    async function rateUp() {
        if (pending || sent) return;
        setError(null);
        setPending(true);
        try {
            await postFeedback(api, turnId, { rating: "up", comment: "", correction: "" });
            setSent("up");
        } catch (failure) {
            setError(
                errorMessage(
                    signedInCode(failure instanceof ApiFailure ? failure.code : undefined),
                ),
            );
        } finally {
            setPending(false);
        }
    }

    async function copy() {
        if (!answer) return;
        setError(null);
        try {
            await navigator.clipboard.writeText(
                answerPlainText(answer, {
                    basis: t("copyText.basis"),
                    conditional: t("copyText.conditional"),
                    general: t("copyText.general"),
                    missing: t("copyText.missing"),
                    variations: t("copyText.variations"),
                }),
            );
            setCopied(true);
        } catch {
            setError(t("copyFailed"));
        }
    }

    return (
        <div className="grid gap-2">
            <div role="group" aria-label={t("label")} className="flex flex-wrap items-center gap-2">
                <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    className="min-h-11 font-semibold"
                    aria-label={t("up")}
                    aria-pressed={sent === "up"}
                    disabled={pending || sent !== null}
                    onClick={rateUp}
                >
                    <span aria-hidden="true">{t("thumbUp")}</span>
                </Button>
                <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    className="min-h-11 font-semibold"
                    aria-label={t("down")}
                    aria-pressed={sent === "down"}
                    disabled={pending || sent !== null}
                    onClick={() => setDialog("down")}
                >
                    <span aria-hidden="true">{t("thumbDown")}</span>
                </Button>
                <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    className="min-h-11 font-semibold"
                    disabled={pending || sent !== null}
                    onClick={() => setDialog("report")}
                >
                    {t("report")}
                </Button>
                {answer ? (
                    <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        className="min-h-11 font-semibold"
                        onClick={copy}
                    >
                        {copied ? t("copied") : t("copy")}
                    </Button>
                ) : null}
            </div>
            <div role="status" className="text-sm text-ink-2">
                {sent ? t(`sent.${sent}`) : null}
            </div>
            <div role="alert">{error ? <p className="text-sm text-low">{error}</p> : null}</div>
            <FeedbackDialog
                open={dialog !== null}
                rating={dialog === "down" ? "down" : null}
                turnId={turnId}
                points={answer?.points ?? []}
                onClose={() => setDialog(null)}
                onSent={() => {
                    setSent(dialog === "down" ? "down" : "report");
                    setDialog(null);
                }}
            />
        </div>
    );
}
