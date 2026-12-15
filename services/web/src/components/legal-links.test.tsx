import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { renderWithIntl } from "@/test/intl";
import { LegalLinks } from "./legal-links";

describe("LegalLinks", () => {
    it("links the terms and the privacy notice", () => {
        renderWithIntl(<LegalLinks />);
        expect(screen.getByRole("link", { name: "Kullanım Şartları" })).toHaveAttribute(
            "href",
            "/kullanim-sartlari",
        );
        expect(screen.getByRole("link", { name: "Aydınlatma Metni" })).toHaveAttribute(
            "href",
            "/kvkk",
        );
    });
});
