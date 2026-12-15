"use client";

import { useTranslations } from "next-intl";

import { CopyButton } from "./copy-button";

/** A link shown once, with its copy button. */
export function InviteLink({ url, name }: { url: string; name: string }) {
    const t = useTranslations("users.copy");
    return (
        <div className="grid grid-cols-1 gap-2">
            <code className="rounded-sm bg-surface-2 px-2 py-1 text-xs text-ink wrap-anywhere">
                {url}
            </code>
            <div>
                <CopyButton text={url} label={t("one", { name })}>
                    {t("button")}
                </CopyButton>
            </div>
        </div>
    );
}
