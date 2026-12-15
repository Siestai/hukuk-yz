import Link from "next/link";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { Wordmark } from "./wordmark";

/** The frame of the public text pages: reachable without a session, so no side column. */
export function LegalPage({ children }: { children: ReactNode }) {
    const t = useTranslations("legal");
    return (
        <main className="mx-auto grid max-w-read grid-cols-1 gap-8 px-safe-4 py-8 md:px-safe-6">
            <Link
                href="/"
                className="rounded-md focus-visible:outline-2 focus-visible:outline-primary"
            >
                <Wordmark />
            </Link>
            {children}
            <Link
                href="/"
                className="inline-flex min-h-11 items-center text-sm font-medium text-primary underline underline-offset-4"
            >
                {t("back")}
            </Link>
        </main>
    );
}
