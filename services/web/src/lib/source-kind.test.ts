import { describe, expect, it } from "vitest";

import { isDocument, sourceTypeKey } from "./source-kind";

describe("sourceTypeKey", () => {
    it("names a source by its kind, else by its category", () => {
        expect(sourceTypeKey({ category: "regulation", kind: "teblig" })).toBe("teblig");
        expect(sourceTypeKey({ category: "general_letter", kind: "genel_yazi" })).toBe(
            "genel_yazi",
        );
        expect(sourceTypeKey({ category: "admin_act", kind: null })).toBe("admin_act");
        expect(sourceTypeKey({ category: "statute" })).toBe("statute");
    });
});

describe("isDocument", () => {
    it("is true for regulations and general letters only", () => {
        expect(isDocument({ category: "regulation" })).toBe(true);
        expect(isDocument({ category: "general_letter" })).toBe(true);
        expect(isDocument({ category: "admin_act" })).toBe(false);
        expect(isDocument({ category: "statute" })).toBe(false);
    });
});
