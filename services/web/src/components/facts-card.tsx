"use client";

import { Button, Card, Input } from "@hukuk/ui";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import type { CaseFacts, Fact } from "@/lib/chat-types";
import { useDisplayValue } from "@/lib/use-display-value";

/** Facts the card shows at most: the ones the answer rests on, not the whole template. */
const MAX_FACTS = 4;

/**
 * "Sorudan aldıklarım": the facts the question gave, with their values (four at first, the rest behind "+N more"). A fact
 * whose value is not known stays out of the card. On the latest turn a value can be tapped and
 * corrected, and the correction goes out as a new message.
 */
export function FactsCard({
    facts,
    onCorrect,
}: {
    facts: CaseFacts;
    /** Absent: the card is read-only (an older turn). */
    onCorrect?: (message: string) => void;
}) {
    const t = useTranslations("chat.facts");
    const [editing, setEditing] = useState<string | null>(null);
    const display = useDisplayValue();
    const [showAll, setShowAll] = useState(false);
    const allKnown = facts.facts.filter((fact) => fact.status !== "unknown");
    const known = showAll ? allKnown : allKnown.slice(0, MAX_FACTS);
    const hidden = allKnown.length - known.length;

    function submit(event: FormEvent<HTMLFormElement>, fact: Fact) {
        event.preventDefault();
        const value = String(new FormData(event.currentTarget).get("value") ?? "").trim();
        if (!value) return;
        setEditing(null);
        onCorrect?.(t("correction", { label: fact.label, value }));
    }

    if (known.length === 0) return null;

    return (
        <Card className="animate-rise p-4">
            <h3 className="text-sm font-semibold text-ink-2">{t("title")}</h3>
            <dl className="mt-2 grid grid-cols-1 divide-y divide-line">
                {known.map((fact) => (
                    <div
                        key={fact.key}
                        className="grid grid-cols-1 gap-1 py-3 first:pt-0 last:pb-0"
                    >
                        <dt className="text-xs text-ink-3">{fact.label}</dt>
                        <dd className="min-w-0">
                            {editing === fact.key ? (
                                <form
                                    onSubmit={(event) => submit(event, fact)}
                                    className="flex flex-wrap items-center gap-2"
                                >
                                    <Input
                                        name="value"
                                        defaultValue={display(fact.value ?? "")}
                                        aria-label={t("editValue", { label: fact.label })}
                                        className="min-w-36 flex-1 bg-bg text-base"
                                        autoFocus
                                    />
                                    <Button type="submit" size="sm" className="font-semibold">
                                        {t("save")}
                                    </Button>
                                    <Button
                                        type="button"
                                        size="sm"
                                        variant="ghost"
                                        onClick={() => setEditing(null)}
                                    >
                                        {t("cancel")}
                                    </Button>
                                </form>
                            ) : (
                                <FactValue
                                    fact={fact}
                                    editLabel={t("editValue", { label: fact.label })}
                                    onEdit={onCorrect ? () => setEditing(fact.key) : undefined}
                                />
                            )}
                        </dd>
                    </div>
                ))}
            </dl>
            {hidden > 0 ? (
                <button
                    type="button"
                    onClick={() => setShowAll(true)}
                    aria-expanded={false}
                    className="mt-2 min-h-11 rounded-md text-sm text-ink-2 underline decoration-line-strong decoration-dotted underline-offset-4 focus-visible:outline-2 focus-visible:outline-ring"
                >
                    {t("more", { count: hidden })}
                </button>
            ) : null}
        </Card>
    );
}

function FactValue({
    fact,
    editLabel,
    onEdit,
}: {
    fact: Fact;
    editLabel: string;
    onEdit?: () => void;
}) {
    const display = useDisplayValue();
    const text = display(fact.value ?? "");
    if (!onEdit) return <span className="wrap-anywhere text-base text-ink">{text}</span>;
    return (
        <button
            type="button"
            onClick={onEdit}
            aria-label={`${editLabel}: ${text}`}
            className="wrap-anywhere min-h-11 rounded-md text-left text-base text-ink underline decoration-line-strong decoration-dotted underline-offset-4 focus-visible:outline-2 focus-visible:outline-ring"
        >
            {text}
        </button>
    );
}
