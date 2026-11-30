import { describe, expect, it } from "vitest";

import { bilgiGapAnswer, conditionalAnswer, generalAnswer } from "@/test/answer-fixture";
import { answerPlainText } from "./answer-text";

const labels = {
    basis: "Dayanak",
    conditional: "Koşullu cevap",
    general: "Genel bilgi",
    missing: "Eksik bilgiler",
    variations: "Duruma göre değişenler",
};

describe("answerPlainText", () => {
    const text = answerPlainText(conditionalAnswer, labels);

    it("starts with the headline and ends with the disclaimer", () => {
        expect(text.startsWith(conditionalAnswer.headline)).toBe(true);
        expect(text.endsWith("Hukuki görüş değildir.")).toBe(true);
    });

    it("puts the source of a point on its own line", () => {
        const first = conditionalAnswer.points[0]!;
        expect(text).toContain(`- ${first.text}\n  Dayanak: ${first.citations[0]!.label}`);
    });

    it("names the note of a conditional answer and lists the missing information", () => {
        expect(text).toContain(`Koşullu cevap: ${conditionalAnswer.status_note}`);
        expect(text).toContain("Eksik bilgiler:\n- İşçi yer altı işlerinde çalışmaktaysa:");
    });

    it("leaves out the note and the list of a definite answer without gaps", () => {
        const definite = { ...conditionalAnswer, status: "definite" as const, missing_info: [] };
        const plain = answerPlainText(definite, labels);
        expect(plain).not.toContain("Koşullu cevap");
        expect(plain).not.toContain("Eksik bilgiler");
    });

    it("names the note of a general answer and lists what varies, not what is missing", () => {
        const plain = answerPlainText(generalAnswer, labels);
        expect(plain).toContain(`Genel bilgi: ${generalAnswer.status_note}`);
        expect(plain).toContain(
            `Duruma göre değişenler:\n- ${generalAnswer.missing_info[0]!.condition}:`,
        );
        expect(plain).not.toContain("Koşullu cevap");
        expect(plain).not.toContain("Eksik bilgiler");
    });

    it("lists what varies in the gap answer to a bilgi question, not what is missing", () => {
        const plain = answerPlainText(bilgiGapAnswer, labels);
        expect(plain).toContain(`Koşullu cevap: ${bilgiGapAnswer.status_note}`);
        expect(plain).toContain(
            "Duruma göre değişenler:\n- İşçi yer altı işlerinde çalışmaktaysa:",
        );
        expect(plain).not.toContain("Eksik bilgiler");
    });
});
