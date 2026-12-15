// @vitest-environment node
import { describe, expect, it } from "vitest";

import { config as dashboardConfig } from "../../dashboard-web/src/proxy";
import { config } from "./proxy";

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
