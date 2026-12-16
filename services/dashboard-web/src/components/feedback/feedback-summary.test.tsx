import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { messages } from "@/i18n/messages";
import { renderWithIntl } from "@/test/intl";
import type { FeedbackSummary } from "@/lib/feedback";
import { FeedbackSummaryResult } from "./feedback-summary";

const summary: FeedbackSummary = {
    total: 1234,
    up: 800,
    down: 300,
    unrated: 134,
    kinds: [
        { kind: "wrong_source", count: 5 },
        { kind: "wrong_conclusion", count: 0 },
        { kind: "missing", count: 2 },
        { kind: "unclear", count: 1 },
        { kind: "other", count: 7 },
    ],
};

describe("FeedbackSummaryResult", () => {
    it("shows the totals by rating and by kind", async () => {
        const view = await FeedbackSummaryResult({ summary: Promise.resolve({ data: summary }) });
        renderWithIntl(<>{view}</>);
        const region = screen.getByRole("region", { name: messages.feedback.summary.label });
        const figures = Object.fromEntries(
            within(region)
                .getAllByRole("term")
                .map((term) => [term.textContent, term.nextElementSibling?.textContent]),
        );
        expect(figures).toEqual({
            Toplam: "1.234",
            Olumlu: "800",
            Olumsuz: "300",
            Puansız: "134",
            "Yanlış dayanak": "5",
            "Yanlış sonuç": "0",
            "Eksik bilgi": "2",
            Anlaşılmıyor: "1",
            Diğer: "7",
        });
    });

    it("draws nothing when the API refused, the list below says why", async () => {
        const result = await FeedbackSummaryResult({
            summary: Promise.resolve({ error: { code: "forbidden", params: {} } }),
        });
        expect(result).toBeNull();
    });
});
