import type { createApiClient } from "@hukuk/web-core/api/client";

import type { CitationRef } from "./chat-types";

type Api = ReturnType<typeof createApiClient>;

/** What the viewer shows: the text, and the part of it the answer relies on (if it was found). */
export type SourceText = {
    text: string;
    highlight: { start: number; end: number } | null;
    /** `kb`: the full text from the knowledge base; `quote`: only the quoted part the answer carries. */
    origin: "kb" | "quote";
};

// Article suffix letters belong to the article; numeric slash suffixes are paragraphs.
const STATUTE_REF =
    /^(\d+)\s+m\.\s*((?:(?:Geçici|Gecici|Ek)\s*)?\d+(?:\/[A-Za-zÇĞİÖŞÜçğıöşü])?(?:\s*\(\d+\))?)(?:\/\d+)?$/iu;
const UUID = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
const canonicalArticle = (article: string) =>
    article.replace(/^(Geçici|Gecici|Ek)\s*/iu, (prefix) =>
        /^(ek)/iu.test(prefix) ? "Ek " : "Geçici ",
    );
const STATUTE_ID = /^statute:(\d+):m(.+)$/;
// The künye of a unit of a yönetmelik, tebliğ or genel yazı: "<key> <unit>" (`hukuk_models.document_kunye`).
const DOCUMENT_REF = /^((?:yonetmelik|teblig|genel-yazi)-[a-z0-9]+(?:-[a-z0-9]+)*)\s+(\S+)$/;

/** Where `quote` sits in `text`, ignoring differences in white space; null when it is not there. */
export function findQuote(text: string, quote: string): { start: number; end: number } | null {
    const words = quote.split(/\s+/).filter(Boolean);
    if (words.length === 0) return null;
    const escaped = words.map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
    const match = new RegExp(escaped.join("\\s+")).exec(text);
    return match ? { start: match.index, end: match.index + match[0].length } : null;
}

const squash = (value: string) => value.split(/\s+/).filter(Boolean).join(" ");

/**
 * The stated offsets when they lie inside the text and, if the answer quotes the passage, cut
 * out that quote (the text may have been amended since the offsets were taken); else the quote's place.
 */
function highlightOf(text: string, citation: CitationRef): SourceText["highlight"] {
    const { char_start: start, char_end: end, quote } = citation;
    if (
        start != null &&
        end != null &&
        Number.isInteger(start) &&
        Number.isInteger(end) &&
        start >= 0 &&
        start < end &&
        end <= text.length &&
        (!quote || squash(text.slice(start, end)) === squash(quote))
    ) {
        return { start, end };
    }
    return quote ? findQuote(text, quote) : null;
}

/** The full text of a document unit (`GET /documents/{key}/units/{unit}`) if it is the cited record. */
async function documentUnitText(
    api: Api,
    citation: CitationRef,
    asOf: string,
): Promise<string | undefined> {
    const found =
        citation.category === "regulation" || citation.category === "general_letter"
            ? DOCUMENT_REF.exec(citation.ref)
            : null;
    if (!found) return undefined;
    const [, key = "", unit = ""] = found;
    const { data } = await api
        .GET("/documents/{key}/units/{unit}", {
            params: { path: { key, unit }, query: { as_of: asOf } },
        })
        .catch(() => ({ data: undefined }));
    const ownsSource =
        !UUID.test(citation.source_id) ||
        data?.source_id === citation.source_id ||
        data?.extraction_id === citation.source_id;
    return data?.status === "found" && ownsSource ? (data.text ?? undefined) : undefined;
}

/**
 * The full text of a statute article (`GET /statutes/{number}/articles`) or of a unit of a
 * yönetmelik, tebliğ or genel yazı (`GET /documents/{key}/units/{unit}`) from the knowledge base,
 * the text in force on `asOf`; any other source, or a text the knowledge base does not publish
 * (yet), shows the quote the answer carries. Null when there is no text at all.
 */
export async function loadSourceText(
    api: Api,
    citation: CitationRef,
    asOf: string,
): Promise<SourceText | null> {
    const statute =
        STATUTE_ID.exec(citation.source_id) ??
        (citation.category === "statute" ? STATUTE_REF.exec(citation.ref) : null);
    if (statute) {
        const [, number = "", article = ""] = statute;
        const { data } = await api
            .GET("/statutes/{number}/articles/{article_no}", {
                params: {
                    path: { number, article_no: canonicalArticle(article) },
                    query: { as_of: asOf },
                },
            })
            .catch(() => ({ data: undefined }));
        const text = data?.status === "found" ? data.version?.text : undefined;
        const ownsSource =
            !UUID.test(citation.source_id) ||
            data?.version?.id === citation.source_id ||
            (data?.review_status === "analyzed" && data.extraction_id === citation.source_id);
        if (text && ownsSource)
            return { text, highlight: highlightOf(text, citation), origin: "kb" };
    }
    const unitText = await documentUnitText(api, citation, asOf);
    if (unitText)
        return { text: unitText, highlight: highlightOf(unitText, citation), origin: "kb" };
    if (!citation.quote) return null;
    return {
        text: citation.quote,
        highlight: { start: 0, end: citation.quote.length },
        origin: "quote",
    };
}
