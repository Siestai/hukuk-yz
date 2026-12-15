import { afterEach, describe, expect, it, vi } from "vitest";

import { supportEmail } from "./support-email";

afterEach(() => vi.unstubAllEnvs());

describe("supportEmail", () => {
    it("returns the trimmed address", () => {
        vi.stubEnv("SUPPORT_EMAIL", "  destek@example.test ");
        expect(supportEmail()).toBe("destek@example.test");
    });

    it.each([
        "",
        "   ",
        "destek",
        "a b@example.test",
        "destek@",
        "@example.test",
        "a@b.co?cc=x@y.zz",
    ])("returns null for %j", (value) => {
        vi.stubEnv("SUPPORT_EMAIL", value);
        expect(supportEmail()).toBeNull();
    });

    it("returns null when the variable is not set", () => {
        vi.stubEnv("SUPPORT_EMAIL", undefined);
        expect(supportEmail()).toBeNull();
    });
});
