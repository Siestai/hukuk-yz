import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { PRIVACY_NOTICE, TERMS_OF_USE } from "@/content/legal";
import { renderWithIntl } from "@/test/intl";
import { LegalDocument } from "./legal-document";

describe("LegalDocument", () => {
    it.each([
        ["the privacy notice", PRIVACY_NOTICE, false],
        ["the terms of use", TERMS_OF_USE, true],
    ])("shows %s as a draft without the internal notes of the draft", (_name, text, numbered) => {
        const { container } = renderWithIntl(<LegalDocument text={text} numbered={numbered} />);
        expect(screen.getByRole("note")).toHaveTextContent("Taslak: hukuki kontrol bekliyor");
        expect(screen.getByRole("heading", { level: 1, name: text.title })).toBeVisible();
        const shown = container.textContent ?? "";
        expect(shown).not.toMatch(/AÇIK SORU|Ürün gerçekleri|Karar ve bilgi bekleyen|[[\]]/);
        expect(shown).toContain("(belirlenecek)");
    });

    it("numbers the clauses of the terms and not the sections of the notice", () => {
        const { unmount } = renderWithIntl(<LegalDocument text={TERMS_OF_USE} numbered />);
        expect(
            screen.getByRole("heading", { level: 2, name: "1. Taraflar ve kapsam" }),
        ).toBeVisible();
        unmount();
        renderWithIntl(<LegalDocument text={PRIVACY_NOTICE} />);
        expect(screen.getByRole("heading", { level: 2, name: "Veri sorumlusu" })).toBeVisible();
    });
});
