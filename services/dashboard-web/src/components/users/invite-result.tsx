"use client";

import { Badge } from "@hukuk/ui";
import { useTranslations } from "next-intl";

import { allLinksText, type InviteResponse } from "@/lib/users";
import { CopyButton } from "./copy-button";
import { InviteLink } from "./invite-link";

const STATUS_VARIANT = { created: "high", exists: "medium", invalid: "low" } as const;

/** What the bulk invitation did, row by row; the links in it are shown this once. */
export function InviteResult({ result }: { result: InviteResponse }) {
    const t = useTranslations("users.invite.result");
    const links = allLinksText(result.items);
    return (
        <section
            aria-labelledby="invite-result"
            className="grid grid-cols-1 gap-3 border-t border-line pt-4"
        >
            <h3 id="invite-result" className="text-base font-semibold text-ink">
                {t("title")}
            </h3>
            {links ? (
                <p role="alert" className="rounded-md bg-medium-soft px-3 py-2 text-sm text-medium">
                    {t("shownOnce")}
                </p>
            ) : null}
            {links && !result.web_base_url_configured ? (
                <p className="rounded-md bg-low-soft px-3 py-2 text-sm text-low">{t("noBase")}</p>
            ) : null}
            <ul className="grid grid-cols-1 gap-3">
                {result.items.map((item) => (
                    <li
                        key={`${item.email}-${item.status}`}
                        className="grid grid-cols-1 gap-2 rounded-md border border-border p-3 text-sm"
                    >
                        <div className="flex items-start justify-between gap-2">
                            <div className="min-w-0">
                                <p className="font-medium text-ink wrap-anywhere">
                                    {item.display_name}
                                </p>
                                <p className="text-ink-2 wrap-anywhere">{item.email}</p>
                            </div>
                            <Badge variant={STATUS_VARIANT[item.status]}>
                                {t(`statuses.${item.status}`)}
                            </Badge>
                        </div>
                        {item.invite_url ? (
                            <InviteLink url={item.invite_url} name={item.display_name} />
                        ) : null}
                    </li>
                ))}
            </ul>
            {links ? (
                <div>
                    <CopyButton text={links} label={t("copyAllLabel")}>
                        {t("copyAll")}
                    </CopyButton>
                </div>
            ) : null}
        </section>
    );
}
