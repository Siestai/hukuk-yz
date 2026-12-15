import { SESSION_COOKIE } from "@hukuk/web-core/lib/upstream";
import { createServerApi } from "@hukuk/web-core/api/server";
import type { Metadata } from "next";
import { cookies } from "next/headers";
import { getTranslations } from "next-intl/server";

import {
    Different,
    Faq,
    Hero,
    LandingFooter,
    LandingHeader,
    SampleAnswer,
    Steps,
    Trust,
    WaitlistClosed,
    WaitlistFrame,
} from "@/components/landing/landing-sections";
import { WaitlistForm } from "@/components/landing/waitlist-form";
import { brandMetadata } from "@/lib/brand-metadata";

export const dynamic = "force-dynamic";

export async function generateMetadata(): Promise<Metadata> {
    const [brand, t] = await Promise.all([
        getTranslations("brand"),
        getTranslations("landing.meta"),
    ]);
    return brandMetadata({
        name: brand("name"),
        title: t("title"),
        description: t("description"),
    });
}

/** Whether the form is open and which text version it must send; closed when `app` cannot say. */
async function waitlistStatus(): Promise<{ open: boolean; consentVersion: string }> {
    try {
        const api = await createServerApi();
        const { data } = await api.GET("/waitlist/status");
        if (data?.open) return { open: true, consentVersion: data.consent_version };
    } catch {
        // The page stays up without the form.
    }
    return { open: false, consentVersion: "" };
}

export default async function LandingPage() {
    // The cookie's presence only, as the proxy does; a stale session meets /oturum-sonu in the chat.
    const signedIn = (await cookies()).has(SESSION_COOKIE);
    const waitlist = await waitlistStatus();
    return (
        <>
            <LandingHeader signedIn={signedIn} />
            <main>
                <Hero />
                <Different />
                <Steps />
                <SampleAnswer />
                <Trust />
                <Faq />
                <WaitlistFrame>
                    {waitlist.open ? (
                        <WaitlistForm consentVersion={waitlist.consentVersion} />
                    ) : (
                        <WaitlistClosed />
                    )}
                </WaitlistFrame>
            </main>
            <LandingFooter signedIn={signedIn} />
        </>
    );
}
