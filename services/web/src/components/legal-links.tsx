import Link from "next/link";
import { useTranslations } from "next-intl";

import { cn } from "@hukuk/ui";

const LINK =
    "inline-flex min-h-11 items-center underline underline-offset-4 hover:text-ink focus-visible:outline-2 focus-visible:outline-primary rounded-sm";

/** Links to the two legal texts, in the same tab (the consent screen is a page to come back to). */
export function LegalLinks({ className }: { className?: string }) {
    const t = useTranslations("legal");
    return (
        <nav
            aria-label={t("navLabel")}
            className={cn("flex flex-wrap gap-x-4 text-sm text-ink-2", className)}
        >
            <Link href="/kullanim-sartlari" className={LINK}>
                {t("termsLink")}
            </Link>
            <Link href="/kvkk" className={LINK}>
                {t("privacyLink")}
            </Link>
        </nav>
    );
}
