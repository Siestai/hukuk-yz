import { Badge } from "@hukuk/ui";
import { useTranslations } from "next-intl";

import { type AdminUser, userBadge, type UserBadge } from "@/lib/users";
import { UserActions } from "./user-actions";
import { useUsersFormat } from "./users-format";

export const BADGE_VARIANT = {
    pending: "medium",
    expired: "low",
    active: "high",
    inactive: "outline",
} as const satisfies Record<UserBadge, "medium" | "low" | "high" | "outline">;

/** The users below `xl`: the table's rows as cards, fed by the same formatting. */
export function UsersCards({
    items,
    currentUserId,
}: {
    items: AdminUser[];
    currentUserId: string;
}) {
    const t = useTranslations("users.table");
    const format = useUsersFormat();

    return (
        <ul aria-label={t("label")} className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {items.map((user) => (
                <li
                    key={user.id}
                    className="grid grid-cols-1 content-start gap-2 rounded-md border border-border bg-surface p-4 text-sm"
                >
                    <div className="flex items-start justify-between gap-2">
                        <p className="font-medium text-ink wrap-anywhere">{user.display_name}</p>
                        <Badge variant={BADGE_VARIANT[userBadge(user)]}>{format.badge(user)}</Badge>
                    </div>
                    <p className="text-ink-2 wrap-anywhere">{user.email}</p>
                    <p className="text-xs text-ink-2">
                        {format.role(user)} · {format.lastLogin(user)}
                    </p>
                    <UserActions user={user} isSelf={user.id === currentUserId} />
                </li>
            ))}
        </ul>
    );
}
