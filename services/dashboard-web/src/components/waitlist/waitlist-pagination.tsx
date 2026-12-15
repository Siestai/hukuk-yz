import Link from "next/link";
import { useTranslations } from "next-intl";

import { WAITLIST_PAGE_SIZE, waitlistListHref } from "@/lib/waitlist";

const linkClass =
    "inline-flex items-center text-sm font-medium text-primary underline pointer-coarse:min-h-11";

/** Previous / next page of the waitlist; paged by offset, so the total is known. */
export function WaitlistPagination({ page, total }: { page: number; total: number }) {
    const t = useTranslations("waitlist.pagination");
    const pageCount = Math.max(1, Math.ceil(total / WAITLIST_PAGE_SIZE));
    if (pageCount === 1) return null;
    return (
        <nav aria-label={t("label")} className="mt-4 flex items-center justify-between gap-4">
            {page > 1 ? (
                <Link href={waitlistListHref(page - 1)} className={linkClass}>
                    {t("previous")}
                </Link>
            ) : (
                <span />
            )}
            <p className="font-mono text-xs text-ink-2">
                {t("pageOf", { page, count: pageCount })}
            </p>
            {page < pageCount ? (
                <Link href={waitlistListHref(page + 1)} className={linkClass}>
                    {t("next")}
                </Link>
            ) : (
                <span />
            )}
        </nav>
    );
}
