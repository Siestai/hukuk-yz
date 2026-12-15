import { useTranslations } from "next-intl";

import { useDates } from "@/lib/use-dates";
import type { WaitlistEntry } from "@/lib/waitlist";

/** How an entry reads on screen; the table and the cards format through this. */
export function useWaitlistFormat() {
    const t = useTranslations("waitlist");
    const { dateTime } = useDates();
    return {
        profession: (entry: WaitlistEntry) => t(`professions.${entry.profession}`),
        status: (status: WaitlistEntry["status"]) => t(`statuses.${status}`),
        createdAt: (entry: WaitlistEntry) => dateTime(entry.created_at),
    };
}
