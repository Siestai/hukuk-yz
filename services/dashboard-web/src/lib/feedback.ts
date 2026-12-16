import type { createApiClient } from "@hukuk/web-core/api/client";
import type { components } from "@hukuk/web-core/api/schema";
import { unwrap } from "@hukuk/web-core/api/unwrap";
import { oneOf, pick, type RawParams } from "@/lib/queue-params";

export type FeedbackItem = components["schemas"]["FeedbackAdminItem"];
export type FeedbackList = components["schemas"]["FeedbackAdminList"];
export type FeedbackSummary = components["schemas"]["FeedbackSummary"];
export type FeedbackKind = components["schemas"]["FeedbackKindCount"]["kind"];
export type FeedbackRating = "up" | "down" | "none";

export const FEEDBACK_RATINGS = ["up", "down", "none"] as const satisfies readonly FeedbackRating[];
export const FEEDBACK_KINDS = [
    "wrong_source",
    "wrong_conclusion",
    "missing",
    "unclear",
    "other",
] as const satisfies readonly FeedbackKind[];

export const FEEDBACK_PAGE_SIZE = 50;
/** The comment shown in a row before it is opened. */
export const COMMENT_PREVIEW_CHARS = 120;
// Türkiye has been on UTC+3 all year since 2016; a day of the filter starts at its midnight.
const TURKEY_OFFSET = "+03:00";
const DAY_MS = 24 * 60 * 60 * 1000;

/** The filters of the screen, as the URL carries them (`degerlendirme`, `tur`, `baslangic`, `bitis`). */
export type FeedbackParams = {
    rating?: FeedbackRating;
    kind?: FeedbackKind;
    /** `YYYY-MM-DD`, a day in Türkiye. */
    since?: string;
    until?: string;
};

function parseDay(value: string | undefined): string | undefined {
    if (!value || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return undefined;
    const date = new Date(`${value}T00:00:00Z`);
    return Number.isNaN(date.getTime()) || date.toISOString().slice(0, 10) !== value
        ? undefined
        : value;
}

/** Reads the filters from the URL; a value that is not one of ours is left out. */
export function parseFeedbackParams(raw: RawParams): FeedbackParams {
    return {
        rating: oneOf(FEEDBACK_RATINGS, pick(raw, "degerlendirme")),
        kind: oneOf(FEEDBACK_KINDS, pick(raw, "tur")),
        since: parseDay(pick(raw, "baslangic")),
        until: parseDay(pick(raw, "bitis")),
    };
}

export function feedbackHref(params: FeedbackParams): string {
    const query = new URLSearchParams();
    if (params.rating) query.set("degerlendirme", params.rating);
    if (params.kind) query.set("tur", params.kind);
    if (params.since) query.set("baslangic", params.since);
    if (params.until) query.set("bitis", params.until);
    const text = query.toString();
    return text ? `/geri-bildirim?${text}` : "/geri-bildirim";
}

export const activeFeedbackFilters = (params: FeedbackParams): number =>
    [params.rating, params.kind, params.since, params.until].filter(Boolean).length;

/** The API filter of the URL filters: the start of the first day to the start of the day after the last. */
export function feedbackApiFilter(params: FeedbackParams) {
    const start = (day: string) => new Date(`${day}T00:00:00${TURKEY_OFFSET}`);
    return {
        rating: params.rating,
        kind: params.kind,
        since: params.since ? start(params.since).toISOString() : undefined,
        until: params.until
            ? new Date(start(params.until).getTime() + DAY_MS).toISOString()
            : undefined,
    };
}

/** `GET /admin/feedback`: the page after `cursor` (the first without one); throws an `ApiFailure`. */
export function loadFeedback(
    api: ReturnType<typeof createApiClient>,
    params: FeedbackParams,
    cursor?: string,
) {
    return unwrap(
        api.GET("/admin/feedback", {
            params: { query: { ...feedbackApiFilter(params), limit: FEEDBACK_PAGE_SIZE, cursor } },
        }),
    );
}

export function shortComment(comment: string): string {
    const text = comment.trim().replace(/\s+/g, " ");
    return text.length > COMMENT_PREVIEW_CHARS
        ? `${text.slice(0, COMMENT_PREVIEW_CHARS).trimEnd()}…`
        : text;
}
