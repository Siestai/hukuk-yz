import { Badge, Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@hukuk/ui";
import { useTranslations } from "next-intl";

import { type AdminUser, userBadge } from "@/lib/users";
import { UserActions } from "./user-actions";
import { BADGE_VARIANT } from "./users-cards";
import { useUsersFormat } from "./users-format";

const cell = "px-2";

/** The users from `xl`: a row is one account; the actions are in the row. */
export function UsersTable({
    items,
    currentUserId,
}: {
    items: AdminUser[];
    currentUserId: string;
}) {
    const t = useTranslations("users.table");
    const format = useUsersFormat();
    const columns = [t("name"), t("email"), t("role"), t("status"), t("lastLogin"), t("actions")];

    return (
        <Table aria-label={t("label")}>
            <TableHeader>
                <TableRow className="hover:bg-surface-2">
                    {columns.map((label) => (
                        <TableHead key={label} className={cell}>
                            {label}
                        </TableHead>
                    ))}
                </TableRow>
            </TableHeader>
            <TableBody>
                {items.map((user) => (
                    <TableRow key={user.id}>
                        <TableCell className={`${cell} font-medium text-ink wrap-anywhere`}>
                            {user.display_name}
                        </TableCell>
                        <TableCell className={`${cell} wrap-anywhere`}>{user.email}</TableCell>
                        <TableCell className={cell}>{format.role(user)}</TableCell>
                        <TableCell className={cell}>
                            <Badge variant={BADGE_VARIANT[userBadge(user)]}>
                                {format.badge(user)}
                            </Badge>
                        </TableCell>
                        <TableCell className={cell}>{format.lastLogin(user)}</TableCell>
                        <TableCell className={`${cell} w-56`}>
                            <UserActions user={user} isSelf={user.id === currentUserId} />
                        </TableCell>
                    </TableRow>
                ))}
            </TableBody>
        </Table>
    );
}
