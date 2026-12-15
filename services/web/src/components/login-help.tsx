import Link from "next/link";
import { useTranslations } from "next-intl";

import { cn } from "@hukuk/ui";

import { WAITLIST_ID } from "@/components/landing/landing-sections";

const LINK =
    "inline-flex min-h-11 items-center rounded-sm underline underline-offset-4 hover:text-ink focus-visible:outline-2 focus-visible:outline-primary";

/**
 * Under the login form: where to ask for an account and what to do about a forgotten password.
 * There is no reset flow (no e-mail infrastructure yet), so the second line is always shown and
 * names the support address only when one is configured.
 */
export function LoginHelp({
    supportEmail,
    className,
}: {
    supportEmail: string | null;
    className?: string;
}) {
    const t = useTranslations("login");
    return (
        <div className={cn("grid gap-1 text-sm text-ink-2", className)}>
            <p>
                {t.rich("noAccount", {
                    link: (chunks) => (
                        <Link href={`/tanitim#${WAITLIST_ID}`} className={LINK}>
                            {chunks}
                        </Link>
                    ),
                })}
            </p>
            <p>
                {supportEmail
                    ? t.rich("forgotWithEmail", {
                          email: supportEmail,
                          mail: (chunks) => (
                              <a href={`mailto:${encodeURI(supportEmail)}`} className={LINK}>
                                  {chunks}
                              </a>
                          ),
                      })
                    : t("forgotWithoutEmail")}
            </p>
        </div>
    );
}
