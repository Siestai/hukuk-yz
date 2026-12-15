import { expect, test } from "@playwright/test";

import { expectNoHorizontalScroll, signIn } from "./helpers";

// The waitlist form is on when the stack runs with WAITLIST_OPEN=true (and a WAITLIST_IP_SECRET);
// without it the page shows the "soon" note and the submit test is skipped. One IP may add 5
// entries an hour, and each project of a run adds one.
const soon = "Bekleme listesi yakında açılıyor";

test.describe("without a session", () => {
    test.use({ storageState: { cookies: [], origins: [] } });

    test("the landing page opens, says what it is, and does not scroll sideways", async ({
        page,
    }) => {
        await page.goto("/tanitim");
        await expect(
            page.getByRole("heading", {
                level: 1,
                name: "İş ve sosyal güvenlik hukuku sorularına kaynaklı cevap",
            }),
        ).toBeVisible();
        for (const name of ["Neyle farklı", "Nasıl çalışır", "Örnek görünüm", "Sınırlar ve veri"]) {
            await expect(page.getByRole("heading", { level: 2, name })).toBeVisible();
        }
        await expect(page.getByRole("figure")).toContainText("4857 sayılı İş Kanunu, m.17");
        await expect(page.locator("details")).toHaveCount(5);
        await expect(page).toHaveTitle(/Glarus/);
        await expectNoHorizontalScroll(page);
        await expect(page.getByRole("link", { name: "Giriş yap" }).first()).toHaveAttribute(
            "href",
            "/giris",
        );
    });

    test("the form on a phone: inputs are 16 px and at least 44 px high, labels are bound", async ({
        page,
    }, testInfo) => {
        test.skip(testInfo.project.name !== "chromium-mobile", "A phone check.");
        await page.goto("/tanitim");
        test.skip(await page.getByText(soon).isVisible(), "The waitlist is closed on this stack.");
        for (const label of ["Ad soyad", "E-posta", "Meslek", "Şehir"]) {
            const box = page.getByLabel(label);
            await expect(box).toHaveCSS("font-size", "16px");
            expect((await box.boundingBox())?.height ?? 0).toBeGreaterThanOrEqual(44);
        }
        const consent = page.getByRole("checkbox", { name: /Aydınlatma Metni/ });
        await consent.focus();
        await expect(consent).toBeFocused();
        const submit = page.getByRole("button", { name: "Bekleme listesine katıl" });
        expect((await submit.boundingBox())?.height ?? 0).toBeGreaterThanOrEqual(44);
        await expectNoHorizontalScroll(page);
    });

    test("the form: an empty send names the fields, a full one is received", async ({
        page,
    }, testInfo) => {
        await page.goto("/tanitim");
        test.skip(await page.getByText(soon).isVisible(), "The waitlist is closed on this stack.");
        const form = page.getByRole("form", { name: "Bekleme listesi başvurusu" });
        await form.getByRole("button", { name: "Bekleme listesine katıl" }).click();
        await expect(form.getByText("Ad ve soyadınızı yazın.")).toBeVisible();
        await expect(form.getByText("Devam etmek için kutuyu işaretleyin.")).toBeVisible();

        await form.getByLabel("Ad soyad").fill("E2E Deneme");
        await form
            .getByLabel("E-posta")
            .fill(`e2e-${testInfo.project.name}-${Date.now()}@example.test`);
        await form.getByLabel("Meslek").selectOption("mali_musavir");
        await form.getByLabel("Şehir").fill("Ankara");
        await form.getByRole("checkbox", { name: /Aydınlatma Metni/ }).check();
        await form.getByRole("button", { name: "Bekleme listesine katıl" }).click();
        await expect(page.getByRole("status")).toContainText("Başvurunuz alındı");
        await expect(page.getByRole("form", { name: "Bekleme listesi başvurusu" })).toHaveCount(0);
    });

    test("the hero button goes to the waitlist section", async ({ page }) => {
        await page.goto("/tanitim");
        await page.getByRole("link", { name: "Bekleme listesine katıl" }).first().click();
        await expect(page).toHaveURL(/#bekleme-listesi$/);
        await expect(
            page.getByRole("heading", { level: 2, name: "Bekleme listesi" }),
        ).toBeInViewport();
    });
});

test("a signed-in user may open the landing page and goes back to the chat", async ({ page }) => {
    await signIn(page);
    await page.goto("/tanitim");
    await expect(page.getByRole("link", { name: "Giriş yap" })).toHaveCount(0);
    await page.getByRole("link", { name: "Sohbete dön" }).click();
    await expect(page).toHaveURL(/\/$/);
    await expect(page.getByRole("heading", { name: "Ne öğrenmek istiyorsunuz?" })).toBeVisible();
});
