import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { messages } from "@/i18n/messages";
import { renderWithIntl } from "@/test/intl";
import { InviteForm } from "./invite-form";

const post = vi.fn();
const replace = vi.fn();
const refresh = vi.fn();
vi.mock("@hukuk/web-core/api/client", () => ({ createApiClient: () => ({ POST: post }) }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace, refresh }) }));

const PASSWORD = "a brand new passphrase";
const answer = (status: number, body?: unknown) => {
    const response = new Response(null, { status });
    return status < 400 ? { response, data: body } : { response, error: body };
};

async function fill(password = PASSWORD, repeat = PASSWORD) {
    const user = userEvent.setup();
    renderWithIntl(<InviteForm token="tok-1" email="ali@x.test" displayName="Ali Veli" />);
    if (password) await user.type(screen.getByLabelText(messages.invite.password), password);
    if (repeat) await user.type(screen.getByLabelText(messages.invite.repeat), repeat);
    await user.click(screen.getByRole("button", { name: messages.invite.submit }));
    return user;
}

beforeEach(() => {
    post.mockReset();
    replace.mockReset();
    refresh.mockReset();
});

describe("InviteForm", () => {
    it("shows the e-mail and the name read-only", () => {
        renderWithIntl(<InviteForm token="t" email="ali@x.test" displayName="Ali Veli" />);
        expect(screen.getByLabelText(messages.invite.email)).toHaveValue("ali@x.test");
        expect(screen.getByLabelText(messages.invite.email)).toHaveAttribute("readonly");
        expect(screen.getByLabelText(messages.invite.name)).toHaveValue("Ali Veli");
        expect(screen.getByLabelText(messages.invite.name)).toHaveAttribute("readonly");
    });

    it("posts the password to the link and goes to the chat on success", async () => {
        post.mockResolvedValue(answer(200, { user: {} }));
        await fill();
        expect(post).toHaveBeenCalledWith("/auth/invite/{token}", {
            params: { path: { token: "tok-1" } },
            body: { password: PASSWORD },
        });
        await waitFor(() => expect(replace).toHaveBeenCalledWith("/"));
    });

    it("sends nothing for a short password or a repeat that differs", async () => {
        await fill("kısa", "kısa");
        expect(await screen.findByRole("alert")).toHaveTextContent("en az 12 karakter");
        expect(screen.getByLabelText(messages.invite.password)).toHaveAttribute(
            "aria-invalid",
            "true",
        );
        expect(post).not.toHaveBeenCalled();
    });

    it("ties the failing fields to the error message for assistive technology", async () => {
        await fill(PASSWORD, `${PASSWORD}x`);
        const password = screen.getByLabelText(messages.invite.password);
        const repeat = screen.getByLabelText(messages.invite.repeat);
        const message = await screen.findByText(messages.invite.mismatch);
        expect(message).toHaveAttribute("id", "invite-error");
        for (const field of [password, repeat]) {
            expect(field).toHaveAttribute("aria-invalid", "true");
            expect(field.getAttribute("aria-describedby")?.split(" ")).toContain("invite-error");
        }
    });

    it("refuses a repeat that differs", async () => {
        await fill(PASSWORD, `${PASSWORD}x`);
        expect(await screen.findByText(messages.invite.mismatch)).toBeVisible();
        expect(post).not.toHaveBeenCalled();
    });

    it("says the link is dead and reloads the page when the API refuses it", async () => {
        post.mockResolvedValue(answer(404, { error: { code: "invite_invalid", params: {} } }));
        await fill();
        expect(await screen.findByText(messages.errors.invite_invalid)).toBeVisible();
        expect(refresh).toHaveBeenCalled();
        expect(replace).not.toHaveBeenCalled();
    });

    it("maps a refused password to the length message", async () => {
        post.mockResolvedValue(
            answer(422, { error: { code: "validation_error", params: { fields: ["password"] } } }),
        );
        await fill();
        expect(await screen.findByRole("alert")).toHaveTextContent("en az 12 karakter");
    });

    it("hides a revealed password again when the form is sent", async () => {
        post.mockResolvedValue(answer(500, {}));
        const user = userEvent.setup();
        renderWithIntl(<InviteForm token="t" email="a@x.test" displayName="Ali" />);
        await user.type(screen.getByLabelText(messages.invite.password), PASSWORD);
        await user.type(screen.getByLabelText(messages.invite.repeat), PASSWORD);
        const [showFirst] = screen.getAllByRole("button", {
            name: messages.loginForm.showPassword,
        });
        await user.click(showFirst as HTMLElement);
        expect(screen.getByLabelText(messages.invite.password)).toHaveAttribute("type", "text");
        await user.click(screen.getByRole("button", { name: messages.invite.submit }));
        await waitFor(() =>
            expect(screen.getByLabelText(messages.invite.password)).toHaveAttribute(
                "type",
                "password",
            ),
        );
    });
});
