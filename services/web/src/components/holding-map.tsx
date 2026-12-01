"use client";

import {
    Badge,
    Card,
    cn,
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
} from "@hukuk/ui";
import { useTranslations } from "next-intl";

import type { CitationRef, HoldingRow } from "@/lib/chat-types";
import { useDisplayValue } from "@/lib/use-display-value";
import { CitationLink } from "./citation-link";

type Result = HoldingRow["result"];

const TONE: Record<Result, string> = {
    met: "text-high",
    not_met: "text-low",
    not_applicable: "text-ink-2",
    unknown: "text-medium",
};

function useRows(rows: HoldingRow[]) {
    const t = useTranslations("chat.holding");
    const display = useDisplayValue();
    return rows.map((row) => ({
        key: `${row.citation.source_id}/${row.condition}`,
        condition: row.condition,
        citation: row.citation,
        value: row.fact_value ? display(row.fact_value) : t("unknownValue"),
        symbol: t(`symbols.${row.result}`),
        label: t(`results.${row.result}`),
        tone: TONE[row.result],
        // Task 26d: a step to use the right, not a condition of it; other aspects need no label.
        procedure: row.aspect === "usul",
    }));
}

type Item = ReturnType<typeof useRows>[number];

/**
 * The condition, with a small "usul" label on a row of the procedure. Screen readers and the hover
 * title get the full meaning ("Usul adımı (hak kazanma koşulu değil)"), not the bare word.
 */
function Condition({ item }: { item: Item }) {
    const t = useTranslations("chat.holding");
    return (
        <p className="wrap-anywhere text-ink">
            {item.condition}
            {item.procedure ? (
                <>
                    {" "}
                    <Badge variant="outline" title={t("aspects.usulDescription")}>
                        <span aria-hidden="true">{t("aspects.usul")}</span>
                        <span className="sr-only">{t("aspects.usulDescription")}</span>
                    </Badge>
                </>
            ) : null}
        </p>
    );
}

/**
 * "Koşullar olaya uyuyor mu?": each condition of the norm with its source, the case's value and the
 * outcome. A table where the answer column is wide enough, one card per row below that (the
 * container, not the screen, decides: the source panel narrows it).
 *
 * `general` (the answer to a bilgi question, task 26b): "Kanundaki koşullar", the conditions and
 * their sources only; no case is judged, so there is no "Olayda" and no "Sonuç".
 *
 * A row of the procedure (`aspect` "usul", task 26d) carries a small "usul" label; a row stored
 * before the aspect (no `aspect`) renders as before.
 */
export function HoldingMap({
    rows,
    general = false,
    onOpenCitation,
}: {
    rows: HoldingRow[];
    general?: boolean;
    onOpenCitation: (citation: CitationRef) => void;
}) {
    const t = useTranslations("chat.holding");
    const items = useRows(rows);
    if (general) {
        return (
            <Card className="overflow-hidden">
                <h3 className="p-4 pb-3 font-serif text-lg font-medium text-ink">
                    {t("rulesTitle")}
                </h3>
                <ul className="grid grid-cols-1 divide-y divide-line border-t border-line">
                    {items.map((item) => (
                        <li key={item.key} className="grid gap-1 p-4">
                            <Condition item={item} />
                            <CitationLink citation={item.citation} onOpen={onOpenCitation} />
                        </li>
                    ))}
                </ul>
            </Card>
        );
    }
    return (
        <Card className="overflow-hidden">
            <h3 className="p-4 pb-3 font-serif text-lg font-medium text-ink">{t("title")}</h3>
            <div className="hidden @xl:block">
                <Table className="table-fixed">
                    <TableHeader>
                        <TableRow className="h-9">
                            <TableHead className="w-1/2">{t("condition")}</TableHead>
                            <TableHead>{t("inCase")}</TableHead>
                            <TableHead className="w-24">{t("result")}</TableHead>
                        </TableRow>
                    </TableHeader>
                    <TableBody>
                        {items.map((item) => (
                            <TableRow key={item.key} className="align-top">
                                <TableCell className="py-3 align-top whitespace-normal">
                                    <Condition item={item} />
                                    <CitationLink
                                        citation={item.citation}
                                        onOpen={onOpenCitation}
                                    />
                                </TableCell>
                                <TableCell className="py-3 align-top wrap-anywhere text-ink">
                                    {item.value}
                                </TableCell>
                                <TableCell
                                    className={cn("py-3 align-top font-semibold", item.tone)}
                                >
                                    <span aria-hidden="true">{item.symbol}</span>{" "}
                                    <span className="text-xs">{item.label}</span>
                                </TableCell>
                            </TableRow>
                        ))}
                    </TableBody>
                </Table>
            </div>
            <ul className="grid grid-cols-1 divide-y divide-line border-t border-line @xl:hidden">
                {items.map((item) => (
                    <li key={item.key} className="grid gap-1 p-4">
                        <Condition item={item} />
                        <CitationLink citation={item.citation} onOpen={onOpenCitation} />
                        <p className="flex items-baseline justify-between gap-3 text-sm">
                            <span className="wrap-anywhere text-ink-2">{item.value}</span>
                            <span className={cn("shrink-0 font-semibold", item.tone)}>
                                <span aria-hidden="true">{item.symbol}</span>{" "}
                                <span className="text-xs">{item.label}</span>
                            </span>
                        </p>
                    </li>
                ))}
            </ul>
        </Card>
    );
}
