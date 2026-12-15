import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { formats } from "@hukuk/web-core/i18n/formats";
import { messages } from "@/i18n/messages";
import WaitlistPage from "./page";

const get = vi.fn();
const getMe = vi.fn();
vi.mock("@hukuk/web-core/api/server", () => ({ createServerApi: async () => ({ GET: get }) }));
vi.mock("@hukuk/web-core/api/me", () => ({ getMe: () => getMe() }));
// An async server component does not render in jsdom; its own test covers what it draws.
vi.mock("@/components/waitlist/waitlist-results", () => ({
    WaitlistResults: ({ page }: { page: number }) => <p>{`results page ${page}`}</p>,
}));
vi.mock("next-intl/server", async () => {
    const intl = await import("next-intl");
    return {
        getTranslations: async (ns: string) =>
            intl.createTranslator({ locale: "tr", messages, namespace: ns as never }),
    };
});

async function renderPage(search: Record<string, string> = {}) {
    render(
        <NextIntlClientProvider locale="tr" messages={messages} formats={formats}>
            {await WaitlistPage({ searchParams: Promise.resolve(search) })}
        </NextIntlClientProvider>,
    );
}

beforeEach(() => {
    get.mockReset();
    getMe.mockReset();
    get.mockResolvedValue({
        response: new Response(null, { status: 200 }),
        data: { total: 0, items: [] },
    });
});

describe("WaitlistPage", () => {
    it("lists the requests for an admin, asking for the page in the URL", async () => {
        getMe.mockResolvedValue({ role: "admin" });
        await renderPage({ page: "2" });
        expect(get).toHaveBeenCalledWith("/admin/waitlist", {
            params: { query: { limit: 25, offset: 25 } },
        });
        expect(screen.getByRole("heading", { name: "Bekleme listesi" })).toBeInTheDocument();
        expect(screen.getByText("results page 2")).toBeInTheDocument();
    });

    it("shows a reviewer the no-access screen and does not ask the API", async () => {
        getMe.mockResolvedValue({ role: "reviewer" });
        await renderPage();
        expect(screen.getByText("Bu sayfaya erişiminiz yok")).toBeInTheDocument();
        expect(screen.getByRole("link", { name: "Kuyruğa dön" })).toHaveAttribute("href", "/");
        expect(get).not.toHaveBeenCalled();
        expect(screen.queryByText(/results page/)).toBeNull();
    });
});
