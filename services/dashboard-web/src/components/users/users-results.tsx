import { Card, CardContent } from "@hukuk/ui";
import type { Settled } from "@hukuk/web-core/api/settle";
import { useTranslations } from "next-intl";

import { QueueError } from "@/components/review-queue/queue-error";
import type { UserList } from "@/lib/users";
import { UsersCards } from "./users-cards";
import { UsersTable } from "./users-table";

function UsersEmpty() {
    const t = useTranslations("users.empty");
    return (
        <Card>
            <CardContent className="grid justify-items-center gap-3 p-10 text-center">
                <p className="text-ink">{t("none")}</p>
            </CardContent>
        </Card>
    );
}

/** The user list, or why there is none; waits for the list inside a Suspense boundary. */
export async function UsersResults({
    list,
    currentUserId,
}: {
    list: Promise<Settled<UserList>>;
    currentUserId: string;
}) {
    const result = await list;
    if (result.error) return <QueueError code={result.error.code} params={result.error.params} />;
    const { items } = result.data;
    if (items.length === 0) return <UsersEmpty />;
    return (
        <>
            <div className="hidden xl:block">
                <UsersTable items={items} currentUserId={currentUserId} />
            </div>
            <div className="xl:hidden">
                <UsersCards items={items} currentUserId={currentUserId} />
            </div>
        </>
    );
}
