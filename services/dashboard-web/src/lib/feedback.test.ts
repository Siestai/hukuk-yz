import { describe, expect, it } from "vitest";

import {
    activeFeedbackFilters,
    COMMENT_PREVIEW_CHARS,
    feedbackApiFilter,
    feedbackHref,
    parseFeedbackParams,
    shortComment,
} from "./feedback";

describe("parseFeedbackParams", () => {
    it("reads the filters of the URL", () => {
        const raw = new URLSearchParams(
            "degerlendirme=down&tur=missing&baslangic=2026-12-01&bitis=2026-12-15",
        );
        expect(parseFeedbackParams(raw)).toEqual({
            rating: "down",
            kind: "missing",
            since: "2026-12-01",
            until: "2026-12-15",
        });
    });

    it("ignores what is not a filter value", () => {
        const raw = {
            degerlendirme: "maybe",
            tur: "bogus",
            baslangic: "2026-02-30",
            bitis: "dün",
        };
        expect(parseFeedbackParams(raw)).toEqual({
            rating: undefined,
            kind: undefined,
            since: undefined,
            until: undefined,
        });
    });

    it("round-trips through the href, and leaves out what is not set", () => {
        const params = { rating: "none", kind: "other", since: "2026-12-01" } as const;
        expect(feedbackHref(params)).toBe(
            "/geri-bildirim?degerlendirme=none&tur=other&baslangic=2026-12-01",
        );
        expect(parseFeedbackParams(new URL(feedbackHref(params), "http://x").searchParams)).toEqual(
            expect.objectContaining(params),
        );
        expect(feedbackHref({})).toBe("/geri-bildirim");
        expect(activeFeedbackFilters(params)).toBe(3);
    });
});

describe("feedbackApiFilter", () => {
    it("turns days into Türkiye midnights: from the first day, before the day after the last", () => {
        expect(feedbackApiFilter({ since: "2026-12-01", until: "2026-12-15" })).toEqual({
            rating: undefined,
            kind: undefined,
            since: "2026-11-30T21:00:00.000Z",
            until: "2026-12-15T21:00:00.000Z",
        });
    });
});

describe("shortComment", () => {
    it("keeps a short comment and cuts a long one with an ellipsis", () => {
        expect(shortComment("kısa\n yorum")).toBe("kısa yorum");
        const cut = shortComment("a".repeat(COMMENT_PREVIEW_CHARS + 50));
        expect(cut).toBe(`${"a".repeat(COMMENT_PREVIEW_CHARS)}…`);
    });
});
