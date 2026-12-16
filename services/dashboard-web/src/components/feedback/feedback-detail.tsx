import { useTranslations } from "next-intl";

import { useCommon } from "@/lib/use-common";
import type { FeedbackItem } from "@/lib/feedback";

const text = "whitespace-pre-wrap wrap-anywhere text-ink";

/** What one feedback is about: the question, the answer, the point, and what the user wrote. */
export function FeedbackDetail({ item, id }: { item: FeedbackItem; id: string }) {
    const t = useTranslations("feedback");
    const { empty } = useCommon();
    const point =
        item.point_index === null
            ? t("detail.wholeAnswer")
            : t("detail.pointText", {
                  index: item.point_index + 1,
                  text: item.point_text ?? empty,
              });
    const rows = [
        [t("detail.question"), item.question_text || empty],
        [t("detail.answer"), item.answer_headline || empty],
        [t("detail.point"), point],
        [t("detail.comment"), item.comment || empty],
        [t("detail.correction"), item.correction || empty],
    ] as const;

    return (
        <section id={id} aria-label={t("detail.label")} className="grid gap-3 text-sm">
            <dl className="grid grid-cols-1 gap-3">
                {rows.map(([label, value]) => (
                    <div key={label} className="grid gap-0.5">
                        <dt className="text-xs font-medium text-ink-2">{label}</dt>
                        <dd className={text}>{value}</dd>
                    </div>
                ))}
            </dl>
            <p className="text-xs text-ink-2 wrap-anywhere">
                {t("detail.meta", {
                    mode: t(`modes.${item.mode}`),
                    model: item.model ?? t("detail.unknownModel"),
                })}
            </p>
        </section>
    );
}
