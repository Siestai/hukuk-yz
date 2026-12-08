import type { CitationRef } from "@/lib/chat-types";
import { CitationLink } from "./citation-link";

/** The sources under a point or a question: small chips in a row. */
export function CitationList({
    citations,
    onOpen,
}: {
    citations: CitationRef[];
    onOpen: (citation: CitationRef) => void;
}) {
    if (citations.length === 0) return null;
    return (
        <ul className="flex flex-wrap gap-x-1">
            {citations.map((citation, index) => (
                <li key={index}>
                    <CitationLink citation={citation} onOpen={onOpen} />
                </li>
            ))}
        </ul>
    );
}
