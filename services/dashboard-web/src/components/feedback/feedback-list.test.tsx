import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { messages } from "@/i18n/messages";
import { bareFeedbackItem, feedbackItem } from "@/test/feedback-fixtures";
import { renderWithIntl } from "@/test/intl";
import { FeedbackList } from "./feedback-list";

const get = vi.fn();
vi.mock("@hukuk/web-core/api/client", () => ({ createApiClient: () => ({ GET: get }) }));

const t = messages.feedback;
const first = { items: [feedbackItem, bareFeedbackItem], next_cursor: null };

beforeEach(() => get.mockReset());

describe("FeedbackList", () => {
    it("shows the rows in the table: date in Türkiye time, user, badge, kind, comment", () => {
        renderWithIntl(<FeedbackList first={first} params={{}} />);
        const table = screen.getByRole("table", { name: t.table.label });
        const [, row, bare] = within(table).getAllByRole("row") as HTMLElement[];
        for (const text of [
            "15.12.2026 12:30",
            "Ayşe Yılmaz",
            "ayse@example.test",
            "Olumsuz",
            "Yanlış dayanak",
            "Kaynak yanlış",
        ]) {
            expect(within(row as HTMLElement).getByText(text)).toBeInTheDocument();
        }
        for (const text of ["Puansız", t.table.noKind, t.table.noComment]) {
            expect(within(bare as HTMLElement).getByText(text)).toBeInTheDocument();
        }
    });

    it("renders the same rows as cards for the narrow screens", () => {
        renderWithIntl(<FeedbackList first={first} params={{}} />);
        const cards = screen.getByRole("list", { name: t.table.label });
        expect(within(cards).getAllByRole("listitem")).toHaveLength(2);
    });

    it("cuts a long comment in the row and shows all of it when the row is opened", () => {
        const long = `${"uzun yorum ".repeat(80)}SON`;
        renderWithIntl(
            <FeedbackList
                first={{ items: [{ ...feedbackItem, comment: long }], next_cursor: null }}
                params={{}}
            />,
        );
        const table = screen.getByRole("table", { name: t.table.label });
        expect(within(table).queryByText(/SON/)).toBeNull();
        fireEvent.click(
            within(table).getByRole("button", { name: "Ayşe Yılmaz için ayrıntıyı aç" }),
        );
        expect(within(table).getByText(long.trim(), { exact: false })).toBeInTheDocument();
    });

    it("opens a row with the question, the answer, the point and the correction, and closes it", () => {
        renderWithIntl(<FeedbackList first={first} params={{}} />);
        const table = screen.getByRole("table", { name: t.table.label });
        const open = within(table).getByRole("button", { name: "Ayşe Yılmaz için ayrıntıyı aç" });
        expect(open).toHaveAttribute("aria-expanded", "false");
        fireEvent.click(open);
        const detail = within(table).getByRole("region", { name: t.detail.label });
        for (const text of [
            "Kıdem tazminatı alabilir miyim?",
            "Kıdem tazminatı hak edilir",
            "2. nokta: İşçi bir yılı doldurmuştur.",
            "Kaynak yanlış",
            "Doğrusu 4857 sayılı Kanun m. 17",
            "Cevap: ayrıntılı · claude-sonnet-5-5",
        ]) {
            expect(within(detail).getByText(text)).toBeInTheDocument();
        }
        const close = within(table).getByRole("button", {
            name: "Ayşe Yılmaz için ayrıntıyı kapat",
        });
        expect(close).toHaveAttribute("aria-expanded", "true");
        expect(close).toHaveAttribute("aria-controls", detail.id);
        fireEvent.click(close);
        expect(within(table).queryByRole("region")).toBeNull();
    });

    it("opens one row at a time and shows empty marks for what an old row lacks", () => {
        renderWithIntl(<FeedbackList first={first} params={{}} />);
        const table = screen.getByRole("table", { name: t.table.label });
        fireEvent.click(
            within(table).getByRole("button", { name: "Ayşe Yılmaz için ayrıntıyı aç" }),
        );
        fireEvent.click(
            within(table).getByRole("button", { name: "Mehmet Kaya için ayrıntıyı aç" }),
        );
        const regions = within(table).getAllByRole("region");
        expect(regions).toHaveLength(1);
        expect(
            within(regions[0] as HTMLElement).getByText(t.detail.wholeAnswer),
        ).toBeInTheDocument();
        expect(within(regions[0] as HTMLElement).getAllByText(messages.common.empty)).toHaveLength(
            4,
        );
    });

    it("loads the next page with the cursor and the filters, then hides the button", async () => {
        get.mockResolvedValue({
            data: {
                items: [
                    {
                        ...bareFeedbackItem,
                        id: "00000000-0000-0000-0000-000000000003",
                        user_display_name: "Can Er",
                    },
                ],
                next_cursor: null,
            },
            response: new Response(null, { status: 200 }),
        });
        renderWithIntl(
            <FeedbackList
                first={{ ...first, next_cursor: "abc" }}
                params={{ rating: "down", since: "2026-12-01" }}
            />,
        );
        fireEvent.click(screen.getByRole("button", { name: t.loadMore }));
        await waitFor(() => expect(screen.getAllByText("Can Er").length).toBeGreaterThan(0));
        expect(get).toHaveBeenCalledWith("/admin/feedback", {
            params: {
                query: expect.objectContaining({
                    cursor: "abc",
                    limit: 50,
                    rating: "down",
                    since: "2026-11-30T21:00:00.000Z",
                }),
            },
        });
        expect(screen.queryByRole("button", { name: t.loadMore })).toBeNull();
        expect(screen.getByRole("status")).toHaveTextContent("1 kayıt daha yüklendi");
    });

    it("keeps an empty status region in the page and names the table with a caption", () => {
        renderWithIntl(<FeedbackList first={first} params={{}} />);
        expect(screen.getByRole("status")).toBeEmptyDOMElement();
        expect(
            screen.getByRole("table", { name: t.table.label }).querySelector("caption"),
        ).toHaveTextContent(t.table.label);
    });

    it("says so when the next page cannot be read, and keeps the rows and the button", async () => {
        get.mockResolvedValue({
            error: { error: { code: "forbidden", params: {} } },
            response: new Response(null, { status: 403 }),
        });
        renderWithIntl(<FeedbackList first={{ ...first, next_cursor: "abc" }} params={{}} />);
        fireEvent.click(screen.getByRole("button", { name: t.loadMore }));
        expect(await screen.findByRole("alert")).toBeInTheDocument();
        expect(screen.getByRole("button", { name: t.loadMore })).toBeEnabled();
    });
});
