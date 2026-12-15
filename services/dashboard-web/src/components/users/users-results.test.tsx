import { screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { messages } from "@/i18n/messages";
import { renderWithIntl } from "@/test/intl";
import { activeUser, pendingUser } from "@/test/users-fixtures";
import { UsersResults } from "./users-results";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));
vi.mock("@hukuk/web-core/api/client", () => ({ createApiClient: () => ({ POST: vi.fn() }) }));

async function show(answer: Parameters<typeof UsersResults>[0]["list"]) {
    renderWithIntl(await UsersResults({ list: answer, currentUserId: activeUser.id }));
}

const { table } = messages.users;

describe("UsersResults", () => {
    it("says so when there is no user", async () => {
        await show(Promise.resolve({ data: { total: 0, items: [] } }));
        expect(screen.getByText(messages.users.empty.none)).toBeInTheDocument();
    });

    it("shows the columns, the role, the badge and the last login in the table", async () => {
        await show(Promise.resolve({ data: { total: 2, items: [pendingUser, activeUser] } }));
        const grid = screen.getByRole("table", { name: table.label });
        const [, pending, active] = within(grid).getAllByRole("row") as HTMLElement[];
        for (const text of [
            "Ayşe Yılmaz",
            "ayse@example.test",
            "Kullanıcı",
            "Davet bekliyor",
            "Henüz giriş yapmadı",
        ]) {
            expect(within(pending as HTMLElement).getByText(text)).toBeInTheDocument();
        }
        expect(within(active as HTMLElement).getByText("Aktif")).toBeInTheDocument();
    });

    it("renders the same users as cards for the narrow screens, with the actions", async () => {
        await show(Promise.resolve({ data: { total: 2, items: [pendingUser, activeUser] } }));
        const cards = screen.getByRole("list", { name: table.label });
        expect(within(cards).getAllByRole("listitem")).toHaveLength(2);
        expect(
            within(cards).getByRole("button", { name: "Ayşe Yılmaz için yeni bağlantı" }),
        ).toBeInTheDocument();
        // the signed-in admin cannot switch themselves off
        expect(
            within(cards).queryByRole("button", { name: "Mehmet Kaya hesabını devre dışı bırak" }),
        ).toBeNull();
    });

    it("shows the API's refusal instead of the list", async () => {
        await show(Promise.resolve({ error: { code: "forbidden", params: {} } }));
        expect(screen.queryByRole("table")).toBeNull();
        expect(screen.getByText(/yetkiniz yok/)).toBeInTheDocument();
    });
});
