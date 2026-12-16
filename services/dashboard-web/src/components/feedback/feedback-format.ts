import { useTranslations } from "next-intl";

import { type FeedbackItem, shortComment } from "@/lib/feedback";
import { useDates } from "@/lib/use-dates";

/** How a feedback row reads on screen; the table, the cards and the detail format through this. */
export function useFeedbackFormat() {
    const t = useTranslations("feedback");
    const { dateTime } = useDates();
    return {
        createdAt: (item: FeedbackItem) => dateTime(item.created_at),
        rating: (item: FeedbackItem) => t(`ratings.${item.rating ?? "none"}`),
        kind: (item: FeedbackItem) => (item.kind ? t(`kinds.${item.kind}`) : t("table.noKind")),
        preview: (item: FeedbackItem) =>
            item.comment.trim() ? shortComment(item.comment) : t("table.noComment"),
    };
}

export const RATING_VARIANT = { up: "high", down: "low", none: "outline" } as const;
