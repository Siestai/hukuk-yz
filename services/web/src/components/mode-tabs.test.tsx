import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { renderWithIntl } from "@/test/intl";
import { ModeTabs } from "./mode-tabs";

describe("ModeTabs", () => {
    it("supports Tab and Enter as a group of mode buttons", async () => {
        const user = userEvent.setup();
        const onChange = vi.fn();
        renderWithIntl(<ModeTabs mode="short" onChange={onChange} />);
        await user.tab();
        expect(screen.getByRole("button", { name: "Kısa" })).toHaveFocus();
        await user.tab();
        expect(screen.getByRole("button", { name: "Ayrıntılı" })).toHaveFocus();
        await user.keyboard("{Enter}");
        expect(onChange).toHaveBeenCalledWith("detailed");
    });

    it("marks the current mode and reports the one picked", async () => {
        const onChange = vi.fn();
        renderWithIntl(<ModeTabs mode="short" onChange={onChange} />);
        expect(screen.getByRole("button", { name: "Kısa" })).toHaveAttribute(
            "aria-pressed",
            "true",
        );
        await userEvent.click(screen.getByRole("button", { name: "Ayrıntılı" }));
        expect(onChange).toHaveBeenCalledWith("detailed");
    });

    it("has two parts, no reasoned mode, each at least 44 px high", () => {
        renderWithIntl(<ModeTabs mode="short" onChange={vi.fn()} />);
        const buttons = screen.getAllByRole("button");
        expect(buttons.map((b) => b.textContent)).toEqual(["Kısa", "Ayrıntılı"]);
        for (const button of buttons) expect(button).toHaveClass("min-h-11");
    });
});
