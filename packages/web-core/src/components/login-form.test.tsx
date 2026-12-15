import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import messages from "../../messages/tr.json";
import { LoginForm } from "./login-form";

const post = vi.fn();
const replace = vi.fn();
vi.mock("../api/client", () => ({ createApiClient: () => ({ POST: post }) }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace }) }));

const answer = (status: number, body?: unknown, headers: Record<string, string> = {}) => {
    const response = new Response(null, { status, headers });
    return status < 400 ? { response, data: body } : { response, error: body };
};

async function submit(email = "a@b.c", password = "pw") {
    const user = userEvent.setup();
    render(
        <NextIntlClientProvider locale="tr" messages={messages}>
            <LoginForm next="/inceleme" />
        </NextIntlClientProvider>,
    );
    if (email) await user.type(screen.getByLabelText(messages.loginForm.email), email);
    if (password) await user.type(screen.getByLabelText(messages.loginForm.password), password);
    await user.click(screen.getByRole("button", { name: messages.loginForm.submit }));
}

beforeEach(() => {
    post.mockReset();
    replace.mockReset();
});

describe("LoginForm", () => {
    it("posts the credentials as JSON and goes to next on success", async () => {
        post.mockResolvedValue(answer(200, { user: {} }));
        await submit();
        expect(post).toHaveBeenCalledWith("/auth/login", {
            body: { email: "a@b.c", password: "pw" },
        });
        await waitFor(() => expect(replace).toHaveBeenCalledWith("/inceleme"));
    });

    it.each([
        [
            "invalid credentials",
            answer(401, { error: { code: "unauthorized", params: {} } }),
            messages.errors.unauthorized,
            true,
        ],
        [
            "validation_error",
            answer(422, { error: { code: "validation_error", params: { fields: ["email"] } } }),
            messages.errors.validation_error,
            true,
        ],
        [
            "too_many_attempts",
            answer(429, { error: { code: "too_many_attempts", params: { retry_after: 60 } } }),
            "Çok fazla hatalı deneme. 1 dakika sonra tekrar deneyin.",
            false,
        ],
        [
            "upstream_unavailable",
            answer(502, { error: { code: "upstream_unavailable", params: {} } }),
            messages.errors.upstream_unavailable,
            false,
        ],
        [
            "an unknown code",
            answer(500, { error: { code: "something_new", params: {} } }),
            messages.errors.generic,
            false,
        ],
        [
            "internal_error",
            answer(500, { error: { code: "internal_error", params: {} } }),
            messages.errors.internal_error,
            false,
        ],
        ["a body that is not an error", answer(502), messages.errors.generic, false],
    ])("shows the message for %s", async (_name, result, text, fieldError) => {
        post.mockResolvedValue(result);
        await submit();
        const alert = await screen.findByRole("alert");
        expect(alert).toHaveTextContent(text);
        expect(replace).not.toHaveBeenCalled();
        for (const label of [messages.loginForm.email, messages.loginForm.password]) {
            const input = screen.getByLabelText(label);
            expect(input).toHaveAttribute("aria-invalid", String(fieldError));
            expect(input).toHaveAttribute("aria-describedby", alert.querySelector("p")?.id);
        }
        if (fieldError) expect(screen.getByLabelText(messages.loginForm.email)).toHaveFocus();
    });

    it("does not point the inputs at an error that is not shown", () => {
        render(
            <NextIntlClientProvider locale="tr" messages={messages}>
                <LoginForm next="/" />
            </NextIntlClientProvider>,
        );
        expect(screen.getByLabelText(messages.loginForm.email)).not.toHaveAttribute(
            "aria-describedby",
        );
    });

    it.each([
        ["Retry-After 840 s", 840, {}, "14 dakika"],
        ["Retry-After 61 s rounds up", 61, {}, "2 dakika"],
        ["params when the header is missing", 0, { retry_after: 125 }, "3 dakika"],
        ["less than a minute", 5, {}, "1 dakika"],
    ])("shows the remaining minutes: %s", async (_name, header, params, minutes) => {
        post.mockResolvedValue(
            answer(
                429,
                { error: { code: "too_many_attempts", params } },
                header ? { "retry-after": String(header) } : {},
            ),
        );
        await submit();
        expect(await screen.findByRole("alert")).toHaveTextContent(
            `Çok fazla hatalı deneme. ${minutes} sonra tekrar deneyin.`,
        );
    });

    it("shows upstream_unavailable when the request itself fails", async () => {
        post.mockRejectedValue(new TypeError("Failed to fetch"));
        await submit();
        expect(await screen.findByRole("alert")).toHaveTextContent(
            messages.errors.upstream_unavailable,
        );
    });

    it("does not send empty fields and focuses the first invalid one", async () => {
        await submit("", "pw");
        expect(post).not.toHaveBeenCalled();
        expect(screen.getByRole("alert")).toHaveTextContent(messages.loginForm.required);
        expect(screen.getByLabelText(messages.loginForm.email)).toHaveAttribute(
            "aria-invalid",
            "true",
        );
        expect(screen.getByLabelText(messages.loginForm.email)).toHaveFocus();
        expect(screen.getByLabelText(messages.loginForm.password)).toHaveAttribute(
            "aria-invalid",
            "false",
        );
    });

    it("disables the submit button while the request is pending", async () => {
        let finish: (value: unknown) => void = () => {};
        post.mockReturnValue(new Promise((resolve) => (finish = resolve)));
        await submit();
        const button = await screen.findByRole("button", { name: messages.loginForm.submitting });
        expect(button).toBeDisabled();
        finish(answer(200, { user: {} }));
        await waitFor(() => expect(replace).toHaveBeenCalled());
    });

    it("shows and hides the password with a button whose name says what it does next", async () => {
        const user = userEvent.setup();
        await submit("", "");
        const input = screen.getByLabelText(messages.loginForm.password);
        expect(input).toHaveAttribute("type", "password");
        await user.click(screen.getByRole("button", { name: messages.loginForm.showPassword }));
        expect(input).toHaveAttribute("type", "text");
        await user.click(screen.getByRole("button", { name: messages.loginForm.hidePassword }));
        expect(input).toHaveAttribute("type", "password");
    });

    it("goes back to a hidden password when the form is submitted", async () => {
        post.mockResolvedValue(answer(401, { error: { code: "unauthorized", params: {} } }));
        const user = userEvent.setup();
        await submit();
        await screen.findByText(messages.errors.unauthorized);
        const input = screen.getByLabelText(messages.loginForm.password);
        await user.click(screen.getByRole("button", { name: messages.loginForm.showPassword }));
        expect(input).toHaveAttribute("type", "text");
        post.mockClear();
        await user.click(screen.getByRole("button", { name: messages.loginForm.submit }));
        await waitFor(() => expect(post).toHaveBeenCalled());
        expect(input).toHaveAttribute("type", "password");
    });

    it("keeps the fields and the button at least 44 px high on every screen", async () => {
        await submit("", "");
        for (const label of [messages.loginForm.email, messages.loginForm.password]) {
            expect(screen.getByLabelText(label).className).toContain("h-11");
        }
        expect(screen.getByRole("button", { name: messages.loginForm.submit }).className).toContain(
            "h-11",
        );
        expect(
            screen.getByRole("button", { name: messages.loginForm.showPassword }).className,
        ).toContain("h-11");
    });
});
