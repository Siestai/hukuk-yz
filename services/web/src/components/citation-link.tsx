"use client";

import { useTranslations } from "next-intl";

import type { CitationRef } from "@/lib/chat-types";

/**
 * A source as a small chip; tapping opens its text. The button is the 44 px target, the chip
 * inside it stays small. The state of the source (approved, verified) shows in the panel only.
 */
export function CitationLink({
    citation,
    onOpen,
}: {
    citation: CitationRef;
    onOpen: (citation: CitationRef) => void;
}) {
    const t = useTranslations("chat.citation");
    return (
        <button
            type="button"
            onClick={() => onOpen(citation)}
            aria-label={t("open", { label: citation.label })}
            className="group inline-flex min-h-11 max-w-full items-center rounded-md px-0.5 text-left focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
        >
            <span className="wrap-anywhere rounded-md border border-line bg-sunken px-2 py-0.5 text-xs font-medium text-ink-2 group-hover:border-line-strong group-hover:text-ink">
                {citation.label}
            </span>
        </button>
    );
}
