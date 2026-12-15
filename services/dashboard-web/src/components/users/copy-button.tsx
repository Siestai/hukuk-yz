"use client";

import { Button } from "@hukuk/ui";
import { useTranslations } from "next-intl";
import { useState } from "react";

/** Copies `text` to the clipboard and says so for a moment; says so as well when the browser refuses. */
export function CopyButton({
    text,
    label,
    children,
}: {
    text: string;
    label: string;
    children: string;
}) {
    const t = useTranslations("users.copy");
    const [state, setState] = useState<"idle" | "copied" | "failed">("idle");

    async function copy() {
        try {
            await navigator.clipboard.writeText(text);
            setState("copied");
        } catch {
            setState("failed");
        }
    }

    return (
        <span className="inline-flex items-center gap-2">
            <Button type="button" variant="outline" size="sm" aria-label={label} onClick={copy}>
                {children}
            </Button>
            <span role="status" className="text-xs text-ink-2">
                {state === "copied" ? t("done") : state === "failed" ? t("failed") : null}
            </span>
        </span>
    );
}
