import { createServerApi } from "@hukuk/web-core/api/server";
import { settle } from "@hukuk/web-core/api/settle";
import type { Metadata } from "next";
import Link from "next/link";
import { getTranslations } from "next-intl/server";

import { InviteForm } from "@/components/invite-form";
import { Wordmark } from "@/components/wordmark";

export const dynamic = "force-dynamic";

// The link is a credential: no search engine indexes it and no outgoing link carries it as referrer.
export async function generateMetadata(): Promise<Metadata> {
    const t = await getTranslations("invite");
    return { title: t("title"), robots: { index: false, follow: false }, referrer: "no-referrer" };
}

export default async function InvitePage({ params }: { params: Promise<{ token: string }> }) {
    const { token } = await params;
    const [t, errors, api] = await Promise.all([
        getTranslations("invite"),
        getTranslations("errors"),
        createServerApi(),
    ]);
    // Whatever is wrong with the link (unknown, expired, used, revoked) shows the one message.
    const invite = await settle(
        api.GET("/auth/invite/{token}", { params: { path: { token } } }),
        "GET /auth/invite/{token}",
    );

    return (
        <main className="flex min-h-screen items-center justify-center p-6">
            <div className="w-full max-w-sm">
                <Wordmark className="mb-8" />
                {invite.error ? (
                    <div className="grid gap-4">
                        <h1 className="text-2xl font-medium tracking-tight text-ink">
                            {t("invalidTitle")}
                        </h1>
                        <p role="alert" className="text-base text-ink-2">
                            {errors("invite_invalid")}
                        </p>
                        <Link
                            href="/giris"
                            className="inline-flex min-h-11 items-center underline underline-offset-4 focus-visible:outline-2 focus-visible:outline-primary"
                        >
                            {t("toLogin")}
                        </Link>
                    </div>
                ) : (
                    <>
                        <h1 className="text-2xl font-medium tracking-tight text-ink">
                            {t("title")}
                        </h1>
                        <p className="mb-6 mt-2 text-sm text-ink-2">{t("intro")}</p>
                        <InviteForm
                            token={token}
                            email={invite.data.email}
                            displayName={invite.data.display_name}
                        />
                    </>
                )}
            </div>
        </main>
    );
}
