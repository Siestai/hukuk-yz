import { screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { HoldingRow } from "@/lib/chat-types";
import { conditionalAnswer, generalAnswer } from "@/test/answer-fixture";
import { renderWithIntl } from "@/test/intl";
import { HoldingMap } from "./holding-map";

/** The fixture rows, stored before task 26d: none carries an `aspect`. */
const stored = conditionalAnswer.holding_map.rows;
const first = stored[0]!;
const labelled: HoldingRow[] = [
    { ...first, condition: "Yazılı istekte bulunulması", aspect: "usul" },
    { ...first, condition: "Prim ödeme gün sayısının tamamlanması", aspect: "kosul" },
];

function render(rows: HoldingRow[], general = false) {
    return renderWithIntl(<HoldingMap rows={rows} general={general} onOpenCitation={vi.fn()} />);
}

describe("HoldingMap", () => {
    it("labels a row of the procedure with a small usul label and no other aspect", () => {
        render(labelled, true);
        const procedure = screen.getByText("Yazılı istekte bulunulması");
        expect(within(procedure).getByText("usul")).toBeInTheDocument();
        // The bare word is hidden from screen readers; the full meaning is read and on hover.
        expect(within(procedure).getByText("usul")).toHaveAttribute("aria-hidden", "true");
        expect(
            within(procedure).getByText("Usul adımı (hak kazanma koşulu değil)"),
        ).toBeInTheDocument();
        expect(
            within(procedure).getByTitle("Usul adımı (hak kazanma koşulu değil)"),
        ).toBeInTheDocument();
        const condition = screen.getByText("Prim ödeme gün sayısının tamamlanması");
        expect(within(condition).queryByText("usul")).not.toBeInTheDocument();
        expect(screen.getAllByText("usul")).toHaveLength(1);
    });

    it("labels the procedure row in the table and in the cards of a case answer", () => {
        render(labelled);
        // Both views are rendered; CSS shows one.
        expect(screen.getAllByText("usul")).toHaveLength(2);
    });

    it("renders an answer stored without aspects as before", () => {
        expect(stored.every((row) => row.aspect === undefined)).toBe(true);
        render(stored);
        expect(screen.queryByText("usul")).not.toBeInTheDocument();
        for (const row of stored)
            expect(screen.getAllByText(row.condition).length).toBeGreaterThan(0);
        render(generalAnswer.holding_map.rows, true);
        expect(screen.queryByText("usul")).not.toBeInTheDocument();
    });
});
