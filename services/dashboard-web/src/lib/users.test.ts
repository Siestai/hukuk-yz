import { describe, expect, it, vi } from "vitest";

import { activeUser, pendingUser } from "@/test/users-fixtures";
import {
    allLinksText,
    canReinvite,
    deactivateUser,
    inviteUsers,
    MAX_INVITE_ROWS,
    parseInviteLines,
    reinviteUser,
    userBadge,
} from "./users";

describe("parseInviteLines", () => {
    it("reads e-mail and name split by a comma or a tab, lower-casing the e-mail", () => {
        const { rows, invalid } = parseInviteLines(
            "Ayse@Example.test, Ayşe Yılmaz\nmehmet@example.test\tMehmet Kaya, Dr.\n",
        );
        expect(rows).toEqual([
            { email: "ayse@example.test", display_name: "Ayşe Yılmaz" },
            { email: "mehmet@example.test", display_name: "Mehmet Kaya, Dr." },
        ]);
        expect(invalid).toEqual([]);
    });

    it("skips blank lines and numbers the bad ones by their place in the text", () => {
        const { rows, invalid } = parseInviteLines(
            "a@x.test, Ali Veli\n\nbozuk, Ali Veli\nb@x.test\nc@x.test, A\n  \nd@x.test, Veli Can",
        );
        expect(rows.map((row) => row.email)).toEqual(["a@x.test", "d@x.test"]);
        expect(invalid).toEqual([
            { line: 3, text: "bozuk, Ali Veli" },
            { line: 4, text: "b@x.test" },
            { line: 5, text: "c@x.test, A" },
        ]);
    });

    it("refuses a name that is too long", () => {
        expect(parseInviteLines(`a@x.test, ${"x".repeat(121)}`).invalid).toHaveLength(1);
        expect(parseInviteLines(`a@x.test, ${"x".repeat(120)}`).rows).toHaveLength(1);
    });

    it("is empty for an empty text", () => {
        expect(parseInviteLines("")).toEqual({ rows: [], invalid: [] });
    });

    it("keeps the row limit the API has", () => {
        expect(MAX_INVITE_ROWS).toBe(50);
    });
});

describe("the state of a user", () => {
    it("is switched off before anything else", () => {
        expect(userBadge({ ...pendingUser, is_active: false })).toBe("inactive");
    });

    it("follows the invitation while the password is not chosen, and is active after", () => {
        expect(userBadge(pendingUser)).toBe("pending");
        expect(userBadge({ ...pendingUser, invite_status: "expired" })).toBe("expired");
        expect(userBadge(activeUser)).toBe("active");
        expect(userBadge({ ...activeUser, invite_status: "none" })).toBe("active");
    });

    it("offers a new link only to an active account with no password yet", () => {
        expect(canReinvite(pendingUser)).toBe(true);
        expect(canReinvite({ ...pendingUser, invite_status: "expired" })).toBe(true);
        expect(canReinvite(activeUser)).toBe(false);
        expect(canReinvite({ ...pendingUser, is_active: false })).toBe(false);
    });
});

describe("allLinksText", () => {
    it("writes `name <e-mail>: link` for the rows that have a link", () => {
        const text = allLinksText([
            {
                email: "a@x.test",
                display_name: "Ali Veli",
                status: "created",
                invite_url: "https://h/davet/1",
            },
            { email: "b@x.test", display_name: "Bo Ba", status: "exists" },
            {
                email: "c@x.test",
                display_name: "Can Su",
                status: "created",
                invite_url: "https://h/davet/2",
            },
        ]);
        expect(text).toBe(
            "Ali Veli <a@x.test>: https://h/davet/1\nCan Su <c@x.test>: https://h/davet/2",
        );
    });
});

describe("the calls", () => {
    // The bodyless posts must say JSON: the API refuses a cookie-authenticated POST otherwise (415).
    const json = { "Content-Type": "application/json" };

    it("post to the invite, reinvite and deactivate routes", async () => {
        const POST = vi.fn().mockResolvedValue({ data: {} });
        const api = { POST } as never;
        await inviteUsers(api, [{ email: "a@x.test", display_name: "Ali Veli" }], "reviewer");
        await reinviteUser(api, "u1");
        await deactivateUser(api, "u1");
        expect(POST.mock.calls).toEqual([
            [
                "/admin/users/invite",
                {
                    body: {
                        items: [{ email: "a@x.test", display_name: "Ali Veli" }],
                        role: "reviewer",
                    },
                },
            ],
            [
                "/admin/users/{user_id}/reinvite",
                { params: { path: { user_id: "u1" } }, headers: json },
            ],
            [
                "/admin/users/{user_id}/deactivate",
                { params: { path: { user_id: "u1" } }, headers: json },
            ],
        ]);
    });
});
