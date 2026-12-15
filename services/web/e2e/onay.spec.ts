import { expect, test } from "@playwright/test";

import { acceptTerms, expectNoHorizontalScroll, logIn, termsRequired } from "./helpers";

// A user who has not accepted the terms yet: it is consumed by the first run, so each run needs a
// new one (`make user email=... role=user`). Without it the screen is not exercised.
const fresh = {
    email: process.env.E2E_NEW_EMAIL,
    password: process.env.E2E_NEW_PASSWORD,
};

test("the legal texts open without a session, as drafts", async ({ page }) => {
    for (const { path, title } of [
        { path: "/kvkk", title: "Glarus Kişisel Verilerin İşlenmesine İlişkin Aydınlatma Metni" },
        { path: "/kullanim-sartlari", title: "Glarus Kapalı Beta Kullanım Şartları" },
    ]) {
        await page.goto(path);
        await expect(page).toHaveURL(new RegExp(`${path}$`));
        await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
        await expect(page.getByRole("note")).toHaveText("Taslak: hukuki kontrol bekliyor");
        await expect(page.getByText(/AÇIK SORU|Ürün gerçekleri/)).toHaveCount(0);
        await expectNoHorizontalScroll(page);
    }
});

test("the login page links to both texts", async ({ page }) => {
    await page.goto("/giris");
    await page.getByRole("link", { name: "Kullanım Şartları" }).click();
    await expect(page).toHaveURL(/\/kullanim-sartlari$/);
    await page.goBack();
    await page.getByRole("link", { name: "Aydınlatma Metni" }).click();
    await expect(page).toHaveURL(/\/kvkk$/);
});

test("first login: consent screen, then the chat with the data notice", async ({ page }) => {
    test.skip(!fresh.email || !fresh.password, "Set E2E_NEW_EMAIL and E2E_NEW_PASSWORD.");
    await logIn(page, fresh.email ?? "", fresh.password ?? "");
    await expect(page).toHaveURL(/\/onay$/);
    await expectNoHorizontalScroll(page);

    // Any page of the chat sends the user back until the terms are accepted.
    await page.goto("/");
    await expect(page).toHaveURL(/\/onay$/);

    const submit = page.getByRole("button", { name: "Devam et" });
    await expect(submit).toBeDisabled();
    await page.getByRole("checkbox", { name: /Kullanım Şartları'nı okudum/ }).check();
    await expect(submit).toBeDisabled();

    // The text is read in the same tab and the screen is still there on the way back.
    await page.getByRole("link", { name: "Aydınlatma Metni" }).click();
    await expect(page).toHaveURL(/\/kvkk$/);
    await page.goBack();
    await expect(page).toHaveURL(/\/onay$/);

    await acceptTerms(page);
    await expect(page.getByRole("heading", { name: "Ne öğrenmek istiyorsunuz?" })).toBeVisible();
    await expect(page.getByText(/kişisel bilgi yazmayın/)).toBeVisible();
    await expectNoHorizontalScroll(page);

    await page.goto("/onay");
    await expect(page).not.toHaveURL(/\/onay$/);

    // The acceptance is stored: the same user signs out, signs in again and is not asked again.
    await page.getByRole("button", { name: "Çıkış yap" }).filter({ visible: true }).click();
    await expect(page).toHaveURL(/\/giris/);
    await logIn(page, fresh.email ?? "", fresh.password ?? "");
    await expect(page.getByRole("heading", { name: "Ne öğrenmek istiyorsunuz?" })).toBeVisible();
    await expect(page).not.toHaveURL(/\/onay$/);
    expect(await termsRequired(page)).toBe(false);
});
