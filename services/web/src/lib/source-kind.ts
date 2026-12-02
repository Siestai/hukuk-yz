import type { CitationRef } from "./chat-types";

/**
 * The type of a source as the answer names it (task 27c): its kind where it has one (yönetmelik,
 * tebliğ, genelge, iç emri, talimat, genel yazı), else its category. A message key under
 * `chat.sourceType`.
 */
export type SourceTypeKey = NonNullable<CitationRef["kind"]> | CitationRef["category"];

export function sourceTypeKey(citation: Pick<CitationRef, "kind" | "category">): SourceTypeKey {
    return citation.kind ?? citation.category;
}

/** A unit of a yönetmelik, tebliğ or genel yazı: dated by its document, not by a version. */
export function isDocument(citation: Pick<CitationRef, "category">): boolean {
    return citation.category === "regulation" || citation.category === "general_letter";
}
