import { getMe } from "@hukuk/web-core/api/me";
import { createServerApi } from "@hukuk/web-core/api/server";
import { settle } from "@hukuk/web-core/api/settle";
import { getTranslations } from "next-intl/server";
import { Suspense } from "react";

import { QueueSkeleton } from "@/components/review-queue/queue-skeleton";
import { WaitlistNoAccess } from "@/components/waitlist/waitlist-no-access";
import { WaitlistResults } from "@/components/waitlist/waitlist-results";
import { parseWaitlistPage, waitlistApiQuery } from "@/lib/waitlist";

export default async function WaitlistPage({
    searchParams,
}: {
    searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
    const page = parseWaitlistPage(await searchParams);
    const t = await getTranslations("waitlist");
    const me = await getMe();
    // The API is the check (403 for anyone but an admin); this only spares a reviewer the call.
    const isAdmin = me.role === "admin";
    const list = isAdmin
        ? settle(
              (await createServerApi()).GET("/admin/waitlist", {
                  params: { query: waitlistApiQuery(page) },
              }),
              "GET /admin/waitlist",
          )
        : null;

    return (
        <main className="grid grid-cols-1 gap-6 p-4 md:p-6 lg:p-8">
            <header>
                <h1 className="text-xl font-semibold text-ink">{t("title")}</h1>
                {isAdmin ? <p className="mt-1 text-sm text-ink-2">{t("subtitle")}</p> : null}
            </header>
            {list ? (
                <Suspense key={page} fallback={<QueueSkeleton />}>
                    <WaitlistResults page={page} list={list} />
                </Suspense>
            ) : (
                <WaitlistNoAccess />
            )}
        </main>
    );
}
