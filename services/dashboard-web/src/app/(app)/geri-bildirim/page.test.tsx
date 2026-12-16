import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { formats } from "@hukuk/web-core/i18n/formats";
import { messages } from "@/i18n/messages";
import FeedbackPage from "./page";

const get = vi.fn();
const getMe = vi.fn();
vi.mock("@hukuk/web-core/api/server", () => ({ createServerApi: async () => ({ GET: get }) }));
vi.mock("@hukuk/web-core/api/me", () => ({ getMe: () => getMe() }));
vi.mock("next/navigation", () => ({
    useRouter: () => ({ push: vi.fn() }),
    useSearchParams: () => new URLSearchParams(),
}));
// Async server components do not render in jsdom; their own tests cover what they draw.
vi.mock("@/components/feedback/feedback-results", () => ({
    FeedbackResults: ({ params }: { params: unknown }) => (
        <p>{`results ${JSON.stringify(params)}`}</p>
    ),
}));
vi.mock("@/components/feedback/feedback-summary", () => ({
    FeedbackSummaryResult: () => <p>summary</p>,
}));
vi.mock("next-intl/server", async () => {
    const intl = await import("next-intl");
    return {
        getTranslations: async (ns: string) =>
            intl.createTranslator({ locale: "tr", messages, namespace: ns as never }),
    };
});

async function renderPage(searchParams: Record<string, string> = {}) {
    render(
        <NextIntlClientProvider locale="tr" messages={messages} formats={formats}>
            {await FeedbackPage({ searchParams: Promise.resolve(searchParams) })}
        </NextIntlClientProvider>,
    );
}

beforeEach(() => {
    get.mockReset();
    getMe.mockReset();
    get.mockResolvedValue({ response: new Response(null, { status: 200 }), data: {} });
});

describe("FeedbackPage", () => {
    it("shows an admin the filters, the summary and the list, read with the URL filters", async () => {
        getMe.mockResolvedValue({ id: "me-1", role: "admin" });
        await renderPage({ degerlendirme: "down", tur: "bogus", baslangic: "2026-12-01" });
        expect(screen.getByRole("heading", { name: "Geri bildirimler" })).toBeInTheDocument();
        expect(screen.getByLabelText("Değerlendirme")).toBeInTheDocument();
        expect(screen.getByText("summary")).toBeInTheDocument();
        expect(get).toHaveBeenCalledWith("/admin/feedback", {
            params: {
                query: expect.objectContaining({
                    rating: "down",
                    kind: undefined,
                    since: "2026-11-30T21:00:00.000Z",
                    limit: 50,
                }),
            },
        });
        expect(get).toHaveBeenCalledWith("/admin/feedback/summary", expect.anything());
        expect(screen.getByText(/results .*"rating":"down"/)).toBeInTheDocument();
    });

    it("shows a reviewer the no-access screen, with no filters and no call to the API", async () => {
        getMe.mockResolvedValue({ id: "me-2", role: "reviewer" });
        await renderPage();
        expect(screen.getByText("Bu sayfaya erişiminiz yok")).toBeInTheDocument();
        expect(screen.getByRole("link", { name: "Kuyruğa dön" })).toHaveAttribute("href", "/");
        expect(screen.queryByLabelText("Değerlendirme")).toBeNull();
        expect(get).not.toHaveBeenCalled();
    });
});
