import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { renderWithIntl } from "@/test/intl";
import LoginPage from "./page";

vi.mock("next/navigation", () => ({ useRouter: () => ({ replace: vi.fn() }) }));
vi.mock("next-intl/server", async () => {
    const { messages } = await import("@/i18n/messages");
    const { createTranslator } = await import("next-intl");
    return { getTranslations: async () => createTranslator({ locale: "tr", messages }) };
});

afterEach(() => vi.unstubAllEnvs());

async function render() {
    renderWithIntl(await LoginPage({ searchParams: Promise.resolve({}) }));
}

describe("the login page", () => {
    it("describes the product in one line under the title", async () => {
        await render();
        expect(screen.getByRole("heading", { name: "Giriş yap" })).toBeVisible();
        expect(
            screen.getByText("İş ve sosyal güvenlik hukuku için kaynaklı yapay zekâ asistanı"),
        ).toBeVisible();
        expect(screen.queryByText("Hesabınızı yönetici açar.")).toBeNull();
    });

    it("links the invitation request to the waitlist section of the landing page", async () => {
        await render();
        expect(screen.getByRole("link", { name: "Davet talebi bırakın" })).toHaveAttribute(
            "href",
            "/tanitim#bekleme-listesi",
        );
    });

    it("links the two legal texts", async () => {
        await render();
        expect(screen.getByRole("link", { name: "Kullanım Şartları" })).toHaveAttribute(
            "href",
            "/kullanim-sartlari",
        );
        expect(screen.getByRole("link", { name: "Aydınlatma Metni" })).toHaveAttribute(
            "href",
            "/kvkk",
        );
    });

    it("names the support address with a mailto link when SUPPORT_EMAIL is set", async () => {
        vi.stubEnv("SUPPORT_EMAIL", "destek@example.test");
        await render();
        const link = screen.getByRole("link", { name: "destek@example.test" });
        expect(link).toHaveAttribute("href", "mailto:destek@example.test");
        expect(link.closest("p")).toHaveTextContent(
            "Parolanızı unuttuysanız destek@example.test adresine yazın.",
        );
    });

    it("gives the general sentence, with no address and no mailto, when it is empty", async () => {
        vi.stubEnv("SUPPORT_EMAIL", "");
        await render();
        expect(
            screen.getByText(
                "Parolanızı unuttuysanız sizi davet eden kişiye ya da yöneticinize yazın.",
            ),
        ).toBeVisible();
        expect(document.querySelector('a[href^="mailto:"]')).toBeNull();
    });
});
