// @vitest-environment node
import { NextRequest } from "next/server";
import { describe, expect, it } from "vitest";

import { config, proxy } from "./proxy";

describe("proxy", () => {
    // Next calls the proxy with `(request, event)`; the event must not reach authProxy's
    // `publicPaths` (it did, and every page answered 500). A plain object stands in for the event.
    const call = (path: string, cookie?: string) => {
        const request = new NextRequest(`https://dash.example.test${path}`, {
            headers: cookie ? { cookie } : {},
        });
        const event = { waitUntil: () => {} };
        return (proxy as (r: NextRequest, e: unknown) => Response)(request, event);
    };

    it("sends a signed-out visitor of / to /giris", () => {
        const response = call("/");
        expect(response.status).toBe(307);
        expect(response.headers.get("location")).toBe("https://dash.example.test/giris");
    });

    it("has no landing page: a signed-out visitor of /tanitim goes to /giris with ?next=", () => {
        const response = call("/tanitim");
        expect(response.headers.get("location")).toBe(
            "https://dash.example.test/giris?next=%2Ftanitim",
        );
    });

    it("lets a signed-in user through to a page", () => {
        const response = call("/dosyalar", "hukuk_session=x");
        expect(response.headers.get("location")).toBeNull();
        expect(response.headers.get("Content-Security-Policy")).toContain("nonce-");
    });
});

describe("proxy matcher", () => {
    // Next compiles `source` with path-to-regexp and anchors it, so a negative lookahead excludes
    // exactly the listed paths. This mirrors that: the pattern in an anchored RegExp.
    const source = (config.matcher[0] as { source: string }).source;
    const matches = (path: string) => new RegExp(`^${source}$`).test(path);

    it("skips /healthz but not /healthz/x or pages", () => {
        expect(matches("/healthz")).toBe(false);
        expect(matches("/healthz/x")).toBe(true);
        expect(matches("/giris")).toBe(true);
        expect(matches("/")).toBe(true);
    });

    it("skips the API proxy and static assets", () => {
        expect(matches("/api/auth/me")).toBe(false);
        expect(matches("/_next/static/a.css")).toBe(false);
        expect(matches("/favicon.ico")).toBe(false);
    });

    it.each([
        "/opengraph-image",
        "/apple-icon",
        "/icon.svg",
        "/manifest.webmanifest",
        "/brand-icon/192",
        "/brand-icon/512",
        "/favicon.ico",
    ])("skips the brand file %s", (path) => {
        expect(matches(path)).toBe(false);
    });

    it.each([
        "/opengraph-image-x",
        "/apple-iconfoo",
        "/icon.svgx",
        "/brand-icon",
        "/brand-icon/",
        "/brand-icon/256",
        "/brand-icon/192/x",
        "/manifest.webmanifestx",
        "/favicon.icox",
    ])("sends %s through the proxy (auth and CSP)", (path) => {
        expect(matches(path)).toBe(true);
    });
});
