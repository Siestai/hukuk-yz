import { describe, expect, it } from "vitest";

import { BRAND_COLORS } from "./brand-colors";
import { brandManifest } from "./brand-manifest";

describe("brandManifest", () => {
    const manifest = brandManifest({ name: "Glarus", shortName: "Glarus", description: "Tanım" });

    it("is a standalone app that starts at the root, in the Gece colors", () => {
        expect(manifest).toMatchObject({
            name: "Glarus",
            short_name: "Glarus",
            description: "Tanım",
            start_url: "/",
            display: "standalone",
            background_color: BRAND_COLORS.bg,
            theme_color: BRAND_COLORS.bg,
        });
    });

    it("lists the 192 and 512 px PNG icons", () => {
        expect(manifest.icons).toEqual([
            { src: "/brand-icon/192", sizes: "192x192", type: "image/png" },
            { src: "/brand-icon/512", sizes: "512x512", type: "image/png" },
        ]);
    });
});
