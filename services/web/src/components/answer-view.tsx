"use client";

import { useId } from "react";
import { useFormatter, useTranslations } from "next-intl";

import type {
    Answer,
    CaseFacts,
    ChatMode,
    CitationRef,
    LawDomain,
    SourceGap,
} from "@/lib/chat-types";
import { useDisplayValue } from "@/lib/use-display-value";
import { CalculationBox } from "./calculation-box";
import { CitationList } from "./citation-list";
import { FactsCard } from "./facts-card";

/** Known facts shown from the answer's own chips when the case is not at hand. */
const MAX_CHIPS = 4;

/**
 * One `Answer` in the mode the user picked (task 29a). Two layouts, by the question's type:
 * `bilgi` (the rule): headline, numbered points with their sources; `olay` (a case): headline,
 * the facts the question gave, the points, and what changes the result. The mode only changes
 * what is shown: short keeps the first points, detailed all of them plus the reasoning.
 */
export function AnswerView({
    answer,
    mode,
    facts,
    domain = null,
    onOpenCitation,
    onCorrect,
}: {
    answer: Answer;
    mode: ChatMode;
    /** The case the answer rests on, for the facts card; absent: the answer's own chips. */
    facts: CaseFacts | null;
    /** The field of law the question was classified into, for the trace line. */
    domain?: LawDomain | null;
    onOpenCitation: (citation: CitationRef) => void;
    onCorrect?: (message: string) => void;
}) {
    const t = useTranslations("chat.answer");
    const format = useFormatter();
    const assumptionsId = useId();
    const differencesId = useId();
    // Keyed on the type, not the status: the md. 25 gap answer to a bilgi question is `conditional`.
    const general = answer.question_type === "bilgi";
    const detailed = mode !== "short";
    const points = detailed ? answer.points : answer.points.slice(0, answer.short_point_count);
    const reads = [
        answer.read_sources.statute_articles > 0 &&
            t("readsStatutes", { count: answer.read_sources.statute_articles }),
        answer.read_sources.regulations > 0 &&
            t("readsRegulations", { count: answer.read_sources.regulations }),
        answer.read_sources.admin_acts > 0 &&
            t("readsAdminActs", { count: answer.read_sources.admin_acts }),
        answer.read_sources.general_letters > 0 &&
            t("readsGeneralLetters", { count: answer.read_sources.general_letters }),
        answer.read_sources.decisions > 0 &&
            t("readsDecisions", { count: answer.read_sources.decisions }),
    ].filter(Boolean);
    const readCount =
        answer.read_sources.statute_articles +
        answer.read_sources.regulations +
        answer.read_sources.admin_acts +
        answer.read_sources.general_letters +
        answer.read_sources.decisions;
    const trace = [domain ? t(`domain.${domain}`) : null, t("readCount", { count: readCount })]
        .filter((part) => part !== null)
        .join(" · ");
    const chips = answer.fact_chips.filter((chip) => chip.status !== "unknown").slice(0, MAX_CHIPS);
    // The API bounds the branches (`missing_info` has at most two, task 29b-2): shown as they come.
    const changes = general
        ? detailed
            ? answer.missing_info
            : []
        : answer.status === "definite"
          ? []
          : answer.missing_info;
    // The critical unknown facts beyond the branches: one line, none hidden.
    const furtherUnknowns = changes.length > 0 ? (answer.further_unknowns ?? []) : [];
    // An answer stored before task 29b-2 has neither field. The assumptions show in both modes: a
    // certain answer never hides what it takes for granted. "Önemli farklar" is detailed only.
    const assumptions = answer.assumptions ?? [];
    const differences = detailed && general ? (answer.differences ?? []) : [];
    const reasoning = detailed ? answer.holding_map.reasoning_summary : "";

    return (
        <article className="@container grid min-w-0 animate-rise gap-5 overflow-hidden rounded-card border border-border bg-surface p-4 sm:p-6">
            <header className="grid gap-1">
                {readCount > 0 ? (
                    <details className="group text-xs text-ink-3">
                        <summary className="flex min-h-11 cursor-pointer list-none items-center gap-1 rounded-md focus-visible:outline-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden">
                            {trace}
                            <svg
                                aria-hidden="true"
                                viewBox="0 0 24 24"
                                fill="none"
                                stroke="currentColor"
                                strokeWidth={2}
                                strokeLinecap="round"
                                className="size-3 transition-transform group-open:rotate-90"
                            >
                                <path d="M9 6l6 6-6 6" />
                            </svg>
                        </summary>
                        <div className="grid gap-1 pb-2">
                            <p className="text-ink-2">{reads.join(", ")}</p>
                            <CitationList
                                citations={answer.read_sources.items}
                                onOpen={onOpenCitation}
                            />
                        </div>
                    </details>
                ) : null}
                {!general && answer.status === "conditional" ? (
                    <p className="inline-flex items-center gap-2 text-xs font-medium text-medium">
                        <span aria-hidden="true" className="size-1.5 rounded-sm bg-current" />
                        {t("conditionalWord")}
                    </p>
                ) : null}
            </header>
            <h3 className="wrap-anywhere text-lg leading-snug font-semibold tracking-tight text-pretty text-ink sm:text-xl">
                {answer.headline}
            </h3>
            {!general && detailed && answer.status_note ? (
                <p className="-mt-2 text-sm leading-relaxed text-ink-2">{answer.status_note}</p>
            ) : null}
            {general ? null : facts ? (
                <FactsCard facts={facts} onCorrect={onCorrect} />
            ) : chips.length > 0 ? (
                <ul className="flex flex-wrap gap-2">
                    {chips.map((chip) => (
                        <li
                            key={chip.fact_key}
                            className="rounded-md bg-sunken px-3 py-1 text-sm text-ink-2"
                        >
                            {chip.label}
                        </li>
                    ))}
                </ul>
            ) : null}
            {answer.source_gap ? (
                <div className="border-t border-line pt-4">
                    <SourceGapNote gap={answer.source_gap} />
                </div>
            ) : null}
            <ol className="grid">
                {points.map((point, index) => (
                    <li
                        key={index}
                        className="flex animate-rise gap-3 border-t border-line py-4 first:pb-4"
                    >
                        <span
                            aria-hidden="true"
                            className="w-6 shrink-0 text-base leading-relaxed text-ink-3 tabular-nums"
                        >
                            {index + 1}
                        </span>
                        <div className="min-w-0">
                            <p className="wrap-anywhere mb-1 text-base leading-relaxed text-ink">
                                {point.text}
                            </p>
                            <CitationList citations={point.citations} onOpen={onOpenCitation} />
                        </div>
                    </li>
                ))}
            </ol>
            {answer.calculations.map((calculation, index) => (
                <CalculationBox key={index} calculation={calculation} />
            ))}
            {assumptions.length > 0 ? (
                <section
                    aria-labelledby={assumptionsId}
                    className="grid gap-1 border-t border-line pt-4"
                >
                    <h4 id={assumptionsId} className="text-sm font-semibold text-ink-2">
                        {t("assumptions")}
                    </h4>
                    <ul className="grid gap-1 text-sm leading-relaxed text-ink-2">
                        {assumptions.map((assumption) => (
                            <li key={assumption.key} className="wrap-anywhere">
                                {t("assumption", { text: assumption.text })}
                            </li>
                        ))}
                    </ul>
                </section>
            ) : null}
            {differences.length > 0 ? (
                <section
                    aria-labelledby={differencesId}
                    className="grid gap-3 border-t border-line pt-4"
                >
                    <h4 id={differencesId} className="text-sm font-semibold text-ink-2">
                        {t("differences")}
                    </h4>
                    <ul className="grid gap-3">
                        {differences.map((difference, index) => (
                            <li key={index} className="text-base leading-relaxed text-ink">
                                <p className="wrap-anywhere">{difference.text}</p>
                                <CitationList
                                    citations={difference.citations}
                                    onOpen={onOpenCitation}
                                />
                            </li>
                        ))}
                    </ul>
                </section>
            ) : null}
            {changes.length > 0 ? (
                <section className="grid gap-3 border-t border-line pt-4">
                    <h4 className="text-sm font-semibold text-ink-2">
                        {t(general ? "variations" : "changes")}
                    </h4>
                    <ul className="grid gap-3">
                        {changes.map((info, index) => (
                            <li key={index} className="text-base leading-relaxed text-ink">
                                <p className="wrap-anywhere">
                                    {info.condition}
                                    {": "}
                                    {info.result}
                                </p>
                                <CitationList citations={info.citations} onOpen={onOpenCitation} />
                            </li>
                        ))}
                    </ul>
                    {furtherUnknowns.length > 0 ? (
                        <p className="wrap-anywhere text-sm leading-relaxed text-ink-2">
                            {t("furtherUnknowns", { labels: format.list(furtherUnknowns) })}
                        </p>
                    ) : null}
                </section>
            ) : null}
            {reasoning ? (
                <section className="grid gap-2 border-t border-line pt-4">
                    <h4 className="text-sm font-semibold text-ink-2">{t("reasoning")}</h4>
                    <p className="wrap-anywhere text-base leading-relaxed text-ink">{reasoning}</p>
                    <CitationList
                        citations={answer.holding_map.citations}
                        onOpen={onOpenCitation}
                    />
                </section>
            ) : null}
            <footer className="border-t border-line pt-4 text-xs text-ink-3">
                <p>
                    {answer.applied_law_text} · {answer.disclaimer}
                </p>
            </footer>
        </article>
    );
}

/**
 * "Kaynak yetersiz": what a fallback lacked, one line each: the topic, the sources that could not
 * be read and why, what the user told, and the next step (the design comes later).
 */
export function SourceGapNote({ gap }: { gap: SourceGap }) {
    const t = useTranslations("chat.gap");
    const format = useFormatter();
    const display = useDisplayValue();
    const sources = gap.missing_sources.map((source) =>
        t("source", { ref: source.ref, reason: t(`reasons.${source.reason}`) }),
    );
    const facts = gap.given_facts.map((fact) =>
        t("fact", { label: fact.label, value: display(fact.value ?? "") }),
    );
    const lines = [
        t("topic", { topic: gap.topic }),
        sources.length > 0 ? t("missing", { sources: format.list(sources) }) : null,
        facts.length > 0 ? t("given", { facts: format.list(facts) }) : null,
        gap.next_step,
    ].filter((line) => line !== null);
    return (
        <ul aria-label={t("label")} className="grid gap-1 text-sm text-ink-2">
            {lines.map((line, index) => (
                <li key={index} className="wrap-anywhere">
                    {line}
                </li>
            ))}
        </ul>
    );
}
