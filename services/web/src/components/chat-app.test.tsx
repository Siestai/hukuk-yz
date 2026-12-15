import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ChatQuota } from "@/lib/chat-types";
import { messages } from "@/i18n/messages";
import { renderWithIntl } from "@/test/intl";
import { ChatApp } from "./chat-app";

const send = vi.fn();
let busy = false;
let quota: ChatQuota | null = null;

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), refresh: vi.fn() }) }));
vi.mock("@/lib/use-wide", () => ({ useWide: () => true }));
vi.mock("@/lib/use-quota", () => ({ useQuota: () => quota }));
vi.mock("@/lib/use-chat-session", () => ({
    useChatSession: () => ({
        reset: vi.fn(),
        conversations: [],
        setPinned: vi.fn(),
        pinFailure: null,
        conversationId: null,
        turns: [],
        live: null,
        failure: null,
        partial: null,
        busy,
        send,
        retry: vi.fn(),
    }),
}));

const question = messages.chat.empty.examples.severance;
const box = () => screen.getByRole("textbox", { name: "Sorunuz" });

beforeEach(() => {
    send.mockReset();
    busy = false;
    quota = null;
});

describe("ChatApp, a new conversation", () => {
    it("writes a clicked example into the question box, focuses it and sends nothing", async () => {
        quota = { limit: 20, used: 3, remaining: 17, resets_at: "2026-12-15T21:00:00Z" };
        renderWithIntl(<ChatApp detail={null} conversations={[]} />);
        await userEvent.click(screen.getByRole("button", { name: question }));
        expect(box()).toHaveValue(question);
        expect(box()).toHaveFocus();
        expect(send).not.toHaveBeenCalled();
        expect(screen.getByText("Bugün kalan soru: 17/20")).toBeVisible();
    });

    it("fills the box with an example while the quota is not known (an unlimited role too)", async () => {
        renderWithIntl(<ChatApp detail={null} conversations={[]} />);
        await userEvent.click(screen.getByRole("button", { name: question }));
        expect(box()).toHaveValue(question);
        expect(send).not.toHaveBeenCalled();
    });

    it("switches the examples off, like the question box, when the day's allowance is used up", async () => {
        quota = { limit: 20, used: 20, remaining: 0, resets_at: "2026-12-15T21:00:00Z" };
        renderWithIntl(<ChatApp detail={null} conversations={[]} />);
        expect(box()).toBeDisabled();
        for (const text of Object.values(messages.chat.empty.examples)) {
            expect(screen.getByRole("button", { name: text })).toBeDisabled();
        }
        await userEvent.click(screen.getByRole("button", { name: question }));
        expect(box()).toHaveValue("");
        expect(send).not.toHaveBeenCalled();
    });

    it("switches the examples off while an answer is on its way", () => {
        busy = true;
        renderWithIntl(<ChatApp detail={null} conversations={[]} />);
        expect(screen.getByRole("button", { name: question })).toBeDisabled();
    });
});
