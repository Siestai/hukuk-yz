import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { renderWithIntl } from "@/test/intl";
import { InvitePanel } from "./invite-panel";

const POST = vi.fn();
const refresh = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }));
vi.mock("@hukuk/web-core/api/client", () => ({ createApiClient: () => ({ POST }) }));

const lines = () => screen.getByRole("textbox", { name: "Kişiler" });
const submit = () => screen.getByRole("button", { name: /^Davet et \(/ });

beforeEach(() => {
    POST.mockReset();
    refresh.mockReset();
    renderWithIntl(<InvitePanel />);
});

async function type(text: string) {
    const user = userEvent.setup();
    await user.click(lines());
    await user.paste(text);
    return user;
}

describe("InvitePanel", () => {
    it("counts the valid and the bad lines while typing, and names the bad ones", async () => {
        expect(submit()).toBeDisabled();
        await type("a@x.test, Ali Veli\nbozuk satır\nb@x.test, Bo Ba");
        expect(screen.getByText("Önizleme: 2 geçerli, 1 hatalı satır.")).toBeVisible();
        expect(screen.getByText("Satır 2: bozuk satır")).toBeVisible();
        expect(submit()).toBeEnabled();
        expect(submit()).toHaveTextContent("Davet et (2)");
    });

    it("sends the valid lines with the chosen role and shows each row's result once", async () => {
        POST.mockResolvedValue({
            data: {
                web_base_url_configured: true,
                items: [
                    {
                        email: "a@x.test",
                        display_name: "Ali Veli",
                        status: "created",
                        invite_url: "https://glarus.test/davet/t1",
                    },
                    { email: "b@x.test", display_name: "Bo Ba", status: "exists" },
                ],
            },
        });
        const user = await type("a@x.test, Ali Veli\nb@x.test, Bo Ba\nbozuk");
        await user.selectOptions(screen.getByRole("combobox", { name: "Rol" }), "reviewer");
        await user.click(submit());
        const result = await screen.findByRole("region", { name: "Sonuç" });
        expect(POST).toHaveBeenCalledWith("/admin/users/invite", {
            body: {
                items: [
                    { email: "a@x.test", display_name: "Ali Veli" },
                    { email: "b@x.test", display_name: "Bo Ba" },
                ],
                role: "reviewer",
            },
        });
        expect(within(result).getByText("Oluşturuldu")).toBeVisible();
        expect(within(result).getByText("Zaten kayıtlı")).toBeVisible();
        expect(within(result).getByText("https://glarus.test/davet/t1")).toBeVisible();
        expect(
            within(result).getByText("Bu bağlantılar yeniden gösterilmez; şimdi kopyalayın."),
        ).toBeVisible();
        expect(within(result).queryByText(/WEB_BASE_URL/)).toBeNull();
        expect(within(result).getAllByRole("button", { name: /Kopyala|kopyala/ })).toHaveLength(2);
        expect(refresh).toHaveBeenCalled();
        expect(lines()).toHaveValue("");
    });

    it("warns when the links have no address in front", async () => {
        POST.mockResolvedValue({
            data: {
                web_base_url_configured: false,
                items: [
                    {
                        email: "a@x.test",
                        display_name: "Ali Veli",
                        status: "created",
                        invite_url: "/davet/t1",
                    },
                ],
            },
        });
        const user = await type("a@x.test, Ali Veli");
        await user.click(submit());
        expect(await screen.findByText(/WEB_BASE_URL ayarlı değil/)).toBeVisible();
    });

    it("copies every link as `name <e-mail>: link` lines", async () => {
        POST.mockResolvedValue({
            data: {
                web_base_url_configured: true,
                items: [
                    {
                        email: "a@x.test",
                        display_name: "Ali Veli",
                        status: "created",
                        invite_url: "https://h/davet/1",
                    },
                    {
                        email: "c@x.test",
                        display_name: "Can Su",
                        status: "created",
                        invite_url: "https://h/davet/2",
                    },
                ],
            },
        });
        const user = await type("a@x.test, Ali Veli");
        await user.click(submit());
        const writeText = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue();
        await user.click(await screen.findByRole("button", { name: "Tüm bağlantıları kopyala" }));
        expect(writeText).toHaveBeenCalledWith(
            "Ali Veli <a@x.test>: https://h/davet/1\nCan Su <c@x.test>: https://h/davet/2",
        );
        expect(await screen.findByText("Kopyalandı")).toBeVisible();
    });

    it("refuses more than 50 lines before sending", async () => {
        await type(Array.from({ length: 51 }, (_, i) => `k${i}@x.test, Kişi ${i}`).join("\n"));
        expect(screen.getByText("En çok 50 kişi davet edilebilir.")).toBeVisible();
        expect(submit()).toBeDisabled();
    });

    it("shows a refusal of the API in Turkish and keeps the text", async () => {
        POST.mockResolvedValue({ error: { error: { code: "forbidden", params: {} } } });
        const user = await type("a@x.test, Ali Veli");
        await user.click(submit());
        await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent(/yetkiniz yok/));
        expect(lines()).toHaveValue("a@x.test, Ali Veli");
    });
});
