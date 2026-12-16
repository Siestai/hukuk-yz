import { Card, CardContent } from "@hukuk/ui";
import type { Settled } from "@hukuk/web-core/api/settle";
import Link from "next/link";
import { useTranslations } from "next-intl";

import { QueueError } from "@/components/review-queue/queue-error";
import {
    activeFeedbackFilters,
    feedbackHref,
    type FeedbackList as FeedbackPage,
    type FeedbackParams,
} from "@/lib/feedback";
import { FeedbackList } from "./feedback-list";

function FeedbackEmpty({ filtered }: { filtered: boolean }) {
    const t = useTranslations("feedback.empty");
    return (
        <Card>
            <CardContent className="grid justify-items-center gap-3 p-10 text-center">
                <p className="text-ink">{filtered ? t("filtered") : t("none")}</p>
                {filtered ? (
                    <Link
                        href={feedbackHref({})}
                        className="inline-flex items-center text-sm font-medium text-primary underline pointer-coarse:min-h-11"
                    >
                        {t("clear")}
                    </Link>
                ) : null}
            </CardContent>
        </Card>
    );
}

/** The first page of the feedback, or why there is none; waits for it inside a Suspense boundary. */
export async function FeedbackResults({
    params,
    list,
}: {
    params: FeedbackParams;
    list: Promise<Settled<FeedbackPage>>;
}) {
    const result = await list;
    if (result.error) return <QueueError code={result.error.code} params={result.error.params} />;
    if (result.data.items.length === 0) {
        return <FeedbackEmpty filtered={activeFeedbackFilters(params) > 0} />;
    }
    return <FeedbackList first={result.data} params={params} />;
}
