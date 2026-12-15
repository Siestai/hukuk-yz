import { Badge } from "@hukuk/ui";
import { useTranslations } from "next-intl";

import type { WaitlistEntry } from "@/lib/waitlist";
import { useWaitlistFormat } from "./waitlist-format";
import { WaitlistStatusControl } from "./waitlist-status-control";

const VARIANT = { new: "default", invited: "high", declined: "outline" } as const;

/** The waitlist below `xl`: the table's rows as cards, fed by the same formatting. */
export function WaitlistCards({ items }: { items: WaitlistEntry[] }) {
    const t = useTranslations("waitlist.table");
    const format = useWaitlistFormat();

    return (
        <ul aria-label={t("label")} className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {items.map((entry) => (
                <li
                    key={entry.id}
                    className="grid gap-2 rounded-md border border-border bg-surface p-4 text-sm"
                >
                    <div className="flex items-start justify-between gap-2">
                        <p className="font-medium text-ink wrap-anywhere">{entry.full_name}</p>
                        <Badge variant={VARIANT[entry.status]}>{format.status(entry.status)}</Badge>
                    </div>
                    <p className="text-ink-2 wrap-anywhere">{entry.email}</p>
                    <p className="text-xs text-ink-2 wrap-anywhere">
                        {format.profession(entry)} · {entry.city} · {format.createdAt(entry)}
                    </p>
                    <WaitlistStatusControl entry={entry} />
                </li>
            ))}
        </ul>
    );
}
