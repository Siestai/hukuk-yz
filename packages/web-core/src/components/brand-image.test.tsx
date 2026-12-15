// @vitest-environment node
import { describe, expect, it } from "vitest";

import { BRAND_CACHE_CONTROL, brandIcoResponse, brandIconResponse } from "./brand-image";

describe("brand image caching", () => {
    it("is one day, public, not immutable (the URLs have no content hash)", () => {
        expect(BRAND_CACHE_CONTROL).toBe("public, max-age=86400");
    });

    it("sends the policy with the PNG icons", () => {
        const response = brandIconResponse(192);
        expect(response.headers.get("Cache-Control")).toBe(BRAND_CACHE_CONTROL);
        expect(response.headers.get("Content-Type")).toBe("image/png");
    });

    it("sends the policy with favicon.ico", async () => {
        const response = await brandIcoResponse();
        expect(response.headers.get("Cache-Control")).toBe(BRAND_CACHE_CONTROL);
        expect(response.headers.get("Content-Type")).toBe("image/x-icon");
    });
});
