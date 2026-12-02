"use client";

import { Badge } from "@hukuk/ui";
import { createApiClient } from "@hukuk/web-core/api/client";
import { useFormatter, useTranslations } from "next-intl";
import { useEffect, useMemo, useRef, useState } from "react";

import type { CitationRef } from "@/lib/chat-types";
import { isDocument, sourceTypeKey } from "@/lib/source-kind";
import { loadSourceText, type SourceText } from "@/lib/source-text";

// A repealed document is a warning; one whose status the file does not state is only noted.
const LEGAL_STATUS_VARIANT = {
    yururlukte: "high",
    mulga: "low",
    bilinmiyor: "outline",
} as const;

type Loaded = { citation: CitationRef; asOf: string; source: SourceText | null };

/**
 * The full text of a source with the part the answer relies on highlighted and scrolled into
 * view; its type, whether it is approved and verified, and a document's legal status show above
 * the text (task 27c: a yönetmelik, tebliğ or genel yazı is dated by its document).
 */
export function CitationViewer({ citation, asOf }: { citation: CitationRef; asOf: string }) {
    const t = useTranslations("chat.viewer");
    const types = useTranslations("chat.sourceType");
    const format = useFormatter();
    const api = useMemo(() => createApiClient(), []);
    const [loaded, setLoaded] = useState<Loaded | null>(null);
    const mark = useRef<HTMLElement>(null);

    useEffect(() => {
        let current = true;
        void loadSourceText(api, citation, asOf).then((source) => {
            if (current) setLoaded({ citation, asOf, source });
        });
        return () => {
            current = false;
        };
    }, [api, citation, asOf]);

    useEffect(() => {
        mark.current?.scrollIntoView?.({ block: "center" });
    }, [loaded]);

    const source =
        loaded?.citation === citation && loaded.asOf === asOf ? loaded.source : undefined;
    const date = (value: string) => format.dateTime(new Date(value), "date");
    const { valid_from: from, valid_to: to } = citation;

    return (
        <div className="grid gap-4">
            <h3 className="wrap-anywhere font-serif text-2xl leading-tight font-medium text-ink">
                {citation.label}
            </h3>
            <div className="flex flex-wrap gap-2">
                <Badge variant="outline">{types(sourceTypeKey(citation))}</Badge>
                {citation.legal_status ? (
                    <Badge variant={LEGAL_STATUS_VARIANT[citation.legal_status]}>
                        {t(`legalStatus.${citation.legal_status}`)}
                    </Badge>
                ) : null}
                <Badge variant={citation.review_status === "approved" ? "high" : "medium"}>
                    {t(citation.review_status)}
                </Badge>
                <Badge variant={citation.verification === "verified" ? "high" : "medium"}>
                    {t(citation.verification === "verified" ? "verified" : "unverified")}
                </Badge>
            </div>
            {from && isDocument(citation) ? (
                <p className="text-xs text-ink-2">{t("documentDate", { date: date(from) })}</p>
            ) : from ? (
                <p className="text-xs text-ink-2">
                    {to
                        ? t("validity", { from: date(from), to: date(to) })
                        : t("validityOpen", { from: date(from) })}
                </p>
            ) : null}
            {source === undefined ? (
                <p role="status" className="text-sm text-ink-2">
                    {t("loading")}
                </p>
            ) : source === null ? (
                <p role="status" className="text-sm text-ink-2">
                    {t("unavailable")}
                </p>
            ) : (
                <>
                    <p className="wrap-anywhere whitespace-pre-line border-t border-line pt-4 font-serif text-lg leading-relaxed text-ink">
                        {source.highlight ? (
                            <>
                                {source.text.slice(0, source.highlight.start)}
                                <mark
                                    ref={mark}
                                    className="-mx-0.5 box-decoration-clone border-b-2 border-accent bg-mark px-0.5 text-ink"
                                >
                                    {source.text.slice(
                                        source.highlight.start,
                                        source.highlight.end,
                                    )}
                                </mark>
                                {source.text.slice(source.highlight.end)}
                            </>
                        ) : (
                            source.text
                        )}
                    </p>
                    {source.origin === "quote" ? (
                        <p className="text-xs text-ink-2">{t("quoteOnly")}</p>
                    ) : null}
                </>
            )}
            {citation.used_for ? (
                <p className="rounded-md bg-primary-soft px-3 py-2 text-sm text-high">
                    {t("usedFor", { text: citation.used_for })}
                </p>
            ) : null}
        </div>
    );
}
