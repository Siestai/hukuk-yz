"use client";

import { Button, Input, Label, Select } from "@hukuk/ui";
import { useRouter, useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { useId } from "react";

import { FilterShell } from "@/components/review-queue/filter-shell";
import {
    activeFeedbackFilters,
    FEEDBACK_KINDS,
    FEEDBACK_RATINGS,
    feedbackHref,
    type FeedbackParams,
    parseFeedbackParams,
} from "@/lib/feedback";

/** Rating, kind and dates of the feedback list; the state lives in the URL, a bad value is ignored. */
export function FeedbackFilters() {
    const t = useTranslations("feedback");
    const router = useRouter();
    const params = parseFeedbackParams(useSearchParams());
    const ids = { rating: useId(), kind: useId(), since: useId(), until: useId() };
    const active = activeFeedbackFilters(params);
    const go = (change: Partial<FeedbackParams>) =>
        router.push(feedbackHref({ ...params, ...change }));

    return (
        <FilterShell active={active}>
            <div className="grid gap-1.5 md:w-44">
                <Label htmlFor={ids.rating}>{t("filters.rating")}</Label>
                <Select
                    id={ids.rating}
                    value={params.rating ?? ""}
                    onChange={(event) =>
                        go({ rating: FEEDBACK_RATINGS.find((r) => r === event.target.value) })
                    }
                >
                    <option value="">{t("filters.allRatings")}</option>
                    {FEEDBACK_RATINGS.map((rating) => (
                        <option key={rating} value={rating}>
                            {t(`ratings.${rating}`)}
                        </option>
                    ))}
                </Select>
            </div>
            <div className="grid gap-1.5 md:w-48">
                <Label htmlFor={ids.kind}>{t("filters.kind")}</Label>
                <Select
                    id={ids.kind}
                    value={params.kind ?? ""}
                    onChange={(event) =>
                        go({ kind: FEEDBACK_KINDS.find((k) => k === event.target.value) })
                    }
                >
                    <option value="">{t("filters.allKinds")}</option>
                    {FEEDBACK_KINDS.map((kind) => (
                        <option key={kind} value={kind}>
                            {t(`kinds.${kind}`)}
                        </option>
                    ))}
                </Select>
            </div>
            <div className="grid gap-1.5 md:w-44">
                <Label htmlFor={ids.since}>{t("filters.since")}</Label>
                <Input
                    id={ids.since}
                    type="date"
                    value={params.since ?? ""}
                    max={params.until}
                    onChange={(event) => go({ since: event.target.value || undefined })}
                />
            </div>
            <div className="grid gap-1.5 md:w-44">
                <Label htmlFor={ids.until}>{t("filters.until")}</Label>
                <Input
                    id={ids.until}
                    type="date"
                    value={params.until ?? ""}
                    min={params.since}
                    onChange={(event) => go({ until: event.target.value || undefined })}
                />
            </div>
            {active > 0 ? (
                <Button type="button" variant="ghost" onClick={() => router.push(feedbackHref({}))}>
                    {t("filters.clear")}
                </Button>
            ) : null}
        </FilterShell>
    );
}
