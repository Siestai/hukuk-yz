import { expect, test } from "@playwright/test";

import { loginAs } from "./helpers";

// The feedback screen (task 37): an admin reads the three rows of `infra/demo/feedback.py` (`make
// demo-data` loads them) and opens one. Read only. Needs an admin of the demo database
// (E2E_ADMIN_EMAIL / E2E_ADMIN_PASSWORD), else it is skipped.

// The day of the rows `infra/demo/feedback.py` writes (14.12.2026, Türkiye): a database that has
// seen real feedback since still shows these three on the page this filter makes.
const DEMO_DAY = "baslangic=2026-12-14&bitis=2026-12-14";
const SIZES = [
    { width: 360, height: 740 },
    { width: 768, height: 1024 },
    { width: 1440, height: 900 },
];

test.skip(
    () => !process.env.E2E_ADMIN_EMAIL || !process.env.E2E_ADMIN_PASSWORD,
    "set E2E_ADMIN_EMAIL and E2E_ADMIN_PASSWORD (an admin of the demo database)",
);

async function asAdmin(browser: Parameters<typeof loginAs>[0], baseURL: string | undefined) {
    return loginAs(
        browser,
        baseURL,
        process.env.E2E_ADMIN_EMAIL ?? "",
        process.env.E2E_ADMIN_PASSWORD ?? "",
    );
}

test("an admin reads the feedback, filters it and opens a row", async ({ browser, baseURL }) => {
    const admin = await asAdmin(browser, baseURL);
    const page = admin.page;
    try {
        await page.setViewportSize({ width: 1440, height: 900 });
        await page.goto("/");
        await page.getByRole("link", { name: "Geri bildirimler" }).first().click();
        await expect(page).toHaveURL(/\/geri-bildirim$/);
        await expect(
            page.getByRole("heading", { name: "Geri bildirimler", level: 1 }),
        ).toBeVisible();

        const summary = page.getByRole("region", { name: "Özet" });
        await expect(summary.getByText("Toplam")).toBeVisible();
        await page.goto(`/geri-bildirim?${DEMO_DAY}`);
        await expect(page.getByLabel("Başlangıç tarihi")).toHaveValue("2026-12-14");
        const table = page.getByRole("table", { name: "Geri bildirimler" });
        await expect(table.getByText("Demo Kullanıcı").first()).toBeVisible();

        // A filter goes to the URL and keeps over a reload.
        await page.getByLabel("Değerlendirme").selectOption("down");
        await expect(page).toHaveURL(/degerlendirme=down/);
        await page.reload();
        await expect(page.getByLabel("Değerlendirme")).toHaveValue("down");
        const row = table.getByRole("row", { name: /Demo yorum: kaynak yanlış/ });
        await expect(row).toBeVisible();
        await expect(table.getByText("Olumlu")).toHaveCount(0);

        await row.getByRole("button", { name: /ayrıntıyı aç/ }).click();
        const detail = table.getByRole("region", { name: "Geri bildirim ayrıntısı" });
        await expect(
            detail.getByText("Demo soru bir: kıdem tazminatı şartları nelerdir?"),
        ).toBeVisible();
        await expect(detail.getByText("Demo cevap bir")).toBeVisible();
        await expect(detail.getByText("2. nokta: Demo nokta B")).toBeVisible();
        await expect(detail.getByText("Demo doğrusu: 4857 m. 17.")).toBeVisible();
    } finally {
        await admin.context.close();
    }
});

test("the feedback page never scrolls sideways", async ({ browser, baseURL }) => {
    const admin = await asAdmin(browser, baseURL);
    try {
        for (const size of SIZES) {
            await admin.page.setViewportSize(size);
            await admin.page.goto(`/geri-bildirim?${DEMO_DAY}`);
            // The table and the cards are both in the page; CSS shows one of them.
            await expect(
                admin.page.getByText("Demo Kullanıcı").locator("visible=true").first(),
            ).toBeVisible();
            const overflow = await admin.page.evaluate(
                () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
            );
            expect(overflow, `${size.width} px`).toBeLessThanOrEqual(0);
        }
    } finally {
        await admin.context.close();
    }
});
