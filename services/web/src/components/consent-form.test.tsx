import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { renderWithIntl } from "@/test/intl";
import { ConsentForm } from "./consent-form";

const post = vi.fn();
const replace = vi.fn();
const refresh = vi.fn();
vi.mock("@hukuk/web-core/api/client", () => ({ createApiClient: () => ({ POST: post }) }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace, refresh }) }));

const answer = (status: number, body?: unknown) => {
    const response = new Response(null, { status });
    return status < 400 ? { response, data: body } : { response, error: body };
};

const terms = () =>
    screen.getByRole("checkbox", { name: "Kullanım Şartları'nı okudum, kabul ediyorum." });
const privacy = () => screen.getByRole("checkbox", { name: "Aydınlatma Metni'ni okudum." });
const submit = () => screen.getByRole("button", { name: "Devam et" });

beforeEach(() => {
    post.mockReset();
    replace.mockReset();
    refresh.mockReset();
    renderWithIntl(<ConsentForm version="2026-12-taslak-1" />);
});

describe("ConsentForm", () => {
    it("keeps the button locked until both boxes are ticked", async () => {
        const user = userEvent.setup();
        expect(terms()).not.toBeChecked();
        expect(privacy()).not.toBeChecked();
        expect(submit()).toBeDisabled();
        await user.click(terms());
        expect(submit()).toBeDisabled();
        await user.click(privacy());
        expect(submit()).toBeEnabled();
        await user.click(terms());
        expect(submit()).toBeDisabled();
    });

    it("links to both texts in the same tab", () => {
        for (const [name, href] of [
            ["Kullanım Şartları", "/kullanim-sartlari"],
            ["Aydınlatma Metni", "/kvkk"],
        ]) {
            const link = screen.getByRole("link", { name });
            expect(link).toHaveAttribute("href", href);
            expect(link).not.toHaveAttribute("target");
        }
    });

    it("posts the version and goes to the chat on success", async () => {
        post.mockResolvedValue(answer(200, {}));
        const user = userEvent.setup();
        await user.click(terms());
        await user.click(privacy());
        await user.click(submit());
        expect(post).toHaveBeenCalledExactlyOnceWith("/auth/accept-terms", {
            body: { version: "2026-12-taslak-1" },
        });
        await waitFor(() => expect(replace).toHaveBeenCalledWith("/"));
    });

    it("shows the Turkish message of the error code and stays", async () => {
        post.mockResolvedValue(
            answer(409, { error: { code: "terms_version_mismatch", params: {} } }),
        );
        const user = userEvent.setup();
        await user.click(terms());
        await user.click(privacy());
        await user.click(submit());
        expect(await screen.findByRole("alert")).toHaveTextContent(
            "Metinler güncellendi; sayfa yenilendi. Güncel metni okuyup tekrar onaylayın.",
        );
        expect(refresh).toHaveBeenCalledOnce();
        expect(replace).not.toHaveBeenCalled();
        expect(submit()).toBeEnabled();
    });

    it("does not refresh on other errors", async () => {
        post.mockResolvedValue(answer(500, { error: { code: "internal_error", params: {} } }));
        const user = userEvent.setup();
        await user.click(terms());
        await user.click(privacy());
        await user.click(submit());
        await screen.findByRole("alert");
        expect(refresh).not.toHaveBeenCalled();
    });

    it("explains the locked button to a screen reader until both boxes are ticked", async () => {
        const user = userEvent.setup();
        const hint = "Devam etmek için iki kutuyu işaretleyin";
        expect(submit()).toHaveAccessibleDescription(hint);
        await user.click(terms());
        await user.click(privacy());
        expect(submit()).not.toHaveAccessibleDescription(hint);
    });

    it("shows the upstream message when the request fails", async () => {
        post.mockRejectedValue(new Error("network"));
        const user = userEvent.setup();
        await user.click(terms());
        await user.click(privacy());
        await user.click(submit());
        expect(await screen.findByRole("alert")).toHaveTextContent("Sunucuya ulaşılamıyor");
    });
});
