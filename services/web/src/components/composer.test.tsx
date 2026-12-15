import { fireEvent, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { ChatQuota } from "@/lib/chat-types";
import { renderWithIntl } from "@/test/intl";
import { Composer } from "./composer";

const quota = (remaining: number | null, limit: number | null = 20): ChatQuota => ({
    limit,
    used: limit === null || remaining === null ? 3 : limit - remaining,
    remaining,
    resets_at: "2026-12-15T21:00:00Z",
});

function setup(disabled = false, current: ChatQuota | null = null) {
    const onSend = vi.fn();
    renderWithIntl(<Composer disabled={disabled} onSend={onSend} quota={current} />);
    return { onSend, box: screen.getByRole("textbox", { name: "Sorunuz" }) };
}

describe("Composer", () => {
    it("always shows the personal data notice, with and without a quota", () => {
        const notice =
            "Ad, T.C. kimlik no, sicil no gibi kişisel bilgi yazmayın. Cevaplar hukuki görüş değildir.";
        const { unmount } = renderWithIntl(<Composer disabled={false} onSend={vi.fn()} />);
        expect(screen.getByText(notice)).toBeVisible();
        unmount();
        renderWithIntl(<Composer disabled={false} onSend={vi.fn()} quota={quota(0)} />);
        expect(screen.getByText(notice)).toBeVisible();
        expect(screen.getByRole("status")).not.toHaveTextContent(notice);
    });

    it("sends the trimmed text on Enter and clears the box", async () => {
        const { onSend, box } = setup();
        await userEvent.type(box, "  Kıdem tazminatı?  {Enter}");
        expect(onSend).toHaveBeenCalledExactlyOnceWith("Kıdem tazminatı?");
        expect(box).toHaveValue("");
    });

    it("starts a new line on Shift+Enter instead of sending", async () => {
        const { onSend, box } = setup();
        await userEvent.type(box, "bir{Shift>}{Enter}{/Shift}iki");
        expect(onSend).not.toHaveBeenCalled();
        expect(box).toHaveValue("bir\niki");
    });

    it("does not send Enter during IME composition", async () => {
        const { onSend, box } = setup();
        await userEvent.type(box, "soru");
        fireEvent.keyDown(box, { key: "Enter", isComposing: true });
        expect(onSend).not.toHaveBeenCalled();
        expect(box).toHaveValue("soru");
    });

    it("sends nothing for blank text", async () => {
        const { onSend, box } = setup();
        await userEvent.type(box, "   {Enter}");
        expect(onSend).not.toHaveBeenCalled();
        expect(screen.getByRole("button", { name: "Gönder" })).toBeDisabled();
    });

    it("sends nothing while an answer is coming", async () => {
        const { onSend, box } = setup(true);
        await userEvent.type(box, "soru{Enter}");
        expect(onSend).not.toHaveBeenCalled();
        expect(screen.getByRole("button", { name: "Gönder" })).toBeDisabled();
    });

    it("shows the remaining questions of a limited user", async () => {
        const { onSend, box } = setup(false, quota(7));
        expect(screen.getByRole("status")).toHaveTextContent("Bugün kalan soru: 7/20");
        await userEvent.type(box, "soru{Enter}");
        expect(onSend).toHaveBeenCalledExactlyOnceWith("soru");
    });

    it.each([
        ["an unlimited role", quota(null, null)],
        ["a quota that is not read yet", null],
    ])("keeps an empty live region for %s", (_name, current) => {
        setup(false, current);
        expect(screen.getByRole("status")).toBeEmptyDOMElement();
        expect(screen.getByRole("textbox")).toHaveAttribute("placeholder", "Sorunuzu yazın");
    });

    it("blocks the box at zero and says when it renews, in Türkiye time", async () => {
        const { onSend, box } = setup(false, quota(0));
        expect(screen.getByRole("status")).toHaveTextContent(
            "Günlük soru sınırınız doldu. Yarın 00:00'da yenilenir.",
        );
        expect(box).toBeDisabled();
        expect(box).toHaveAttribute("placeholder", "Günlük soru sınırınız doldu");
        expect(screen.getByRole("button", { name: "Gönder" })).toBeDisabled();
        await userEvent.type(box, "soru{Enter}");
        expect(onSend).not.toHaveBeenCalled();
    });

    describe("draft", () => {
        it("fills the box and focuses it, without sending", () => {
            const onSend = vi.fn();
            const { rerender } = renderWithIntl(<Composer disabled={false} onSend={onSend} />);
            const box = screen.getByRole("textbox", { name: "Sorunuz" });
            rerender(
                <Composer
                    disabled={false}
                    onSend={onSend}
                    draft={{ text: "Örnek soru?", id: 1 }}
                />,
            );
            expect(box).toHaveValue("Örnek soru?");
            expect(box).toHaveFocus();
            expect(onSend).not.toHaveBeenCalled();
            expect(screen.getByRole("button", { name: "Gönder" })).toBeEnabled();
        });

        it("keeps what was typed when an example is picked", async () => {
            const { rerender } = renderWithIntl(<Composer disabled={false} onSend={vi.fn()} />);
            const box = screen.getByRole("textbox", { name: "Sorunuz" });
            await userEvent.type(box, "Yazdığım soru");
            rerender(
                <Composer disabled={false} onSend={vi.fn()} draft={{ text: "Örnek?", id: 1 }} />,
            );
            expect(box).toHaveValue("Yazdığım soru");
        });

        it("puts the same text again under a new id once the box is empty", async () => {
            const { rerender } = renderWithIntl(<Composer disabled={false} onSend={vi.fn()} />);
            const box = screen.getByRole("textbox", { name: "Sorunuz" });
            rerender(
                <Composer disabled={false} onSend={vi.fn()} draft={{ text: "Örnek?", id: 1 }} />,
            );
            await userEvent.clear(box);
            rerender(
                <Composer disabled={false} onSend={vi.fn()} draft={{ text: "Örnek?", id: 2 }} />,
            );
            expect(box).toHaveValue("Örnek?");
        });
    });
});
