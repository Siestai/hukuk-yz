import { expect, test } from "@playwright/test";

import { acceptTerms, expectNoHorizontalScroll } from "./helpers";

// The invitation link (task 36): an admin invites a person through the API (`E2E_APP_URL`, default http://localhost:8000), the person opens the
// link in a browser of their own, chooses a password, lands on the consent screen and then in the
// chat; the same link then no longer works. Needs an admin of the e2e database (E2E_ADMIN_EMAIL /
// E2E_ADMIN_PASSWORD), else it is skipped. Each run invites an address of its own.

const admin = { email: process.env.E2E_ADMIN_EMAIL, password: process.env.E2E_ADMIN_PASSWORD };
const PASSWORD = "e2e-yeni-parola-2026";

test("an invited person sets a password, accepts the terms and reaches the chat", async ({
    browser,
    request,
}, info) => {
    test.skip(!admin.email || !admin.password, "Set E2E_ADMIN_EMAIL and E2E_ADMIN_PASSWORD.");
    // The chat app's proxy has no admin routes: the invitation goes straight to `app`, with a Bearer token.
    const appUrl = process.env.E2E_APP_URL ?? "http://localhost:8000";
    const loggedIn = await request.post(`${appUrl}/auth/login`, {
        data: { email: admin.email, password: admin.password },
    });
    expect(loggedIn.ok()).toBe(true);
    const { token } = (await loggedIn.json()) as { token: string };
    const email = `e2e-davet-${info.project.name}-${Date.now().toString(36)}@example.test`;
    const invited = await request.post(`${appUrl}/admin/users/invite`, {
        headers: { authorization: `Bearer ${token}` },
        data: { items: [{ email, display_name: "Davet Deneme" }], role: "user" },
    });
    expect(invited.ok()).toBe(true);
    const [row] = ((await invited.json()) as { items: { status: string; invite_url: string }[] })
        .items;
    expect(row?.status).toBe("created");
    const path = new URL(row?.invite_url ?? "", "http://x.invalid").pathname;
    expect(path).toMatch(/^\/davet\/[\w-]{20,}$/);

    // A different person: a browser context with no session of the admin.
    const context = await browser.newContext({
        ...info.project.use,
        storageState: undefined,
    });
    const guest = await context.newPage();
    try {
        await guest.goto(path);
        await expect(guest.getByRole("heading", { name: "Parolanızı belirleyin" })).toBeVisible();
        await expect(guest.getByLabel("E-posta")).toHaveValue(email);
        await expect(guest.getByLabel("Ad Soyad")).toHaveValue("Davet Deneme");
        await expect(guest.locator('meta[name="robots"]')).toHaveAttribute("content", /noindex/);
        await expectNoHorizontalScroll(guest);

        await guest.getByLabel("Parola", { exact: true }).fill(PASSWORD);
        await guest.getByLabel("Parola (tekrar)").fill(`${PASSWORD}x`);
        await guest.getByRole("button", { name: "Hesabı etkinleştir" }).click();
        await expect(guest.getByText("Parolalar eşleşmiyor.")).toBeVisible();

        await guest.getByLabel("Parola (tekrar)").fill(PASSWORD);
        await guest.getByRole("button", { name: "Hesabı etkinleştir" }).click();
        await expect(guest).toHaveURL(/\/onay$/);
        await expect(guest.getByRole("heading", { name: "Başlamadan önce" })).toBeVisible();
        await acceptTerms(guest);
        await expect(
            guest.getByRole("heading", { name: "Ne öğrenmek istiyorsunuz?" }),
        ).toBeVisible();

        // The link is spent: the same page now says so.
        const again = await context.newPage();
        await again.goto(path);
        await expect(
            again.getByRole("heading", { name: "Davet bağlantısı çalışmıyor" }),
        ).toBeVisible();
        await expect(again.getByText(/geçersiz ya da süresi dolmuş/)).toBeVisible();
        await expectNoHorizontalScroll(again);
    } finally {
        await context.close();
    }
});
