import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { renderWithIntl } from "@/test/intl";
import { WaitlistForm } from "./waitlist-form";

const post = vi.fn();
const refresh = vi.fn();
vi.mock("@hukuk/web-core/api/client", () => ({ createApiClient: () => ({ POST: post }) }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh, replace: vi.fn() }) }));

const answer = (status: number, body?: unknown) => {
    const response = new Response(null, { status });
    return status < 400 ? { response, data: body } : { response, error: body };
};
const failure = (status: number, code: string, params: Record<string, unknown> = {}) =>
    answer(status, { error: { code, params } });

const submit = () => screen.getByRole("button", { name: "Bekleme listesine katıl" });
const consent = () =>
    screen.getByRole("checkbox", {
        name: "Aydınlatma Metni'ni okudum; bekleme listesi için bilgilerimin işlenmesini kabul ediyorum.",
    });

async function fill(user: ReturnType<typeof userEvent.setup>) {
    await user.type(screen.getByLabelText("Ad soyad"), "  Ayşe Yılmaz ");
    await user.type(screen.getByLabelText("E-posta"), "ayse@example.test");
    await user.selectOptions(screen.getByLabelText("Meslek"), "mali_musavir");
    await user.type(screen.getByLabelText("Şehir"), "Ankara");
    await user.click(consent());
}

beforeEach(() => {
    post.mockReset();
    refresh.mockReset();
    renderWithIntl(<WaitlistForm consentVersion="2026-12-taslak-1" />);
});

describe("WaitlistForm", () => {
    it("labels every field and links the privacy notice from the consent box", () => {
        for (const name of ["Ad soyad", "E-posta", "Meslek", "Şehir"]) {
            expect(screen.getByLabelText(name)).toBeVisible();
        }
        expect(screen.getByLabelText("E-posta")).toHaveAttribute("type", "email");
        const link = within(
            screen.getByRole("form", { name: "Bekleme listesi başvurusu" }),
        ).getByRole("link", { name: "Aydınlatma Metni" });
        expect(link).toHaveAttribute("href", "/kvkk");
        expect(consent()).not.toBeChecked();
    });

    it("hides the honeypot from screen readers and the tab order", () => {
        const field = document.querySelector<HTMLInputElement>('input[name="website"]');
        expect(field).not.toBeNull();
        expect(field).toHaveAttribute("tabindex", "-1");
        expect(field?.closest("[aria-hidden='true']")).not.toBeNull();
        expect(screen.queryByRole("textbox", { name: "Bu alanı boş bırakın" })).toBeNull();
    });

    it("says in Turkish what is wrong, marks the fields and sends nothing", async () => {
        const user = userEvent.setup();
        await user.click(submit());
        expect(post).not.toHaveBeenCalled();
        expect(screen.getByText("Ad ve soyadınızı yazın.")).toBeVisible();
        expect(screen.getByText("Geçerli bir e-posta adresi yazın.")).toBeVisible();
        expect(screen.getByText("Mesleğinizi seçin.")).toBeVisible();
        expect(screen.getByText("Şehrinizi yazın.")).toBeVisible();
        expect(screen.getByText("Devam etmek için kutuyu işaretleyin.")).toBeVisible();
        expect(screen.getByLabelText("Ad soyad")).toBeInvalid();
        expect(screen.getByLabelText("Ad soyad")).toHaveAccessibleDescription(
            "Ad ve soyadınızı yazın.",
        );
        expect(consent()).toBeInvalid();
    });

    it("needs the consent box ticked", async () => {
        const user = userEvent.setup();
        await fill(user);
        await user.click(consent());
        await user.click(submit());
        expect(post).not.toHaveBeenCalled();
        expect(screen.getByText("Devam etmek için kutuyu işaretleyin.")).toBeVisible();
    });

    it("sends the trimmed form with the consent, the text version and the empty honeypot", async () => {
        post.mockResolvedValue(answer(202, { status: "received" }));
        const user = userEvent.setup();
        await fill(user);
        await user.click(submit());
        await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
        expect(post).toHaveBeenCalledWith("/waitlist", {
            body: {
                full_name: "Ayşe Yılmaz",
                email: "ayse@example.test",
                profession: "mali_musavir",
                city: "Ankara",
                consent: true,
                consent_version: "2026-12-taslak-1",
                website: "",
            },
        });
    });

    it("announces the success in the status region that was there before, and drops the form", async () => {
        const region = screen.getByRole("status");
        expect(region).toBeEmptyDOMElement();
        post.mockResolvedValue(answer(202, { status: "received" }));
        const user = userEvent.setup();
        await fill(user);
        await user.click(submit());
        await waitFor(() => expect(region).toHaveTextContent(/Başvurunuz alındı/));
        expect(screen.getByRole("status")).toBe(region);
        expect(screen.queryByRole("form")).toBeNull();
        expect(screen.queryByRole("alert")?.textContent ?? "").toBe("");
    });

    it("shows the API's refusals in Turkish and keeps what was typed", async () => {
        const user = userEvent.setup();
        await fill(user);
        const cases: [ReturnType<typeof failure>, RegExp][] = [
            [failure(403, "waitlist_closed"), /Bekleme listesi şu an kapalı/],
            [
                failure(429, "waitlist_rate_limited", { retry_after: 1500 }),
                /çok fazla başvuru yapıldı\. 25 dakika sonra tekrar deneyin/,
            ],
            [failure(422, "validation_error", { fields: ["email"] }), /Girilen bilgiler geçersiz/],
        ];
        for (const [reply, text] of cases) {
            post.mockResolvedValueOnce(reply);
            await user.click(submit());
            await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent(text));
        }
        expect(screen.getByLabelText("E-posta")).toHaveValue("ayse@example.test");
        expect(screen.getByRole("status")).toBeEmptyDOMElement();
    });

    it("fetches the current text version when the page is out of date", async () => {
        post.mockResolvedValue(failure(409, "waitlist_version_mismatch"));
        const user = userEvent.setup();
        await fill(user);
        await user.click(submit());
        await waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
        expect(screen.getByRole("alert")).toHaveTextContent(/Aydınlatma Metni güncellendi/);
    });

    it("says so when the server cannot be reached", async () => {
        post.mockRejectedValue(new Error("network"));
        const user = userEvent.setup();
        await fill(user);
        await user.click(submit());
        await waitFor(() =>
            expect(screen.getByRole("alert")).toHaveTextContent("Sunucuya ulaşılamıyor"),
        );
        expect(submit()).toBeEnabled();
    });

    it("does not send twice while a request is out", async () => {
        let finish: (value: unknown) => void = () => {};
        post.mockReturnValue(new Promise((resolve) => (finish = resolve)));
        const user = userEvent.setup();
        await fill(user);
        await user.click(submit());
        const busy = await screen.findByRole("button", { name: "Gönderiliyor..." });
        expect(busy).toBeDisabled();
        await user.click(busy);
        expect(post).toHaveBeenCalledTimes(1);
        finish(answer(202, { status: "received" }));
        await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(/alındı/));
    });
});
