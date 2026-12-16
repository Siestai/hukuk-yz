import { Button } from "@hukuk/ui";
import { useTranslations } from "next-intl";

import type { FeedbackItem } from "@/lib/feedback";

/** The button that opens and closes the detail of one row; the same in the table and the cards. */
export function FeedbackToggle({
    item,
    open,
    controls,
    onToggle,
}: {
    item: FeedbackItem;
    open: boolean;
    controls: string;
    onToggle: () => void;
}) {
    const t = useTranslations("feedback.row");
    const name = item.user_display_name;
    return (
        <Button
            type="button"
            variant="outline"
            size="sm"
            aria-expanded={open}
            aria-controls={open ? controls : undefined}
            aria-label={open ? t("close", { name }) : t("open", { name })}
            onClick={onToggle}
        >
            {open ? t("hide") : t("show")}
        </Button>
    );
}
