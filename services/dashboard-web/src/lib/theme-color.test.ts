import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { THEME_COLORS } from "./theme-color";

const css = readFileSync(join(import.meta.dirname, "../app/globals.css"), "utf8");
const [dark, light] = css.split("@media (prefers-color-scheme: light)");
const surfaceOf = (block: string | undefined) =>
    /^\s*--surface:\s*(#[0-9a-f]{3,8})\s*;/im.exec(block ?? "")?.[1];

describe("THEME_COLORS", () => {
    it("are the --surface tokens of the dashboard theme, the color of the mobile top bar", () => {
        expect(THEME_COLORS.map((entry) => entry.color)).toEqual([
            surfaceOf(dark),
            surfaceOf(light),
        ]);
    });
});
