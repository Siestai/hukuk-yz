// @vitest-environment node
import { NextRequest } from "next/server";
import { describe, expect, it } from "vitest";

import { config as dashboardConfig } from "../../dashboard-web/src/proxy";
import { config, proxy } from "./proxy";

describe("proxy", () => {
    const call = (path: string, cookie?: string) =>
        proxy(
            new NextRequest(`https://chat.example.test${path}`, {
                headers: cookie ? { cookie } : {},
            }),
        );
    const location = (response: Response) => response.headers.get("location");

    it("sends a visitor without a session who opens / to the landing page", () => {
        const response = call("/");
        expect(response.status).toBe(307);
        expect(location(response)).toBe("https://chat.example.test/tanitim");
    });

    it("leaves / to the chat for a signed-in user", () => {
        const response = call("/", "hukuk_session=x");
        expect(response.status).toBe(200);
        expect(location(response)).toBeNull();
    });

    it("opens the landing page and the legal texts without a session, and for a signed-in user", () => {
        for (const path of ["/tanitim", "/kvkk", "/kullanim-sartlari"]) {
            for (const cookie of [undefined, "hukuk_session=x"]) {
                expect(location(call(path, cookie)), `${path} ${cookie}`).toBeNull();
            }
        }
    });

    it("opens the invitation link page without a session, and only below /davet/", () => {
        expect(location(call("/davet/abc123"))).toBeNull();
        for (const path of ["/davet", "/davetx"]) {
            expect(location(call(path))).toBe(
                `https://chat.example.test/giris?next=${encodeURIComponent(path)}`,
            );
        }
    });

    it("still sends every other page without a session to /giris", () => {
        expect(location(call("/konusmalar/abc"))).toBe(
            "https://chat.example.test/giris?next=%2Fkonusmalar%2Fabc",
        );
        expect(location(call("/onay"))).toBe("https://chat.example.test/giris?next=%2Fonay");
        expect(location(call("/tanitim/x"))).toBe(
            "https://chat.example.test/giris?next=%2Ftanitim%2Fx",
        );
    });
});

describe("proxy matcher", () => {
    // Next requires literal config in each entrypoint for static analysis. The dashboard's
    // proxy.test.ts checks the matching behavior; this prevents the two literals drifting.
    it("uses the same static matcher as the dashboard", () => {
        expect(config).toEqual(dashboardConfig);
    });

    // Next compiles `source` with path-to-regexp and anchors it; this mirrors that.
    const source = (config.matcher[0] as { source: string }).source;
    const matches = (path: string) => new RegExp(`^${source}$`).test(path);

    it.each([
        "/opengraph-image",
        "/apple-icon",
        "/icon.svg",
        "/manifest.webmanifest",
        "/brand-icon/192",
        "/brand-icon/512",
        "/favicon.ico",
        "/healthz",
        "/api/auth/me",
    ])("skips %s", (path) => {
        expect(matches(path)).toBe(false);
    });

    it.each([
        "/opengraph-image-x",
        "/apple-iconfoo",
        "/icon.svgx",
        "/brand-icon",
        "/brand-icon/256",
        "/favicon.icox",
        "/healthz/x",
        "/",
        "/giris",
        "/kvkk",
    ])("sends %s through the proxy (auth and CSP)", (path) => {
        expect(matches(path)).toBe(true);
    });
});
