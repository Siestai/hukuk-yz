import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { messages } from "@/i18n/messages";
import { feedbackItem } from "@/test/feedback-fixtures";
import { renderWithIntl } from "@/test/intl";
import { FeedbackResults } from "./feedback-results";

vi.mock("@hukuk/web-core/api/client", () => ({ createApiClient: () => ({ GET: vi.fn() }) }));

const empty = { items: [], next_cursor: null };

async function show(
    data: Parameters<typeof FeedbackResults>[0]["list"],
    params: Parameters<typeof FeedbackResults>[0]["params"] = {},
) {
    renderWithIntl(await FeedbackResults({ params, list: data }));
}

describe("FeedbackResults", () => {
    it("says there is no feedback yet", async () => {
        await show(Promise.resolve({ data: empty }));
        expect(screen.getByText("Henüz geri bildirim yok")).toBeInTheDocument();
        expect(screen.queryByRole("link", { name: messages.feedback.empty.clear })).toBeNull();
    });

    it("says so when a filter finds nothing, with a way back", async () => {
        await show(Promise.resolve({ data: empty }), { rating: "up" });
        expect(screen.getByText(messages.feedback.empty.filtered)).toBeInTheDocument();
        expect(screen.getByRole("link", { name: messages.feedback.empty.clear })).toHaveAttribute(
            "href",
            "/geri-bildirim",
        );
    });

    it("shows the rows", async () => {
        await show(Promise.resolve({ data: { items: [feedbackItem], next_cursor: null } }));
        expect(
            screen.getByRole("table", { name: messages.feedback.table.label }),
        ).toBeInTheDocument();
    });

    it("shows the message of the error the API answered", async () => {
        await show(Promise.resolve({ error: { code: "forbidden", params: {} } }));
        expect(screen.getByRole("alert")).toBeInTheDocument();
        expect(screen.queryByRole("table")).toBeNull();
    });
});
