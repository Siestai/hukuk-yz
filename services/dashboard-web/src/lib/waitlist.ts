import type { createApiClient } from "@hukuk/web-core/api/client";
import type { components } from "@hukuk/web-core/api/schema";
import { unwrap } from "@hukuk/web-core/api/unwrap";
import { MAX_PAGE, pick, positiveInt, type RawParams } from "@/lib/queue-params";

export type WaitlistEntry = components["schemas"]["WaitlistEntryOut"];
export type WaitlistList = components["schemas"]["WaitlistListResponse"];
export type WaitlistStatus = WaitlistEntry["status"];

export const WAITLIST_STATUSES = [
    "new",
    "invited",
    "declined",
] as const satisfies readonly WaitlistStatus[];

export const WAITLIST_PAGE_SIZE = 25;

/** Reads the page of the list from the URL; anything unknown is the first page. */
export function parseWaitlistPage(raw: RawParams): number {
    return positiveInt(pick(raw, "page"), MAX_PAGE) ?? 1;
}

export function waitlistListHref(page: number): string {
    return page > 1 ? `/bekleme-listesi?page=${page}` : "/bekleme-listesi";
}

export function waitlistApiQuery(page: number) {
    return { limit: WAITLIST_PAGE_SIZE, offset: (page - 1) * WAITLIST_PAGE_SIZE };
}

export const isWaitlistStatus = (value: string): value is WaitlistStatus =>
    (WAITLIST_STATUSES as readonly string[]).includes(value);

/** `PATCH /admin/waitlist/{id}`: answers the updated entry or throws an `ApiFailure`. */
export function updateWaitlistStatus(
    api: ReturnType<typeof createApiClient>,
    id: string,
    status: WaitlistStatus,
) {
    return unwrap(
        api.PATCH("/admin/waitlist/{entry_id}", {
            params: { path: { entry_id: id } },
            body: { status },
        }),
    );
}
