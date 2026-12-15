import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { formats } from "@hukuk/web-core/i18n/formats";
import { messages } from "@/i18n/messages";
import UsersPage from "./page";

const get = vi.fn();
const getMe = vi.fn();
vi.mock("@hukuk/web-core/api/server", () => ({ createServerApi: async () => ({ GET: get }) }));
vi.mock("@hukuk/web-core/api/me", () => ({ getMe: () => getMe() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));
vi.mock("@hukuk/web-core/api/client", () => ({ createApiClient: () => ({ POST: vi.fn() }) }));
// An async server component does not render in jsdom; its own test covers what it draws.
vi.mock("@/components/users/users-results", () => ({
    UsersResults: ({ currentUserId }: { currentUserId: string }) => (
        <p>{`results for ${currentUserId}`}</p>
    ),
}));
vi.mock("next-intl/server", async () => {
    const intl = await import("next-intl");
    return {
        getTranslations: async (ns: string) =>
            intl.createTranslator({ locale: "tr", messages, namespace: ns as never }),
    };
});

async function renderPage() {
    render(
        <NextIntlClientProvider locale="tr" messages={messages} formats={formats}>
            {await UsersPage()}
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

describe("UsersPage", () => {
    it("shows an admin the invitation form and the list", async () => {
        getMe.mockResolvedValue({ id: "me-1", role: "admin" });
        await renderPage();
        expect(get).toHaveBeenCalledWith("/admin/users");
        expect(screen.getByRole("heading", { name: "Kullanıcılar" })).toBeInTheDocument();
        expect(screen.getByRole("textbox", { name: "Kişiler" })).toBeInTheDocument();
        expect(screen.getByText("results for me-1")).toBeInTheDocument();
    });

    it("shows a reviewer the no-access screen, with no form and no call to the API", async () => {
        getMe.mockResolvedValue({ id: "me-2", role: "reviewer" });
        await renderPage();
        expect(screen.getByText("Bu sayfaya erişiminiz yok")).toBeInTheDocument();
        expect(screen.getByRole("link", { name: "Kuyruğa dön" })).toHaveAttribute("href", "/");
        expect(screen.queryByRole("textbox", { name: "Kişiler" })).toBeNull();
        expect(get).not.toHaveBeenCalled();
    });
});
