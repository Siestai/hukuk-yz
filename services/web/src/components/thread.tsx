"use client";

import { useErrorMessage } from "@hukuk/web-core/hooks/use-error-message";
import { Button } from "@hukuk/ui";
import { useTranslations } from "next-intl";
import { useEffect, useRef } from "react";

import { showsCase, type LiveTurn } from "@/lib/chat-state";
import type { ChatMode, CitationRef, Reply, Turn } from "@/lib/chat-types";
import { signedInCode } from "@/lib/signed-in-code";
import type { Failure } from "@/lib/use-chat-session";
import { AnswerView, SourceGapNote } from "./answer-view";
import { FactsCard } from "./facts-card";
import { FeedbackBar } from "./feedback-bar";
import { HarbourMark } from "./harbour-mark";
import { QuestionCard } from "./question-card";
import { UserBubble } from "./user-bubble";

type Props = {
    turns: Turn[];
    live: LiveTurn | null;
    /** What a broken stream had delivered before it failed. */
    partial: LiveTurn | null;
    failure: Failure | null;
    mode: ChatMode;
    onSend: (reply: Reply) => void;
    onRetry: () => void;
    /** `asOf`: the law date of the answer the citation belongs to; absent: today. */
    onOpenCitation: (citation: CitationRef, asOf?: string) => void;
};

/** The questions the user was asked last: the clarification of the turn before `index`. */
function openQuestions(turns: Turn[], index: number) {
    return turns[index - 1]?.clarification?.questions ?? [];
}

/** True when the last turn asks something that has no reply yet. */
export function hasOpenQuestions(turns: Turn[], live: LiveTurn | null): boolean {
    return live === null && Boolean(turns.at(-1)?.clarification);
}

export function Thread({
    turns,
    live,
    partial,
    failure,
    mode,
    onSend,
    onRetry,
    onOpenCitation,
}: Props) {
    const t = useTranslations("chat");
    const errorMessage = useErrorMessage();
    const last = useRef<HTMLDivElement>(null);
    const busy = live !== null;

    // A new turn starts at the top of the screen: an answer is read from its first line.
    useEffect(() => {
        last.current?.scrollIntoView?.({ block: "start" });
    }, [turns.length]);

    return (
        <>
            {turns.map((turn, index) => {
                const latest = index === turns.length - 1;
                const correct =
                    latest && !busy ? (message: string) => onSend({ text: message }) : undefined;
                return (
                    <div key={turn.id} ref={latest ? last : undefined} className="grid gap-4">
                        {turn.role === "user" ? (
                            <UserBubble turn={turn} questions={openQuestions(turns, index)} />
                        ) : (
                            <>
                                {turn.facts && !turn.answer && showsCase(turn.question_type) ? (
                                    <FactsCard facts={turn.facts} onCorrect={correct} />
                                ) : null}
                                {turn.clarification && latest && !busy ? (
                                    <QuestionCard
                                        key={turn.id}
                                        clarification={turn.clarification}
                                        busy={busy}
                                        onReply={onSend}
                                        onOpenCitation={(citation) =>
                                            onOpenCitation(
                                                citation,
                                                turn.facts?.event_date ?? undefined,
                                            )
                                        }
                                    />
                                ) : null}
                                {turn.answer ? (
                                    <>
                                        <AnswerView
                                            answer={turn.answer}
                                            mode={mode}
                                            facts={turn.facts ?? null}
                                            domain={turn.domain ?? null}
                                            onCorrect={correct}
                                            onOpenCitation={(citation) =>
                                                onOpenCitation(
                                                    citation,
                                                    turn.answer?.applied_law_date,
                                                )
                                            }
                                        />
                                        <FeedbackBar turnId={turn.id} answer={turn.answer} />
                                    </>
                                ) : null}
                                {turn.error ? (
                                    <>
                                        <div className="grid gap-2 rounded-card bg-low-soft px-4 py-3 text-sm text-low">
                                            <p>
                                                {errorMessage(
                                                    signedInCode(turn.error.code),
                                                    turn.error.params ?? {},
                                                )}
                                            </p>
                                            {turn.error.source_gap ? (
                                                <SourceGapNote gap={turn.error.source_gap} />
                                            ) : null}
                                        </div>
                                        <FeedbackBar turnId={turn.id} answer={null} />
                                    </>
                                ) : null}
                            </>
                        )}
                    </div>
                );
            })}
            {live ? (
                <div className="grid gap-4">
                    {live.facts && showsCase(live.questionType) ? (
                        <FactsCard facts={live.facts} />
                    ) : null}
                    <div className="flex items-center gap-3 rounded-card border border-line bg-surface p-4">
                        <HarbourMark busy className="size-8 shrink-0" />
                        <p role="status" className="text-sm text-ink">
                            {live.label ? t("step", { label: live.label }) : null}
                        </p>
                    </div>
                </div>
            ) : null}
            {partial?.facts && showsCase(partial.questionType) ? (
                <FactsCard facts={partial.facts} />
            ) : null}
            {partial?.clarification ? (
                <QuestionCard
                    clarification={partial.clarification}
                    busy={busy}
                    onReply={onSend}
                    onOpenCitation={(citation) =>
                        onOpenCitation(citation, partial.facts?.event_date ?? undefined)
                    }
                />
            ) : null}
            <div role="alert">
                {failure ? (
                    <div className="grid justify-items-start gap-2 rounded-card bg-low-soft px-4 py-3 text-sm text-low">
                        <p>
                            {failure.code === "upstream_unavailable"
                                ? t("stream.connectionLost")
                                : null}{" "}
                            {errorMessage(signedInCode(failure.code), failure.params)}
                        </p>
                        {failure.restart ? <p>{t("stream.restartExplanation")}</p> : null}
                        {failure.retryable !== false ? (
                            <Button
                                type="button"
                                variant="outline"
                                size="sm"
                                className="min-h-11 font-semibold"
                                onClick={onRetry}
                            >
                                {t(failure.restart ? "stream.restart" : "stream.retry")}
                            </Button>
                        ) : null}
                    </div>
                ) : null}
            </div>
        </>
    );
}
