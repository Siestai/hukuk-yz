import { fireEvent, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { messages } from "@/i18n/messages";
import { renderWithIntl } from "@/test/intl";
import { FeedbackFilters } from "./feedback-filters";

const push = vi.fn();
let search = "";
vi.mock("next/navigation", () => ({
    useRouter: () => ({ push }),
    useSearchParams: () => new URLSearchParams(search),
}));

const t = messages.feedback;

beforeEach(() => {
    push.mockReset();
    search = "";
});

describe("FeedbackFilters", () => {
    it("offers the ratings and the kinds of the screen", () => {
        renderWithIntl(<FeedbackFilters />);
        const options = (name: string) =>
            Array.from((screen.getByLabelText(name) as HTMLSelectElement).options).map(
                (o) => o.textContent,
            );
        expect(options(t.filters.rating)).toEqual(["Tümü", "Olumlu", "Olumsuz", "Puansız"]);
        expect(options(t.filters.kind)).toEqual([
            "Tümü",
            "Yanlış dayanak",
            "Yanlış sonuç",
            "Eksik bilgi",
            "Anlaşılmıyor",
            "Diğer",
        ]);
    });

    it("puts a change in the URL and keeps the other filters", () => {
        search = "tur=missing&baslangic=2026-12-01";
        renderWithIntl(<FeedbackFilters />);
        fireEvent.change(screen.getByLabelText(t.filters.rating), { target: { value: "down" } });
        expect(push).toHaveBeenCalledWith(
            "/geri-bildirim?degerlendirme=down&tur=missing&baslangic=2026-12-01",
        );
        fireEvent.change(screen.getByLabelText(t.filters.until), {
            target: { value: "2026-12-15" },
        });
        expect(push).toHaveBeenLastCalledWith(
            "/geri-bildirim?tur=missing&baslangic=2026-12-01&bitis=2026-12-15",
        );
    });

    it("shows what the URL holds, ignores a bad value and clears everything", () => {
        search = "degerlendirme=up&tur=bogus&bitis=nope";
        renderWithIntl(<FeedbackFilters />);
        expect(screen.getByLabelText(t.filters.rating)).toHaveValue("up");
        expect(screen.getByLabelText(t.filters.kind)).toHaveValue("");
        expect(screen.getByLabelText(t.filters.until)).toHaveValue("");
        fireEvent.click(screen.getByRole("button", { name: t.filters.clear }));
        expect(push).toHaveBeenCalledWith("/geri-bildirim");
    });
});
