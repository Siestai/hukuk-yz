import type { Settled } from "@hukuk/web-core/api/settle";
import { useFormatter, useTranslations } from "next-intl";

import { FEEDBACK_KINDS, type FeedbackSummary } from "@/lib/feedback";

function Figure({ label, value }: { label: string; value: number }) {
    const format = useFormatter();
    return (
        <div className="grid gap-0.5 rounded-md border border-border bg-surface p-3">
            <dt className="text-xs text-ink-2">{label}</dt>
            <dd className="font-mono text-xl font-semibold text-ink">
                {format.number(value, "integer")}
            </dd>
        </div>
    );
}

/** The counts of what the filters select: the totals by rating, then by kind. */
export function FeedbackSummaryView({ summary }: { summary: FeedbackSummary }) {
    const t = useTranslations("feedback");
    const byKind = new Map(summary.kinds.map((k) => [k.kind, k.count]));
    return (
        <section aria-label={t("summary.label")} className="grid grid-cols-1 gap-3">
            <dl className="grid grid-cols-2 gap-3 md:grid-cols-4">
                <Figure label={t("summary.total")} value={summary.total} />
                <Figure label={t("summary.up")} value={summary.up} />
                <Figure label={t("summary.down")} value={summary.down} />
                <Figure label={t("summary.unrated")} value={summary.unrated} />
            </dl>
            <div className="grid gap-2">
                <h2 className="text-xs font-medium text-ink-2">{t("summary.kinds")}</h2>
                <dl className="grid grid-cols-2 gap-3 md:grid-cols-5">
                    {FEEDBACK_KINDS.map((kind) => (
                        <Figure
                            key={kind}
                            label={t(`kinds.${kind}`)}
                            value={byKind.get(kind) ?? 0}
                        />
                    ))}
                </dl>
            </div>
        </section>
    );
}

/** The summary once it has arrived; an error is left to the list below, which shows it. */
export async function FeedbackSummaryResult({
    summary,
}: {
    summary: Promise<Settled<FeedbackSummary>>;
}) {
    const result = await summary;
    return result.error ? null : <FeedbackSummaryView summary={result.data} />;
}
