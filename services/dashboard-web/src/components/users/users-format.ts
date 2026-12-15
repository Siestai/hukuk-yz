import { useTranslations } from "next-intl";

import { useDates } from "@/lib/use-dates";
import { type AdminUser, userBadge } from "@/lib/users";

/** How a user reads on screen; the table and the cards format through this. */
export function useUsersFormat() {
    const t = useTranslations("users");
    const { dateTime } = useDates();
    return {
        role: (user: AdminUser) => t(`roles.${user.role}`),
        badge: (user: AdminUser) => t(`badges.${userBadge(user)}`),
        createdAt: (user: AdminUser) => dateTime(user.created_at),
        lastLogin: (user: AdminUser) =>
            user.last_login_at ? dateTime(user.last_login_at) : t("neverLoggedIn"),
    };
}
