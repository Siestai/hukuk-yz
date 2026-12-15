import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import messages from "../../messages/tr.json";
import { PasswordInput } from "./password-input";

function Harness() {
    const [reveal, setReveal] = useState(false);
    return (
        <NextIntlClientProvider locale="tr" messages={messages}>
            <label htmlFor="p">Parola</label>
            <PasswordInput
                id="p"
                name="p"
                autoComplete="new-password"
                reveal={reveal}
                onRevealChange={setReveal}
            />
        </NextIntlClientProvider>
    );
}

describe("PasswordInput", () => {
    it("hides the password until the button is pressed, and names the button by its state", async () => {
        const user = userEvent.setup();
        render(<Harness />);
        const input = screen.getByLabelText("Parola");
        expect(input).toHaveAttribute("type", "password");
        await user.click(screen.getByRole("button", { name: messages.loginForm.showPassword }));
        expect(input).toHaveAttribute("type", "text");
        await user.click(screen.getByRole("button", { name: messages.loginForm.hidePassword }));
        expect(input).toHaveAttribute("type", "password");
    });

    it("keeps the 44 px button and the 16 px phone text", () => {
        render(<Harness />);
        expect(screen.getByLabelText("Parola")).toHaveClass("h-11", "md:text-base");
        expect(screen.getByRole("button")).toHaveClass("h-11", "min-w-11");
    });
});
