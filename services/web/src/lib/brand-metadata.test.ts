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

    it("takes the title of the page when it has one and keeps the brand as the site name", () => {
        const page = brandMetadata({ name: "Glarus", description: "Tek cümle.", title: "Tanıtım" });
        expect(page.title).toBe("Tanıtım");
        expect(page.openGraph).toMatchObject({ title: "Tanıtım", siteName: "Glarus" });
        expect(page.twitter).toMatchObject({ title: "Tanıtım" });
        expect(page.applicationName).toBe("Glarus");
    });

    it("resolves relative URLs against the public host", () => {
        expect(String(metadata.metadataBase)).toBe(`${SITE_URL}/`);
    });
});
