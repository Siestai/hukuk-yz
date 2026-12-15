import { describe, expect, it } from "vitest";

import { brandMetadata, SITE_URL } from "./brand-metadata";

describe("brandMetadata", () => {
    const metadata = brandMetadata({ name: "Glarus", description: "Tek cümle." });

    it("carries title, description and application name", () => {
        expect(metadata).toMatchObject({
            title: "Glarus",
            description: "Tek cümle.",
            applicationName: "Glarus",
        });
    });

    it("has Open Graph and Twitter card data in Turkish", () => {
        expect(metadata.openGraph).toMatchObject({
            title: "Glarus",
            description: "Tek cümle.",
            siteName: "Glarus",
            locale: "tr_TR",
            type: "website",
        });
        expect(metadata.twitter).toMatchObject({ card: "summary_large_image" });
    });

    it("resolves relative URLs against the public host", () => {
        expect(String(metadata.metadataBase)).toBe(`${SITE_URL}/`);
    });
});
