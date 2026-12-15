import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { BRAND_COLORS } from "./brand-colors";

// Both apps carry the same dark Gece values (the dashboard's globals.css says so).
const apps = ["web", "dashboard-web"];
const darkBlock = (app: string) =>
    readFileSync(
        join(import.meta.dirname, `../../../../services/${app}/src/app/globals.css`),
        "utf8",
    ).split("@media (prefers-color-scheme: light)")[0] ?? "";
const token = (css: string, name: string) =>
    new RegExp(`^\\s*--${name}:\\s*(#[0-9a-f]{3,8})\\s*;`, "im").exec(css)?.[1];

describe("BRAND_COLORS", () => {
    it.each(apps)("are the dark tokens of %s", (app) => {
        const css = darkBlock(app);
        expect(BRAND_COLORS).toEqual({
            bg: token(css, "bg"),
            ink: token(css, "ink-inv"),
            ink2: token(css, "ink-2"),
            navy: token(css, "navy"),
            primary: token(css, "primary-bright"),
        });
    });
});

describe("icon.svg", () => {
    // The SVG icon cannot import the module, so its hex values are checked against it instead.
    it.each(apps)("of %s uses only BRAND_COLORS values", (app) => {
        const svg = readFileSync(
            join(import.meta.dirname, `../../../../services/${app}/src/app/icon.svg`),
            "utf8",
        );
        const hexes = [...svg.matchAll(/#[0-9a-f]{3,8}\b/gi)].map((m) => m[0].toLowerCase());
        expect(hexes.length).toBeGreaterThan(0);
        const allowed = Object.values(BRAND_COLORS) as string[];
        for (const hex of hexes) expect(allowed, hex).toContain(hex);
        // The mark: square `ink`, letter `navy`, dot `primary`.
        expect(svg).toContain(`fill="${BRAND_COLORS.ink}"`);
        expect(svg).toContain(`fill="${BRAND_COLORS.navy}"`);
        expect(svg).toContain(`fill="${BRAND_COLORS.primary}"`);
    });
});
