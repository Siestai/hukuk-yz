import { describe, expect, it, vi } from "vitest";

import {
    isWaitlistStatus,
    parseWaitlistPage,
    updateWaitlistStatus,
    waitlistApiQuery,
    waitlistListHref,
} from "./waitlist";

describe("the waitlist page in the URL", () => {
    it("reads the page, and anything unknown is the first", () => {
        expect(parseWaitlistPage({ page: "3" })).toBe(3);
        for (const page of ["0", "-1", "x", "", "1.5"]) {
            expect(parseWaitlistPage({ page })).toBe(1);
        }
        expect(parseWaitlistPage({})).toBe(1);
    });

    it("links the first page without a query and asks the API by offset", () => {
        expect(waitlistListHref(1)).toBe("/bekleme-listesi");
        expect(waitlistListHref(3)).toBe("/bekleme-listesi?page=3");
        expect(waitlistApiQuery(1)).toEqual({ limit: 25, offset: 0 });
        expect(waitlistApiQuery(3)).toEqual({ limit: 25, offset: 50 });
    });
});

describe("the status", () => {
    it("knows the three statuses only", () => {
        expect(["new", "invited", "declined"].every(isWaitlistStatus)).toBe(true);
        expect(isWaitlistStatus("deleted")).toBe(false);
    });

    it("is changed with a PATCH to the entry", async () => {
        const patch = vi.fn().mockResolvedValue({ data: { id: "x", status: "invited" } });
        await updateWaitlistStatus({ PATCH: patch } as never, "x", "invited");
        expect(patch).toHaveBeenCalledWith("/admin/waitlist/{entry_id}", {
            params: { path: { entry_id: "x" } },
            body: { status: "invited" },
        });
    });
});
