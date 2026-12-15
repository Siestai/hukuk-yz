import { screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { messages } from "@/i18n/messages";
import { renderWithIntl } from "@/test/intl";
import InvitePage, { generateMetadata } from "./page";

const get = vi.fn();
vi.mock("@hukuk/web-core/api/server", () => ({ createServerApi: async () => ({ GET: get }) }));
vi.mock("next/navigation", () => ({
    useRouter: () => ({ replace: vi.fn(), refresh: vi.fn() }),
    redirect: vi.fn(),
}));
vi.mock("next-intl/server", async () => {
    const { messages } = await import("@/i18n/messages");
    const { createTranslator } = await import("next-intl");
    return {
        getTranslations: async (namespace?: string) =>
            createTranslator({ locale: "tr", messages, namespace: namespace as never }),
    };
});

const params = (token: string) => Promise.resolve({ token });
const answer = (status: number, body: unknown) => {
    const response = new Response(null, { status });
    return status < 400 ? { response, data: body } : { response, error: body };
};

beforeEach(() => get.mockReset());

describe("the invitation page", () => {
    it("shows the owner of a live link and the password form", async () => {
        get.mockResolvedValue(answer(200, { email: "ali@x.test", display_name: "Ali Veli" }));
        renderWithIntl(await InvitePage({ params: params("tok") }));
        expect(get).toHaveBeenCalledWith("/auth/invite/{token}", {
            params: { path: { token: "tok" } },
        });
        expect(screen.getByRole("heading", { name: messages.invite.title })).toBeVisible();
        expect(screen.getByLabelText(messages.invite.email)).toHaveValue("ali@x.test");
        expect(screen.getByLabelText(messages.invite.repeat)).toBeVisible();
    });

    it("says only that the link does not work, whatever the reason, and offers the login", async () => {
        get.mockResolvedValue(answer(404, { error: { code: "invite_invalid", params: {} } }));
        renderWithIntl(await InvitePage({ params: params("dead") }));
        expect(
            screen.getByText(
                "Bu davet bağlantısı geçersiz ya da süresi dolmuş. Sizi davet eden kişiden yeni bağlantı isteyin.",
            ),
        ).toBeVisible();
        expect(screen.queryByLabelText(messages.invite.password)).toBeNull();
        expect(screen.getByRole("link", { name: messages.invite.toLogin })).toHaveAttribute(
            "href",
            "/giris",
        );
    });

    it("is not indexed and sends no referrer", async () => {
        const metadata = await generateMetadata();
        expect(metadata.robots).toEqual({ index: false, follow: false });
        expect(metadata.referrer).toBe("no-referrer");
    });
});
