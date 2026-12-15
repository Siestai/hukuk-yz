import { Button, buttonVariants, cn } from "@hukuk/ui";
import Link from "next/link";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { LegalLinks } from "@/components/legal-links";
import { Wordmark } from "@/components/wordmark";

/** The keys of a section's cards under `landing.<section>.items`, in the order they are shown. */
const DIFFERENT = ["sources", "date", "calc"] as const;
const STEPS = ["write", "ask", "read"] as const;
const TRUST = ["opinion", "personalData", "data"] as const;
const FAQ = ["price", "who", "opinion", "scope", "data"] as const;
const SAMPLE_POINTS = ["rule", "case", "minimum"] as const;

export const WAITLIST_ID = "bekleme-listesi";

const SECTION =
    "mx-auto grid w-full max-w-5xl grid-cols-1 gap-6 px-safe-4 py-10 md:px-safe-6 md:py-14";
const H2 = "text-2xl font-semibold tracking-tight text-ink md:text-3xl";

/** The top bar: the mark, and the way into the chat (a signed-in visitor) or the login page. */
export function LandingHeader({ signedIn }: { signedIn: boolean }) {
    const t = useTranslations("landing.header");
    return (
        <header className="mx-auto flex w-full max-w-5xl items-center justify-between gap-4 px-safe-4 py-4 md:px-safe-6">
            <Link
                href="/tanitim"
                className="min-w-0 rounded-md focus-visible:outline-2 focus-visible:outline-primary"
            >
                <Wordmark />
            </Link>
            <Link
                href={signedIn ? "/" : "/giris"}
                className={cn(buttonVariants({ variant: "outline" }), "shrink-0")}
            >
                {signedIn ? t("backToChat") : t("signIn")}
            </Link>
        </header>
    );
}

export function Hero() {
    const t = useTranslations("landing.hero");
    return (
        <section aria-labelledby="hero-title" className={cn(SECTION, "pt-6 md:pt-12")}>
            <p className="text-sm font-medium uppercase tracking-wide text-primary">
                {t("eyebrow")}
            </p>
            <h1
                id="hero-title"
                className="max-w-3xl text-3xl font-semibold tracking-tight text-ink md:text-5xl md:leading-tight"
            >
                {t("title")}
            </h1>
            <p className="max-w-2xl text-lg leading-relaxed text-ink-2">{t("lead")}</p>
            <div className="grid justify-items-start gap-3">
                <Button asChild size="lg">
                    <a href={`#${WAITLIST_ID}`}>{t("cta")}</a>
                </Button>
                <p className="text-sm text-ink-2">{t("note")}</p>
            </div>
        </section>
    );
}

function CardGrid({
    section,
    keys,
    numbered = false,
}: {
    section: "different" | "steps" | "trust";
    keys: readonly string[];
    numbered?: boolean;
}) {
    const t = useTranslations(`landing.${section}.items`);
    return (
        <ol className="grid grid-cols-1 gap-4 md:grid-cols-3">
            {keys.map((key, index) => (
                <li
                    key={key}
                    className="grid content-start gap-2 rounded-card border border-line bg-surface p-5"
                >
                    {numbered ? (
                        <span
                            aria-hidden="true"
                            className="flex size-8 items-center justify-center rounded-md bg-primary-soft text-sm font-semibold text-primary"
                        >
                            {index + 1}
                        </span>
                    ) : null}
                    <h3 className="text-base font-semibold text-ink">{t(`${key}.title`)}</h3>
                    <p className="text-base leading-relaxed text-ink-2 wrap-anywhere">
                        {t(`${key}.text`)}
                    </p>
                </li>
            ))}
        </ol>
    );
}

export function Different() {
    const t = useTranslations("landing.different");
    return (
        <section aria-labelledby="different-title" className={SECTION}>
            <h2 id="different-title" className={H2}>
                {t("title")}
            </h2>
            <CardGrid section="different" keys={DIFFERENT} />
        </section>
    );
}

export function Steps() {
    const t = useTranslations("landing.steps");
    return (
        <section aria-labelledby="steps-title" className={SECTION}>
            <h2 id="steps-title" className={H2}>
                {t("title")}
            </h2>
            <CardGrid section="steps" keys={STEPS} numbered />
        </section>
    );
}

/** A static card, not a chat output: it says so, and its source is the real article. */
export function SampleAnswer() {
    const t = useTranslations("landing.sample");
    return (
        <section aria-labelledby="sample-title" className={SECTION}>
            <h2 id="sample-title" className={H2}>
                {t("title")}
            </h2>
            <figure className="grid max-w-3xl gap-4 rounded-card border border-line bg-surface p-5 md:p-6">
                <figcaption className="grid gap-2">
                    <span className="w-fit rounded-md bg-medium-soft px-2 py-1 text-xs font-semibold uppercase tracking-wide text-medium">
                        {t("label")}
                    </span>
                    <span className="text-sm text-ink-2">{t("note")}</span>
                </figcaption>
                <div className="grid gap-1 rounded-md bg-surface-2 p-4">
                    <p className="text-xs font-medium uppercase tracking-wide text-ink-2">
                        {t("questionLabel")}
                    </p>
                    <p className="text-base text-ink">{t("question")}</p>
                </div>
                <div className="grid gap-3">
                    <p className="text-lg font-semibold text-ink">{t("headline")}</p>
                    <ol className="grid list-decimal gap-2 pl-5 text-base leading-relaxed text-ink marker:text-ink-2">
                        {SAMPLE_POINTS.map((point) => (
                            <li key={point} className="wrap-anywhere">
                                {t(`points.${point}`)}
                            </li>
                        ))}
                    </ol>
                </div>
                <p className="grid gap-1 border-t border-line pt-3 text-sm text-ink-2">
                    <span className="text-xs font-medium uppercase tracking-wide">
                        {t("sourceLabel")}
                    </span>
                    <span className="font-medium text-ink">{t("source")}</span>
                </p>
            </figure>
        </section>
    );
}

export function Trust() {
    const t = useTranslations("landing.trust");
    return (
        <section aria-labelledby="trust-title" className={SECTION}>
            <h2 id="trust-title" className={H2}>
                {t("title")}
            </h2>
            <CardGrid section="trust" keys={TRUST} />
            <Link
                href="/kvkk"
                className="inline-flex min-h-11 w-fit items-center rounded-sm text-base font-medium text-primary underline underline-offset-4 focus-visible:outline-2 focus-visible:outline-primary"
            >
                {t("privacyLink")}
            </Link>
        </section>
    );
}

export function Faq() {
    const t = useTranslations("landing.faq");
    return (
        <section aria-labelledby="faq-title" className={SECTION}>
            <h2 id="faq-title" className={H2}>
                {t("title")}
            </h2>
            <div className="grid max-w-3xl gap-3">
                {FAQ.map((key) => (
                    <details key={key} className="group rounded-card border border-line bg-surface">
                        <summary className="flex min-h-11 cursor-pointer items-center justify-between gap-3 rounded-card px-4 py-3 text-base font-medium text-ink focus-visible:outline-2 focus-visible:outline-primary">
                            {t(`items.${key}.question`)}
                            <span
                                aria-hidden="true"
                                className="shrink-0 text-ink-2 transition group-open:rotate-45"
                            >
                                +
                            </span>
                        </summary>
                        <p className="px-4 pb-4 text-base leading-relaxed text-ink-2 wrap-anywhere">
                            {t(`items.${key}.answer`)}
                        </p>
                    </details>
                ))}
            </div>
        </section>
    );
}

/** The frame of the waitlist section; the form or the "soon" note goes inside. */
export function WaitlistFrame({ children }: { children: ReactNode }) {
    const t = useTranslations("landing.waitlist");
    return (
        <section
            id={WAITLIST_ID}
            aria-labelledby="waitlist-title"
            className={cn(SECTION, "scroll-mt-4")}
        >
            <div className="grid max-w-xl gap-4 rounded-card border border-line bg-surface p-5 md:p-6">
                <h2 id="waitlist-title" className={H2}>
                    {t("title")}
                </h2>
                <p className="text-base text-ink-2">{t("lead")}</p>
                {children}
            </div>
        </section>
    );
}

export function WaitlistClosed() {
    const t = useTranslations("landing.waitlist");
    return (
        <div className="grid gap-1 rounded-md bg-surface-2 p-4" role="status">
            <p className="text-base font-semibold text-ink">{t("closedTitle")}</p>
            <p className="text-base text-ink-2">{t("closedText")}</p>
        </div>
    );
}

/** The legal links, and the login link for a visitor (a signed-in user has the way back in the header). */
export function LandingFooter({ signedIn }: { signedIn: boolean }) {
    const t = useTranslations("landing.footer");
    return (
        <footer className="border-t border-line">
            <div className="mx-auto flex w-full max-w-5xl flex-wrap items-center justify-between gap-x-6 gap-y-2 px-safe-4 py-6 md:px-safe-6">
                <p className="text-sm text-ink-2">{t("beta")}</p>
                <div className="flex flex-wrap items-center gap-x-4">
                    <LegalLinks />
                    {signedIn ? null : (
                        <Link
                            href="/giris"
                            className="inline-flex min-h-11 items-center rounded-sm text-sm text-ink-2 underline underline-offset-4 hover:text-ink focus-visible:outline-2 focus-visible:outline-primary"
                        >
                            {t("signIn")}
                        </Link>
                    )}
                </div>
            </div>
        </footer>
    );
}
