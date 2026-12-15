import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { renderWithIntl } from "@/test/intl";
import { waitlistEntry } from "@/test/waitlist-fixtures";
import { WaitlistStatusControl } from "./waitlist-status-control";

const PATCH = vi.fn();
const refresh = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }));
vi.mock("@hukuk/web-core/api/client", () => ({ createApiClient: () => ({ PATCH }) }));

const select = () => screen.getByRole("combobox", { name: "Ayşe Yılmaz için durum" });

beforeEach(() => {
    PATCH.mockReset();
    refresh.mockReset();
    renderWithIntl(<WaitlistStatusControl entry={waitlistEntry} />);
});

describe("WaitlistStatusControl", () => {
    it("offers the three statuses in Turkish, the entry's own selected", () => {
        expect(select()).toHaveValue("new");
        expect(
            Array.from((select() as HTMLSelectElement).options).map((option) => option.text),
        ).toEqual(["Yeni", "Davet edildi", "Reddedildi"]);
    });

    it("patches the entry and reads the list again", async () => {
        PATCH.mockResolvedValue({ data: { ...waitlistEntry, status: "invited" } });
        await userEvent.setup().selectOptions(select(), "invited");
        await waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
        expect(PATCH).toHaveBeenCalledWith("/admin/waitlist/{entry_id}", {
            params: { path: { entry_id: waitlistEntry.id } },
            body: { status: "invited" },
        });
    });

    it("shows the refusal in Turkish and does not refresh", async () => {
        PATCH.mockResolvedValue({ error: { error: { code: "forbidden", params: {} } } });
        await userEvent.setup().selectOptions(select(), "declined");
        await waitFor(() =>
            expect(screen.getByRole("alert")).toHaveTextContent("Bu işlem için yetkiniz yok."),
        );
        expect(refresh).not.toHaveBeenCalled();
        expect(select()).toBeEnabled();
    });

    it("says so when the server cannot be reached", async () => {
        PATCH.mockRejectedValue(new Error("network"));
        await userEvent.setup().selectOptions(select(), "declined");
        await waitFor(() =>
            expect(screen.getByRole("alert")).toHaveTextContent("Sunucuya ulaşılamıyor"),
        );
    });
});
