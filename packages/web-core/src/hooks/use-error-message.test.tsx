import { renderHook } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import type { ReactNode } from "react";
import { describe, expect, it } from "vitest";

import messages from "../../messages/tr.json";
import openapi from "../../openapi.json";
import { formats, timeZone } from "../i18n/formats";
import { useErrorMessage } from "./use-error-message";

/** Every code the API can return, read from the generated schema, so a new code fails here. */
const API_CODES = openapi.components.schemas.ErrorCode.enum;
/** Codes the web layer adds itself (the BFF, a bulk loop, a chat whose session ended). */
const CLIENT_CODES = [
    "upstream_unavailable",
    "invalid_response",
    "payload_too_large",
    "session_expired",
    "bulk_no_progress",
];

function wrapper({ children }: { children: ReactNode }) {
    return (
        <NextIntlClientProvider
            locale="tr"
            messages={messages}
            formats={formats}
            timeZone={timeZone}
        >
            {children}
        </NextIntlClientProvider>
    );
}

const message = (code: string | undefined, params: Record<string, unknown> = {}) =>
    renderHook(() => useErrorMessage(), { wrapper }).result.current(code, params);

describe("useErrorMessage", () => {
    it.each([...API_CODES, ...CLIENT_CODES])(
        "has its own Turkish message for %s, not the generic one",
        (code) => {
            const text = message(code, { retry_after: 120, resets_at: "2026-12-15T21:00:00Z" });
            expect(text).not.toBe(messages.errors.generic);
            expect(text.length).toBeGreaterThan(10);
            // No status numbers, no English, no message key left over.
            expect(text).not.toMatch(/\b\d{3}\b|network|error|failed|\berrors\./i);
            expect(text).not.toContain("{");
        },
    );

    it("has a Turkish message for the generic code itself, without status numbers or English", () => {
        const text = message("generic");
        expect(text).toBe(messages.errors.generic);
        expect(text.length).toBeGreaterThan(10);
        expect(text).not.toMatch(/\b\d{3}\b|network|error|failed|\berrors\./i);
        expect(text).toContain("yöneticinize");
    });

    it("falls back to the generic message for an unknown or missing code", () => {
        expect(message("something_new")).toBe(messages.errors.generic);
        expect(message(undefined)).toBe(messages.errors.generic);
    });

    it("tells the user what to do in the cases that come up in the chat", () => {
        expect(message("chat_daily_limit", { resets_at: "2026-12-15T21:00:00Z" })).toBe(
            "Günlük soru sınırınız doldu. Yarın 00:00'da yenilenir.",
        );
        expect(message("session_expired")).toContain("tekrar giriş yapın");
        expect(message("terms_not_accepted")).toContain("Sayfayı yenileyin");
        expect(message("internal_error")).toContain("tekrar deneyin");
        expect(message("upstream_unavailable")).toContain("tekrar deneyin");
        expect(message("forbidden")).toContain("yöneticinize");
    });
});
