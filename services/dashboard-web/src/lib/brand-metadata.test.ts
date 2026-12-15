import { describe, expect, it } from "vitest";

import { brandMetadata } from "./brand-metadata";

describe("brandMetadata", () => {
    it("has a description and keeps the internal panel out of search engines", () => {
        expect(brandMetadata({ name: "Glarus", description: "Glarus yönetim paneli" })).toEqual({
            title: "Glarus",
            description: "Glarus yönetim paneli",
            applicationName: "Glarus",
            robots: { index: false, follow: false },
        });
    });
});
