import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { messages } from "@/i18n/messages";
import { renderWithIntl } from "@/test/intl";
import { EmptyState } from "./empty-state";

const examples = Object.values(messages.chat.empty.examples);

describe("EmptyState", () => {
    it("offers every example question as a button, from the messages", () => {
        renderWithIntl(<EmptyState disabled={false} onPick={vi.fn()} />);
        expect(examples.length).toBeGreaterThanOrEqual(3);
        expect(examples.length).toBeLessThanOrEqual(4);
        for (const question of examples) {
            expect(screen.getByRole("button", { name: question })).toBeEnabled();
        }
    });

    it("lets a two-line example grow past the touch height instead of clipping it", () => {
        renderWithIntl(<EmptyState disabled={false} onPick={vi.fn()} />);
        const button = screen.getByRole("button", { name: examples[0] });
        expect(button).toHaveClass("min-h-11", "pointer-coarse:h-auto");
        expect(button).not.toHaveClass("pointer-coarse:h-11");
    });

    it("hands the question to onPick when an example is clicked", async () => {
        const onPick = vi.fn();
        renderWithIntl(<EmptyState disabled={false} onPick={onPick} />);
        await userEvent.click(screen.getByRole("button", { name: examples[1] }));
        expect(onPick).toHaveBeenCalledExactlyOnceWith(examples[1]);
    });

    it("switches the examples off when disabled", async () => {
        const onPick = vi.fn();
        renderWithIntl(<EmptyState disabled onPick={onPick} />);
        for (const question of examples) {
            const button = screen.getByRole("button", { name: question });
            expect(button).toBeDisabled();
            await userEvent.click(button);
        }
        expect(onPick).not.toHaveBeenCalled();
    });

    it("says how to ask and what the answer is, without repeating the composer's notice", () => {
        renderWithIntl(<EmptyState disabled={false} onPick={vi.fn()} />);
        expect(screen.getByText("Nasıl sorulur?")).toBeVisible();
        expect(screen.getByText("Kaynaklı cevap verir; hukuki görüş değildir.")).toBeVisible();
        const text = document.body.textContent ?? "";
        expect(text).not.toContain(messages.chat.composer.notice);
        expect(text).not.toMatch(/T\.C\. kimlik/);
        expect(text).not.toContain("tek tek sorarım");
    });
});
