import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { renderWithIntl } from "@/test/intl";
import { activeUser, pendingUser } from "@/test/users-fixtures";
import { UserActions } from "./user-actions";

const POST = vi.fn();
const refresh = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }));
vi.mock("@hukuk/web-core/api/client", () => ({ createApiClient: () => ({ POST }) }));

const reinviteButton = () => screen.getByRole("button", { name: "Ayşe Yılmaz için yeni bağlantı" });
const deactivateButton = () =>
    screen.getByRole("button", { name: "Ayşe Yılmaz hesabını devre dışı bırak" });

beforeEach(() => {
    POST.mockReset();
    refresh.mockReset();
});

describe("UserActions", () => {
    it("offers both actions for a user who has not chosen a password", () => {
        renderWithIntl(<UserActions user={pendingUser} isSelf={false} />);
        expect(reinviteButton()).toBeInTheDocument();
        expect(deactivateButton()).toBeInTheDocument();
    });

    it("offers only switching off for an active account, and nothing for oneself or a closed one", () => {
        const { container, rerender } = renderWithIntl(
            <UserActions user={activeUser} isSelf={false} />,
        );
        expect(screen.queryByRole("button", { name: /yeni bağlantı/ })).toBeNull();
        expect(screen.getByRole("button", { name: /devre dışı bırak/ })).toBeInTheDocument();
        rerender(<UserActions user={activeUser} isSelf />);
        expect(container).toBeEmptyDOMElement();
        rerender(<UserActions user={{ ...pendingUser, is_active: false }} isSelf={false} />);
        expect(container).toBeEmptyDOMElement();
    });

    it("shows the new link once, with the warning, and reads the list again", async () => {
        POST.mockResolvedValue({
            data: {
                invite_url: "https://glarus.test/davet/abc",
                expires_at: "2026-12-22T09:00:00Z",
                web_base_url_configured: true,
            },
        });
        renderWithIntl(<UserActions user={pendingUser} isSelf={false} />);
        await userEvent.setup().click(reinviteButton());
        expect(await screen.findByText("https://glarus.test/davet/abc")).toBeVisible();
        expect(screen.getByText(/yeniden gösterilmez/)).toBeVisible();
        expect(screen.queryByText(/WEB_BASE_URL/)).toBeNull();
        expect(POST).toHaveBeenCalledWith("/admin/users/{user_id}/reinvite", {
            params: { path: { user_id: pendingUser.id } },
            headers: { "Content-Type": "application/json" },
        });
        expect(refresh).toHaveBeenCalled();
    });

    it("warns when the API has no WEB_BASE_URL", async () => {
        POST.mockResolvedValue({
            data: {
                invite_url: "/davet/abc",
                expires_at: "2026-12-22T09:00:00Z",
                web_base_url_configured: false,
            },
        });
        renderWithIntl(<UserActions user={pendingUser} isSelf={false} />);
        await userEvent.setup().click(reinviteButton());
        expect(await screen.findByText(/WEB_BASE_URL ayarlı değil/)).toBeVisible();
    });

    it("asks before switching off, and does nothing when the admin gives up", async () => {
        renderWithIntl(<UserActions user={pendingUser} isSelf={false} />);
        const user = userEvent.setup();
        await user.click(deactivateButton());
        const dialog = await screen.findByRole("dialog");
        expect(within(dialog).getByText(/ayse@example.test/)).toBeVisible();
        await user.click(within(dialog).getByRole("button", { name: "Vazgeç" }));
        expect(POST).not.toHaveBeenCalled();
    });

    it("switches the account off after the confirmation and reads the list again", async () => {
        POST.mockResolvedValue({ data: { ...pendingUser, is_active: false } });
        renderWithIntl(<UserActions user={pendingUser} isSelf={false} />);
        const user = userEvent.setup();
        await user.click(deactivateButton());
        await user.click(
            within(await screen.findByRole("dialog")).getByRole("button", {
                name: "Devre dışı bırak",
            }),
        );
        await waitFor(() => expect(refresh).toHaveBeenCalled());
        expect(POST).toHaveBeenCalledWith("/admin/users/{user_id}/deactivate", {
            params: { path: { user_id: pendingUser.id } },
            headers: { "Content-Type": "application/json" },
        });
    });

    it("shows the refusal in Turkish and keeps the dialog open", async () => {
        POST.mockResolvedValue({
            error: { error: { code: "cannot_deactivate_self", params: {} } },
        });
        renderWithIntl(<UserActions user={pendingUser} isSelf={false} />);
        const user = userEvent.setup();
        await user.click(deactivateButton());
        const dialog = await screen.findByRole("dialog");
        await user.click(within(dialog).getByRole("button", { name: "Devre dışı bırak" }));
        expect(
            await within(dialog).findByText("Kendi hesabınızı devre dışı bırakamazsınız."),
        ).toBeVisible();
        expect(refresh).not.toHaveBeenCalled();
    });
});
