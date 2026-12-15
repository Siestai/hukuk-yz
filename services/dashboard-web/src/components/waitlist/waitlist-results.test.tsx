import { screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { messages } from "@/i18n/messages";
import { renderWithIntl } from "@/test/intl";
import { waitlistEntry } from "@/test/waitlist-fixtures";
import { WaitlistResults } from "./waitlist-results";

vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));
vi.mock("@hukuk/web-core/api/client", () => ({ createApiClient: () => ({ PATCH: vi.fn() }) }));

async function show(page: number, answer: Parameters<typeof WaitlistResults>[0]["list"]) {
    renderWithIntl(await WaitlistResults({ page, list: answer }));
}

const { empty, table } = messages.waitlist;

describe("WaitlistResults", () => {
    it("says so when nobody is on the list", async () => {
        await show(1, Promise.resolve({ data: { total: 0, items: [] } }));
        expect(screen.getByText(empty.none)).toBeInTheDocument();
    });

    it("sends a page past the end back to the first", async () => {
        await show(4, Promise.resolve({ data: { total: 3, items: [] } }));
        expect(screen.getByText(empty.pastEnd)).toBeInTheDocument();
        expect(screen.getByRole("link", { name: empty.first })).toHaveAttribute(
            "href",
            "/bekleme-listesi",
        );
    });

    it("shows name, e-mail, profession, city, date and status in the table", async () => {
        await show(1, Promise.resolve({ data: { total: 1, items: [waitlistEntry] } }));
        const grid = screen.getByRole("table", { name: table.label });
        const row = within(grid).getAllByRole("row")[1] as HTMLElement;
        for (const text of [
            "Ayşe Yılmaz",
            "ayse@example.test",
            "Mali müşavir",
            "Ankara",
            "15.12.2026 12:00",
        ]) {
            expect(within(row).getByText(text)).toBeInTheDocument();
        }
        expect(within(row).getByRole("combobox", { name: "Ayşe Yılmaz için durum" })).toHaveValue(
            "new",
        );
        expect(
            within(grid)
                .getAllByRole("columnheader")
                .map((header) => header.textContent),
        ).toEqual([
            table.name,
            table.email,
            table.profession,
            table.city,
            table.date,
            table.status,
        ]);
    });

    it("shows the same entry as a card for the phone", async () => {
        await show(1, Promise.resolve({ data: { total: 1, items: [waitlistEntry] } }));
        const cards = screen.getByRole("list", { name: table.label });
        expect(within(cards).getByText("ayse@example.test")).toBeInTheDocument();
        expect(
            within(cards).getByText("Yeni", { selector: "[data-slot=badge]" }),
        ).toBeInTheDocument();
        expect(within(cards).getByText(/Mali müşavir · Ankara/)).toBeInTheDocument();
    });

    it("never shows an IP hash column or text", async () => {
        await show(1, Promise.resolve({ data: { total: 1, items: [waitlistEntry] } }));
        expect(document.body.textContent).not.toMatch(/ip_hash|IP/i);
    });

    it("pages when there is more than a page", async () => {
        await show(2, Promise.resolve({ data: { total: 60, items: [waitlistEntry] } }));
        expect(
            screen.getByRole("link", { name: messages.waitlist.pagination.previous }),
        ).toHaveAttribute("href", "/bekleme-listesi");
        expect(
            screen.getByRole("link", { name: messages.waitlist.pagination.next }),
        ).toHaveAttribute("href", "/bekleme-listesi?page=3");
    });

    it("shows the translated message when the API refuses", async () => {
        await show(1, Promise.resolve({ error: { code: "forbidden", params: {} } } as never));
        expect(screen.getByRole("alert")).toHaveTextContent("Bu işlem için yetkiniz yok.");
    });
});
