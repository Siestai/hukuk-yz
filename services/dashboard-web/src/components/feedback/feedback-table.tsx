import { Badge, Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@hukuk/ui";
import { Fragment } from "react";
import { useTranslations } from "next-intl";

import type { FeedbackItem } from "@/lib/feedback";
import { FeedbackDetail } from "./feedback-detail";
import { RATING_VARIANT, useFeedbackFormat } from "./feedback-format";
import { FeedbackToggle } from "./feedback-toggle";

const cell = "px-2";

/** The feedback from `xl`: a row is one feedback; an open row shows its detail below it. */
export function FeedbackTable({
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
    const columns = [t("date"), t("user"), t("rating"), t("kind"), t("comment"), t("details")];

    return (
        <Table aria-label={t("label")}>
            <caption className="sr-only">{t("label")}</caption>
            <TableHeader>
                <TableRow className="hover:bg-surface-2">
                    {columns.map((label) => (
                        <TableHead key={label} className={cell}>
                            {label}
                        </TableHead>
                    ))}
                </TableRow>
            </TableHeader>
            <TableBody>
                {items.map((item) => {
                    const open = openId === item.id;
                    const detailId = `table-detail-${item.id}`;
                    return (
                        <Fragment key={item.id}>
                            <TableRow>
                                <TableCell className={`${cell} whitespace-nowrap`}>
                                    {format.createdAt(item)}
                                </TableCell>
                                <TableCell className={`${cell} wrap-anywhere`}>
                                    <span className="block font-medium text-ink">
                                        {item.user_display_name}
                                    </span>
                                    <span className="block text-xs text-ink-2">
                                        {item.user_email}
                                    </span>
                                </TableCell>
                                <TableCell className={cell}>
                                    <Badge variant={RATING_VARIANT[item.rating ?? "none"]}>
                                        {format.rating(item)}
                                    </Badge>
                                </TableCell>
                                <TableCell className={cell}>{format.kind(item)}</TableCell>
                                <TableCell className={`${cell} wrap-anywhere`}>
                                    {format.preview(item)}
                                </TableCell>
                                <TableCell className={cell}>
                                    <FeedbackToggle
                                        item={item}
                                        open={open}
                                        controls={detailId}
                                        onToggle={() => onToggle(item.id)}
                                    />
                                </TableCell>
                            </TableRow>
                            {open ? (
                                <TableRow className="bg-surface-2 hover:bg-surface-2">
                                    <TableCell colSpan={columns.length} className="p-4">
                                        <FeedbackDetail item={item} id={detailId} />
                                    </TableCell>
                                </TableRow>
                            ) : null}
                        </Fragment>
                    );
                })}
            </TableBody>
        </Table>
    );
}
