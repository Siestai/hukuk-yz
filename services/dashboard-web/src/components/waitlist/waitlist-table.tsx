import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@hukuk/ui";
import { useTranslations } from "next-intl";

import type { WaitlistEntry } from "@/lib/waitlist";
import { useWaitlistFormat } from "./waitlist-format";
import { WaitlistStatusControl } from "./waitlist-status-control";

const cell = "px-2";

/** The waitlist from `xl`: a row is one request; the status is changed in the row. */
export function WaitlistTable({ items }: { items: WaitlistEntry[] }) {
    const t = useTranslations("waitlist.table");
    const format = useWaitlistFormat();
    const columns = [t("name"), t("email"), t("profession"), t("city"), t("date"), t("status")];

    return (
        <Table aria-label={t("label")}>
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
                {items.map((entry) => (
                    <TableRow key={entry.id}>
                        <TableCell className={`${cell} font-medium text-ink wrap-anywhere`}>
                            {entry.full_name}
                        </TableCell>
                        <TableCell className={`${cell} wrap-anywhere`}>{entry.email}</TableCell>
                        <TableCell className={cell}>{format.profession(entry)}</TableCell>
                        <TableCell className={`${cell} wrap-anywhere`}>{entry.city}</TableCell>
                        <TableCell className={`${cell} whitespace-nowrap`}>
                            {format.createdAt(entry)}
                        </TableCell>
                        <TableCell className={`${cell} w-44`}>
                            <WaitlistStatusControl entry={entry} />
                        </TableCell>
                    </TableRow>
                ))}
            </TableBody>
        </Table>
    );
}
