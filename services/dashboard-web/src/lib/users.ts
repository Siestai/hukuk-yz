import type { createApiClient } from "@hukuk/web-core/api/client";
import type { components } from "@hukuk/web-core/api/schema";
import { unwrap } from "@hukuk/web-core/api/unwrap";

export type AdminUser = components["schemas"]["AdminUserOut"];
export type UserList = components["schemas"]["AdminUserListResponse"];
export type InviteResponse = components["schemas"]["InviteResponse"];
export type InviteRowResult = components["schemas"]["InviteRowResult"];
export type InviteRole = components["schemas"]["InviteRequest"]["role"];

export const INVITE_ROLES = ["user", "reviewer"] as const satisfies readonly InviteRole[];
export const MAX_INVITE_ROWS = 50;
export const INVITE_ROW_STATUSES = [
    "created",
    "exists",
    "invalid",
] as const satisfies readonly InviteRowResult["status"][];

/** What the badge of a user says: a switched-off account first, then the state of the invitation. */
export const USER_BADGES = ["pending", "expired", "active", "inactive"] as const;
export type UserBadge = (typeof USER_BADGES)[number];

export function userBadge(user: AdminUser): UserBadge {
    if (!user.is_active) return "inactive";
    if (user.invite_status === "pending" || user.invite_status === "expired") {
        return user.invite_status;
    }
    return "active";
}

/** A new link makes sense for an active account that has not chosen a password yet. */
export const canReinvite = (user: AdminUser): boolean =>
    user.is_active && (user.invite_status === "pending" || user.invite_status === "expired");

export type InviteLine = { email: string; display_name: string };
export type InviteDraft = {
    rows: InviteLine[];
    /** Lines that are not `e-posta, Ad Soyad`, with their 1-based number in the text. */
    invalid: { line: number; text: string }[];
};

// The same sanity check as the API's (one "@", no spaces, a dot in the domain); the API decides.
const EMAIL = /^[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+$/;
const MIN_NAME = 2;
const MAX_NAME = 120;
const MAX_EMAIL = 254;

/** Reads the invitation text: one person per line, `e-posta, Ad Soyad` split by a tab or the first comma. */
export function parseInviteLines(text: string): InviteDraft {
    const draft: InviteDraft = { rows: [], invalid: [] };
    text.split(/\r?\n/).forEach((raw, index) => {
        const line = raw.trim();
        if (!line) return;
        const cut = line.includes("\t") ? line.indexOf("\t") : line.indexOf(",");
        const email = (cut < 0 ? line : line.slice(0, cut)).trim().toLocaleLowerCase("en");
        const name = cut < 0 ? "" : line.slice(cut + 1).trim();
        const ok =
            email.length <= MAX_EMAIL &&
            EMAIL.test(email) &&
            name.length >= MIN_NAME &&
            name.length <= MAX_NAME;
        if (ok) draft.rows.push({ email, display_name: name });
        else draft.invalid.push({ line: index + 1, text: line });
    });
    return draft;
}

/** `Ad Soyad <e-posta>: bağlantı` for every row that got a link (the "copy all" text). */
export function allLinksText(items: readonly InviteRowResult[]): string {
    return items
        .filter((item) => item.invite_url)
        .map((item) => `${item.display_name} <${item.email}>: ${item.invite_url}`)
        .join("\n");
}

type Api = ReturnType<typeof createApiClient>;

// The API takes an unsafe request from a session cookie only as JSON (the CSRF rule); these two
// have no body, so the header is set by hand (as the logout button does).
const JSON_HEADERS = { "Content-Type": "application/json" };

export function inviteUsers(api: Api, items: InviteLine[], role: InviteRole) {
    return unwrap(api.POST("/admin/users/invite", { body: { items, role } }));
}

export function reinviteUser(api: Api, id: string) {
    return unwrap(
        api.POST("/admin/users/{user_id}/reinvite", {
            params: { path: { user_id: id } },
            headers: JSON_HEADERS,
        }),
    );
}

export function deactivateUser(api: Api, id: string) {
    return unwrap(
        api.POST("/admin/users/{user_id}/deactivate", {
            params: { path: { user_id: id } },
            headers: JSON_HEADERS,
        }),
    );
}
