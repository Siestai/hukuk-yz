import { getMe } from "@hukuk/web-core/api/me";
import { redirect } from "next/navigation";
import { getTranslations } from "next-intl/server";

import { ConsentForm } from "@/components/consent-form";
import { Wordmark } from "@/components/wordmark";

export const dynamic = "force-dynamic";

export default async function ConsentPage() {
    const me = await getMe();
    if (!me.terms_required) redirect("/");
    const t = await getTranslations("consent");
    return (
        <main className="mx-auto grid max-w-read grid-cols-1 gap-6 px-safe-4 py-8 md:px-safe-6">
            <Wordmark />
            <div className="grid gap-2">
                <h1 className="text-2xl font-medium tracking-tight text-ink">{t("title")}</h1>
                <p className="text-base text-ink-2">{t("intro")}</p>
            </div>
            <section
                aria-labelledby="disclaimer"
                className="grid gap-2 rounded-card border border-line bg-surface p-4"
            >
                <h2 id="disclaimer" className="text-base font-semibold text-ink">
                    {t("disclaimerTitle")}
                </h2>
                <p className="text-base leading-relaxed text-ink">{t("disclaimer")}</p>
            </section>
            <ConsentForm version={me.terms_current_version} />
        </main>
    );
}
