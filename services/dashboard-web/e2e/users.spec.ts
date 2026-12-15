import { expect, test } from "@playwright/test";

import { loginAs } from "./helpers";

// Users and invitation links (task 36): the admin opens accounts from /kullanicilar. Needs an
// admin of the demo database (E2E_ADMIN_EMAIL / E2E_ADMIN_PASSWORD), else it is skipped. Each run
// invites addresses of its own, so it can run again on the same database. The link is opened and
// used by the chat app's own e2e (`services/web/e2e/invite.spec.ts`). Project `chromium-mutating`.

const RUN = Date.now().toString(36);
const SIZES = [
    { width: 360, height: 740 },
    { width: 768, height: 1024 },
    { width: 1440, height: 900 },
];

test.skip(
    () => !process.env.E2E_ADMIN_EMAIL || !process.env.E2E_ADMIN_PASSWORD,
    "set E2E_ADMIN_EMAIL and E2E_ADMIN_PASSWORD (an admin of the demo database)",
);

test("an admin invites, gets a new link, and switches an account off", async ({
    browser,
    baseURL,
}) => {
    const admin = await loginAs(
        browser,
        baseURL,
        process.env.E2E_ADMIN_EMAIL ?? "",
        process.env.E2E_ADMIN_PASSWORD ?? "",
    );
    const page = admin.page;
    try {
        await page.goto("/");
        await page.getByRole("link", { name: "Kullanıcılar" }).first().click();
        await expect(page).toHaveURL(/\/kullanicilar$/);
        await expect(page.getByRole("heading", { name: "Kullanıcılar", level: 1 })).toBeVisible();

        const email = `e2e-invite-${RUN}@example.test`;
        await page
            .getByRole("textbox", { name: "Kişiler" })
            .fill(`${email}, Davet Deneme\n${process.env.E2E_ADMIN_EMAIL}, Yönetici\nbozuk satır`);
        await expect(page.getByText("Önizleme: 2 geçerli, 1 hatalı satır.")).toBeVisible();
        await page.getByRole("button", { name: /^Davet et \(2\)$/ }).click();

        const result = page.getByRole("region", { name: "Sonuç" });
        await expect(result.getByText("Oluşturuldu")).toBeVisible();
        await expect(result.getByText("Zaten kayıtlı")).toBeVisible();
        await expect(result.getByText("Bu bağlantılar yeniden gösterilmez")).toBeVisible();
        const first = await result.locator("code").innerText();
        expect(first).toMatch(/\/davet\/[\w-]{20,}$/);

        // The new account is in the list, waiting for its link to be used.
        const row = page.getByRole("table").getByRole("row", { name: new RegExp(email) });
        await expect(row.getByText("Davet bekliyor")).toBeVisible();

        await row.getByRole("button", { name: "Davet Deneme için yeni bağlantı" }).click();
        await expect(page.getByText("Eski bağlantılar iptal edildi.")).toBeVisible();
        const second = await row.locator("code").innerText();
        expect(second).not.toBe(first);
        const old = await page.request.get(`/api/auth/invite/${first.split("/").pop()}`);
        expect(old.status()).toBe(404);

        await row.getByRole("button", { name: "Davet Deneme hesabını devre dışı bırak" }).click();
        await page.getByRole("dialog").getByRole("button", { name: "Devre dışı bırak" }).click();
        await expect(row.getByText("Devre dışı", { exact: true })).toBeVisible();
        const dead = await page.request.get(`/api/auth/invite/${second.split("/").pop()}`);
        expect(dead.status()).toBe(404);
    } finally {
        await admin.context.close();
    }
});

test("the users page never scrolls sideways", async ({ browser, baseURL }) => {
    const admin = await loginAs(
        browser,
        baseURL,
        process.env.E2E_ADMIN_EMAIL ?? "",
        process.env.E2E_ADMIN_PASSWORD ?? "",
    );
    try {
        for (const size of SIZES) {
            await admin.page.setViewportSize(size);
            await admin.page.goto("/kullanicilar");
            await expect(admin.page.getByRole("textbox", { name: "Kişiler" })).toBeVisible();
            const overflow = await admin.page.evaluate(
                () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
            );
            expect(overflow, `${size.width} px`).toBeLessThanOrEqual(0);
        }
    } finally {
        await admin.context.close();
    }
});
