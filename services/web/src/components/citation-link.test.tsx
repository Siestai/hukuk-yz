import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { CitationRef } from "@/lib/chat-types";
import { renderWithIntl } from "@/test/intl";
import { CitationLink } from "./citation-link";

const citation = {
    source_id: "statute:4857:m18",
    category: "statute",
    label: "4857 m.18/1",
    ref: "4857 m.18/1",
    review_status: "approved",
    verification: "verified",
} as CitationRef;

describe("CitationLink", () => {
    it("opens its source from a 44 px target", async () => {
        const onOpen = vi.fn();
        renderWithIntl(<CitationLink citation={citation} onOpen={onOpen} />);
        expect(screen.getByRole("button")).toHaveClass("min-h-11");
        await userEvent.click(screen.getByRole("button", { name: "Dayanağı aç: 4857 m.18/1" }));
        expect(onOpen).toHaveBeenCalledWith(citation);
    });

    it("carries no badge: the state of a source shows in the panel only", () => {
        renderWithIntl(
            <CitationLink
                citation={{ ...citation, verification: "unverified", review_status: "analyzed" }}
                onOpen={vi.fn()}
            />,
        );
        expect(screen.queryByText("teyitsiz")).not.toBeInTheDocument();
        expect(screen.queryByText("onaysız (test)")).not.toBeInTheDocument();
        expect(screen.getByRole("button")).toHaveTextContent(/^4857 m\.18\/1$/);
    });
});
