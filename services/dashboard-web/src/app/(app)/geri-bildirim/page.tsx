import { getMe } from "@hukuk/web-core/api/me";
import { createServerApi } from "@hukuk/web-core/api/server";
import { settle } from "@hukuk/web-core/api/settle";
import { getTranslations } from "next-intl/server";
import { Suspense } from "react";

import { FeedbackFilters } from "@/components/feedback/feedback-filters";
import { FeedbackNoAccess } from "@/components/feedback/feedback-no-access";
import { FeedbackResults } from "@/components/feedback/feedback-results";
import { FeedbackSummaryResult } from "@/components/feedback/feedback-summary";
import { QueueSkeleton } from "@/components/review-queue/queue-skeleton";
import {
    FEEDBACK_PAGE_SIZE,
    feedbackApiFilter,
    feedbackHref,
    parseFeedbackParams,
} from "@/lib/feedback";

export default async function FeedbackPage({
    searchParams,
}: {
    searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
    const params = parseFeedbackParams(await searchParams);
    const t = await getTranslations("feedback");
    const me = await getMe();
    // The API is the check (403 for anyone but an admin); this only spares a reviewer the calls.
    const isAdmin = me.role === "admin";
    const filter = feedbackApiFilter(params);
    const api = isAdmin ? await createServerApi() : null;
    const list = api
        ? settle(
              api.GET("/admin/feedback", {
                  params: { query: { ...filter, limit: FEEDBACK_PAGE_SIZE } },
              }),
              "GET /admin/feedback",
          )
        : null;
    const summary = api
        ? settle(
              api.GET("/admin/feedback/summary", { params: { query: filter } }),
              "GET /admin/feedback/summary",
          )
        : null;

    return (
        <main className="grid grid-cols-1 gap-6 p-4 md:p-6 lg:p-8">
            <header>
                <h1 className="text-xl font-semibold text-ink">{t("title")}</h1>
                {isAdmin ? <p className="mt-1 text-sm text-ink-2">{t("subtitle")}</p> : null}
            </header>
            {list && summary ? (
                <>
                    <Suspense key={`summary-${feedbackHref(params)}`} fallback={null}>
                        <FeedbackSummaryResult summary={summary} />
                    </Suspense>
                    <FeedbackFilters />
                    <Suspense key={feedbackHref(params)} fallback={<QueueSkeleton />}>
                        <FeedbackResults params={params} list={list} />
                    </Suspense>
                </>
            ) : (
                <FeedbackNoAccess />
            )}
        </main>
    );
}
