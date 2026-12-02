import { describe, expect, it, vi } from "vitest";

import type { CitationRef } from "./chat-types";
import { findQuote, loadSourceText } from "./source-text";

const citation = {
    source_id: "statute:4857:m18",
    category: "statute",
    label: "4857 m.18",
    ref: "4857 m.18",
    review_status: "approved",
    verification: "verified",
    quote: "en  az altı aylık",
} as CitationRef;

function apiReturning(data: unknown) {
    return { GET: vi.fn().mockResolvedValue({ data }) } as never;
}

describe("findQuote", () => {
    it("ignores differences in white space", () => {
        expect(findQuote("işçinin en\naz altı aylık kıdemi", "en az  altı")).toEqual({
            start: 8,
            end: 18,
        });
    });

    it("gives null when the quote is not in the text", () => {
        expect(findQuote("abc", "xyz")).toBeNull();
        expect(findQuote("abc", "  ")).toBeNull();
    });
});

describe("loadSourceText", () => {
    it("shows the article from the knowledge base with the quote highlighted", async () => {
        const text = "İşçinin en az altı aylık kıdemi olmalıdır.";
        const result = await loadSourceText(
            apiReturning({ status: "found", version: { text } }),
            citation,
            "2026-10-01",
        );
        expect(result?.origin).toBe("kb");
        const { start, end } = result!.highlight!;
        expect(text.slice(start, end)).toBe("en az altı aylık");
    });

    describe("with offsets", () => {
        const text = "İşçinin en az altı aylık kıdemi olmalıdır.";
        const load = (offsets: Partial<CitationRef>) =>
            loadSourceText(
                apiReturning({ status: "found", version: { text } }),
                { ...citation, ...offsets },
                "2026-10-01",
            );

        it("uses offsets that cut out the quote", async () => {
            expect((await load({ char_start: 8, char_end: 24 }))?.highlight).toEqual({
                start: 8,
                end: 24,
            });
        });

        it.each([
            ["negative", { char_start: -3, char_end: 24 }],
            ["empty", { char_start: 8, char_end: 8 }],
            ["reversed", { char_start: 24, char_end: 8 }],
            ["past the end", { char_start: 8, char_end: 500 }],
            ["fractional", { char_start: 8.5, char_end: 24 }],
            ["pointing at other text", { char_start: 0, char_end: 8 }],
        ])("looks the quote up when the offsets are %s", async (_name, offsets) => {
            expect((await load(offsets))?.highlight).toEqual({ start: 8, end: 24 });
        });

        it("shows no highlight when offsets are bad and there is no quote", async () => {
            expect(
                (await load({ char_start: 5, char_end: 500, quote: null }))?.highlight,
            ).toBeNull();
        });
    });

    it("falls back to the quote when the article is not published", async () => {
        const result = await loadSourceText(
            apiReturning({ status: "not_found" }),
            citation,
            "2026-10-01",
        );
        expect(result).toEqual({
            text: citation.quote,
            highlight: { start: 0, end: citation.quote!.length },
            origin: "quote",
        });
    });

    it("gives null for a source without an endpoint and without a quote", async () => {
        const decision = { ...citation, source_id: "decision:1", quote: null };
        expect(await loadSourceText(apiReturning(undefined), decision, "2026-10-01")).toBeNull();
    });
});

it("reads a real version UUID citation by its statute reference", async () => {
    const GET = vi.fn().mockResolvedValue({
        data: {
            status: "found",
            version: { id: "a5044bdb-ed04-4ccc-9957-a10673fe0648", text: "Tam madde metni." },
        },
    });
    const result = await loadSourceText(
        { GET } as never,
        {
            ...citation,
            source_id: "a5044bdb-ed04-4ccc-9957-a10673fe0648",
            ref: "4857 m.18/1",
            quote: "madde",
        },
        "2026-10-03",
    );
    expect(GET).toHaveBeenCalledWith("/statutes/{number}/articles/{article_no}", {
        params: { path: { number: "4857", article_no: "18" }, query: { as_of: "2026-10-03" } },
    });
    expect(result?.origin).toBe("kb");
});

const versionId = "a5044bdb-ed04-4ccc-9957-a10673fe0648";
it.each([undefined, "b5044bdb-ed04-4ccc-9957-a10673fe0648"])(
    "keeps an old answer's quote when publication returns version %s",
    async (id) => {
        const result = await loadSourceText(
            apiReturning({
                status: "found",
                version: { id, text: "Republished different full text" },
            }),
            { ...citation, source_id: versionId },
            "2026-10-01",
        );
        expect(result).toEqual({
            text: citation.quote,
            highlight: { start: 0, end: citation.quote!.length },
            origin: "quote",
        });
    },
);
it.each([
    ["5510 m.Geçici 4/2", "5510", "Geçici 4"],
    ["5510 m.Geçici4/2", "5510", "Geçici 4"],
    ["5510 m.Ek 2/1", "5510", "Ek 2"],
    ["5510 m.Ek2", "5510", "Ek 2"],
    ["4857 m.18/A/2", "4857", "18/A"],
    ["4857 m.18/2", "4857", "18"],
    ["5510 m.Geçici 79 (2)/3", "5510", "Geçici 79 (2)"],
])(
    "reads canonical UUID article %s without confusing the paragraph",
    async (ref, number, article) => {
        const GET = vi.fn().mockResolvedValue({
            data: { status: "found", version: { id: versionId, text: "Tam metin" } },
        });
        const result = await loadSourceText(
            { GET } as never,
            { ...citation, source_id: versionId, ref },
            "2026-10-01",
        );
        expect(GET).toHaveBeenCalledWith("/statutes/{number}/articles/{article_no}", {
            params: { path: { number, article_no: article }, query: { as_of: "2026-10-01" } },
        });
        expect(result?.origin).toBe("kb");
    },
);

describe("identity of a UUID source", () => {
    const extractionId = "c5044bdb-ed04-4ccc-9957-a10673fe0648";
    const load = (data: unknown, sourceId: string) =>
        loadSourceText(
            apiReturning(data),
            { ...citation, source_id: sourceId, ref: "4857 m.42" },
            "2026-10-01",
        );

    it("shows an approved article whose version id is the source", async () => {
        const result = await load(
            {
                status: "found",
                review_status: "approved",
                version: { id: versionId, text: "Onaylı metin" },
            },
            versionId,
        );
        expect(result?.origin).toBe("kb");
    });

    it("shows an analyzed article whose extraction id is the source", async () => {
        const result = await load(
            {
                status: "found",
                review_status: "analyzed",
                extraction_id: extractionId,
                version: { text: "Onaysız metin" },
            },
            extractionId,
        );
        expect(result).toMatchObject({ text: "Onaysız metin", origin: "kb" });
    });

    it.each([
        ["analyzed", "analyzed"],
        ["approved", "approved"],
    ])("keeps the quote when a %s article has another extraction id", async (_name, status) => {
        const result = await load(
            {
                status: "found",
                review_status: status,
                extraction_id: "d5044bdb-ed04-4ccc-9957-a10673fe0648",
                version: { text: "Başka kayıt" },
            },
            extractionId,
        );
        expect(result?.origin).toBe("quote");
    });
});

describe("a unit of a regulation or general letter", () => {
    const key = "yonetmelik-yillik-ucretli-izin-yonetmeligi";
    const extractionId = "d5044bdb-ed04-4ccc-9957-a10673fe0648";
    const regulation = {
        ...citation,
        source_id: extractionId,
        category: "regulation",
        label: "Yıllık Ücretli İzin Yönetmeliği m.4",
        ref: `${key} m.4/2`,
        quote: "en az bir yıl",
    } as CitationRef;
    const text = "Yıllık izin hakkı en az bir yıl çalışmış olmakla kazanılır.";

    it("shows the unit's full text from the knowledge base with the quote highlighted", async () => {
        const GET = vi.fn().mockResolvedValue({
            data: { status: "found", extraction_id: extractionId, text },
        });
        const result = await loadSourceText({ GET } as never, regulation, "2026-10-01");
        expect(GET).toHaveBeenCalledWith("/documents/{key}/units/{unit}", {
            params: { path: { key, unit: "m.4/2" }, query: { as_of: "2026-10-01" } },
        });
        expect(result?.origin).toBe("kb");
        const { start, end } = result!.highlight!;
        expect(text.slice(start, end)).toBe("en az bir yıl");
    });

    it("reads a general letter's window by its künye", async () => {
        const GET = vi.fn().mockResolvedValue({
            data: { status: "found", extraction_id: extractionId, text },
        });
        const letter = {
            ...regulation,
            category: "general_letter",
            ref: "genel-yazi-2024-11-19-106354419 b.1",
        } as CitationRef;
        expect((await loadSourceText({ GET } as never, letter, "2026-10-01"))?.origin).toBe("kb");
        expect(GET).toHaveBeenCalledWith("/documents/{key}/units/{unit}", {
            params: {
                path: { key: "genel-yazi-2024-11-19-106354419", unit: "b.1" },
                query: { as_of: "2026-10-01" },
            },
        });
    });

    it.each([
        ["another record", { status: "found", extraction_id: versionId, text }],
        ["a unit not in force", { status: "not_in_force" }],
        ["no answer", undefined],
    ])("keeps the quote for %s", async (_, data) => {
        const result = await loadSourceText(apiReturning(data), regulation, "2026-10-01");
        expect(result).toMatchObject({ text: "en az bir yıl", origin: "quote" });
    });
});
