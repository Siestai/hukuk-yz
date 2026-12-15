import { useTranslations } from "next-intl";

import { useResetTime } from "./use-reset-time";

/** Turns an API error code (or the BFF's `upstream_unavailable`) into its translated message. */
export function useErrorMessage() {
    const t = useTranslations("errors");
    const resetTime = useResetTime();
    return (code: string | undefined, params: Record<string, unknown> = {}): string => {
        switch (code) {
            case "unauthorized":
                return t("unauthorized");
            case "session_expired":
                return t("session_expired");
            case "unsupported_media_type":
                return t("unsupported_media_type");
            case "method_not_allowed":
                return t("method_not_allowed");
            case "statute_not_found":
                return t("statute_not_found");
            case "file_not_previewable":
                return t("file_not_previewable");
            case "http_error":
                return t("http_error");
            case "internal_error":
                return t("internal_error");
            case "too_many_attempts": {
                const seconds = Number(params.retry_after);
                return t("too_many_attempts", {
                    minutes: Math.max(1, Math.ceil(Number.isFinite(seconds) ? seconds / 60 : 1)),
                });
            }
            case "waitlist_rate_limited": {
                const seconds = Number(params.retry_after);
                return t("waitlist_rate_limited", {
                    minutes: Math.max(1, Math.ceil(Number.isFinite(seconds) ? seconds / 60 : 1)),
                });
            }
            case "invite_invalid":
                return t("invite_invalid");
            case "invite_not_applicable":
                return t("invite_not_applicable");
            case "cannot_deactivate_self":
                return t("cannot_deactivate_self");
            case "last_admin":
                return t("last_admin");
            case "waitlist_closed":
                return t("waitlist_closed");
            case "waitlist_version_mismatch":
                return t("waitlist_version_mismatch");
            case "validation_error":
                return t("validation_error");
            case "review_conflict":
                return t("review_conflict");
            case "decision_conflict":
                return t("decision_conflict");
            case "bulk_count_changed":
                return t("bulk_count_changed");
            case "bulk_no_progress":
                return t("bulk_no_progress");
            case "bulk_band_not_allowed":
                return t("bulk_band_not_allowed");
            case "extraction_not_found":
                return t("extraction_not_found");
            case "forbidden":
                return t("forbidden");
            case "payload_too_large":
                return t("payload_too_large");
            case "file_not_found":
                return t("file_not_found");
            case "invalid_file":
                return t("invalid_file");
            case "duplicate_file":
                return t("duplicate_file");
            case "file_too_large":
                return t("file_too_large");
            case "unsupported_file_type":
                return t("unsupported_file_type");
            case "file_store_unavailable":
                return t("file_store_unavailable");
            case "file_version_conflict":
                return t("file_version_conflict");
            case "scan_in_progress":
                return t("scan_in_progress");
            case "file_not_pending":
                return t("file_not_pending");
            case "file_not_approved":
                return t("file_not_approved");
            case "file_approved":
                return t("file_approved");
            case "file_has_newer_version":
                return t("file_has_newer_version");
            case "file_processed":
                return t("file_processed");
            case "invalid_date":
                return t("invalid_date");
            case "invalid_response":
                return t("invalid_response");
            case "not_found":
                return t("not_found");
            case "answer_not_verified":
                return t("answer_not_verified");
            case "chat_daily_limit":
                return t("chat_daily_limit", { time: resetTime(params.resets_at) });
            case "terms_not_accepted":
                return t("terms_not_accepted");
            case "terms_version_mismatch":
                return t("terms_version_mismatch");
            case "pin_limit":
                return t("pin_limit");
            case "chat_unavailable":
                return t("chat_unavailable");
            case "chat_no_fixture":
                return t("chat_no_fixture");
            case "clarification_not_pending":
                return t("clarification_not_pending");
            case "upstream_unavailable":
                return t("upstream_unavailable");
            default:
                return t("generic");
        }
    };
}
