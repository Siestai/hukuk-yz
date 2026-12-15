import { Card, CardContent } from "@hukuk/ui";
import Link from "next/link";
import { useTranslations } from "next-intl";

/** What a reviewer sees on the admin-only waitlist page; the API refuses them as well. */
export function WaitlistNoAccess() {
    const t = useTranslations("waitlist.noAccess");
    return (
        <Card role="alert">
            <CardContent className="grid justify-items-center gap-3 p-10 text-center">
                <h2 className="text-base font-semibold text-ink">{t("title")}</h2>
                <p className="text-sm text-ink-2">{t("text")}</p>
                <Link
                    href="/"
                    className="inline-flex items-center text-sm font-medium text-primary underline pointer-coarse:min-h-11"
                >
                    {t("home")}
                </Link>
            </CardContent>
        </Card>
    );
}
