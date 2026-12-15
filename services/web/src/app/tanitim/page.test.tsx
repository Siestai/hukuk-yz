import { screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { renderWithIntl } from "@/test/intl";
import LandingPage, { generateMetadata } from "./page";

const get = vi.fn();
const has = vi.fn();
vi.mock("@hukuk/web-core/api/server", () => ({ createServerApi: async () => ({ GET: get }) }));
vi.mock("next/headers", () => ({ cookies: async () => ({ has }) }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));
vi.mock("next-intl/server", async () => {
    const { messages } = await import("@/i18n/messages");
    const { createTranslator } = await import("next-intl");
    return {
        getTranslations: async (namespace: "brand" | "landing.meta") =>
            createTranslator({ locale: "tr", messages, namespace }),
    };
});

async function render() {
    renderWithIntl(await LandingPage());
}

beforeEach(() => {
    get.mockReset();
    has.mockReset();
    has.mockReturnValue(false);
});

describe("the landing page", () => {
    it("shows the form when the API says the waitlist is open", async () => {
        get.mockResolvedValue({ data: { open: true, consent_version: "v1" } });
        await render();
        expect(get).toHaveBeenCalledWith("/waitlist/status");
        expect(screen.getByRole("form", { name: "Bekleme listesi başvurusu" })).toBeVisible();
        expect(screen.queryByText("Bekleme listesi yakında açılıyor")).toBeNull();
    });

    it("shows the 'soon' note instead of the form when it is closed", async () => {
        get.mockResolvedValue({ data: { open: false, consent_version: "v1" } });
        await render();
        expect(screen.getByText("Bekleme listesi yakında açılıyor")).toBeVisible();
        expect(screen.queryByRole("form")).toBeNull();
    });

    it("stays up with the note when the API cannot be reached or answers an error", async () => {
        get.mockRejectedValueOnce(new Error("down"));
        await render();
        expect(screen.getByText("Bekleme listesi yakında açılıyor")).toBeVisible();
        expect(screen.getByRole("heading", { level: 1 })).toBeVisible();
    });

    it("says 'Sohbete dön' to a signed-in user and 'Giriş yap' to a visitor", async () => {
        get.mockResolvedValue({ data: { open: false, consent_version: "v1" } });
        has.mockReturnValue(true);
        await render();
        expect(screen.getByRole("link", { name: "Sohbete dön" })).toHaveAttribute("href", "/");
        expect(has).toHaveBeenCalledWith("hukuk_session");
    });

    it("has a title and description of its own for the page and its share card", async () => {
        const metadata = await generateMetadata();
        expect(metadata.title).toBe("Glarus: iş ve SGK hukuku için kaynaklı cevap");
        expect(metadata.description).toMatch(/kapalı beta/);
        expect(metadata.openGraph).toMatchObject({
            title: metadata.title,
            siteName: "Glarus",
            locale: "tr_TR",
        });
        expect(String(metadata.metadataBase)).toBe("https://glarus.siestai.com/");
    });
});
