import { useFormatter } from "next-intl";

/** The clock time of an ISO instant (the quota's `resets_at`) in Türkiye's time zone, e.g. `00:00`. */
export function useResetTime() {
    const format = useFormatter();
    return (value: unknown): string => {
        const date = typeof value === "string" ? new Date(value) : null;
        return date && !Number.isNaN(date.getTime())
            ? format.dateTime(date, { hour: "2-digit", minute: "2-digit", hourCycle: "h23" })
            : "00:00";
    };
}
