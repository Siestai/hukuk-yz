// @vitest-environment node
import { describe, expect, it } from "vitest";

import config from "../next.config";

describe("response headers", () => {
    const rules = async () => (await config.headers?.()) ?? [];
    const policy = (headers: { key: string; value: string }[]) =>
        headers.find((h) => h.key === "Referrer-Policy")?.value;

    it("sends no referrer from an invitation link page, and sets it after the general rule", async () => {
        const all = await rules();
        const general = all.findIndex((r) => r.source === "/:path*");
        const invite = all.findIndex((r) => r.source === "/davet/:path*");
        expect(general).toBeGreaterThanOrEqual(0);
        expect(invite).toBeGreaterThan(general);
        expect(policy(all[invite]?.headers ?? [])).toBe("no-referrer");
    });

    it("keeps the same-origin policy for the other pages", async () => {
        const general = (await rules()).find((r) => r.source === "/:path*");
        expect(policy(general?.headers ?? [])).toBe("same-origin");
    });
});
