import { Card, CardContent } from "@hukuk/ui";
import type { Settled } from "@hukuk/web-core/api/settle";
import Link from "next/link";
import { useTranslations } from "next-intl";

import { QueueError } from "@/components/review-queue/queue-error";
import { waitlistListHref, type WaitlistList } from "@/lib/waitlist";
import { WaitlistCards } from "./waitlist-cards";
import { WaitlistPagination } from "./waitlist-pagination";
import { WaitlistTable } from "./waitlist-table";

function WaitlistEmpty({ page }: { page: number }) {
    const t = useTranslations("waitlist.empty");
    return (
        <Card>
            <CardContent className="grid justify-items-center gap-3 p-10 text-center">
                <p className="text-ink">{page > 1 ? t("pastEnd") : t("none")}</p>
                {page > 1 ? (
                    <Link
                        href={waitlistListHref(1)}
                        className="inline-flex items-center text-sm font-medium text-primary underline pointer-coarse:min-h-11"
                    >
                        {t("first")}
                    </Link>
                ) : null}
            </CardContent>
        </Card>
    );
}

/** One page of the waitlist, or why there is none; waits for the list inside a Suspense boundary. */
export async function WaitlistResults({
    page,
    list,
}: {
    page: number;
    list: Promise<Settled<WaitlistList>>;
}) {
    const result = await list;
    if (result.error) return <QueueError code={result.error.code} params={result.error.params} />;
    const { items, total } = result.data;
    if (items.length === 0) return <WaitlistEmpty page={page} />;
    return (
        <>
            <div className="hidden xl:block">
                <WaitlistTable items={items} />
            </div>
            <div className="xl:hidden">
                <WaitlistCards items={items} />
            </div>
            <WaitlistPagination page={page} total={total} />
        </>
    );
}
