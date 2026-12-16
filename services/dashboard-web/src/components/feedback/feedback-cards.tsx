import { Badge } from "@hukuk/ui";
import { useTranslations } from "next-intl";

import type { FeedbackItem } from "@/lib/feedback";
import { FeedbackDetail } from "./feedback-detail";
import { RATING_VARIANT, useFeedbackFormat } from "./feedback-format";
import { FeedbackToggle } from "./feedback-toggle";

/** The feedback below `xl`: the table's rows as cards, fed by the same formatting. */
export function FeedbackCards({
    items,
    openId,
    onToggle,
}: {
    items: FeedbackItem[];
    openId: string | undefined;
    onToggle: (id: string) => void;
}) {
    const t = useTranslations("feedback.table");
    const format = useFeedbackFormat();

    return (
        <ul aria-label={t("label")} className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {items.map((item) => {
                const open = openId === item.id;
                const detailId = `cards-detail-${item.id}`;
                return (
                    <li
                        key={item.id}
                        className="grid min-w-0 content-start gap-2 rounded-md border border-border bg-surface p-4 text-sm"
                    >
                        <div className="flex items-start justify-between gap-2">
                            <p className="font-medium text-ink wrap-anywhere">
                                {item.user_display_name}
                            </p>
                            <Badge variant={RATING_VARIANT[item.rating ?? "none"]}>
                                {format.rating(item)}
                            </Badge>
                        </div>
                        <p className="text-xs text-ink-2 wrap-anywhere">
                            {format.createdAt(item)} · {format.kind(item)}
                        </p>
                        <p className="text-ink wrap-anywhere">{format.preview(item)}</p>
                        {open ? (
                            <div className="border-t border-border pt-3">
                                <FeedbackDetail item={item} id={detailId} />
                            </div>
                        ) : null}
                        <div>
                            <FeedbackToggle
                                item={item}
                                open={open}
                                controls={detailId}
                                onToggle={() => onToggle(item.id)}
                            />
                        </div>
                    </li>
                );
            })}
        </ul>
    );
}
