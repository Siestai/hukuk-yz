import { expect, test } from "@playwright/test";

import { credentials, signIn } from "./helpers";

test("a request without a session lands on the landing page, any other page on the login page", async ({
    page,
}) => {
    await page.goto("/");
    await expect(page).toHaveURL(/\/tanitim$/);
    await page.goto("/konusmalar/00000000-0000-0000-0000-000000000000");
    await expect(page).toHaveURL(/\/giris/);
    await expect(page.getByRole("heading", { name: "Giriş yap" })).toBeVisible();
});

test("a wrong password shows the Turkish error, the right one signs in and out again", async ({
    page,
}) => {
    credentials();
    await page.goto("/giris");
    // An unknown address, not the real one: failed attempts are counted per e-mail.
    await page.getByLabel("E-posta").fill(`yanlis-${Date.now()}@example.test`);
    await page.getByLabel("Parola", { exact: true }).fill("yanlis-parola-123");
    await page.getByRole("button", { name: "Giriş yap" }).click();
    await expect(page.getByRole("main").getByRole("alert")).toHaveText(
        "E-posta veya parola hatalı.",
    );

    await signIn(page);
    // The sign-out button is in the side column, or in the drawer on a phone.
    const menu = page.getByRole("button", { name: "Konuşmalar" });
    if (await menu.isVisible()) await menu.click();
    await page.getByRole("button", { name: "Çıkış yap" }).filter({ visible: true }).click();
    await expect(page).toHaveURL(/\/giris/);
    await page.goto("/");
    await expect(page).toHaveURL(/\/tanitim$/);
    await page.goto("/konusmalar/00000000-0000-0000-0000-000000000000");
    await expect(page).toHaveURL(/\/giris/);
});

test("the login page names the product and shows the invitation, support and legal lines", async ({
    page,
}) => {
    await page.goto("/giris");
    await expect(
        page.getByText("İş ve sosyal güvenlik hukuku için kaynaklı yapay zekâ asistanı"),
    ).toBeVisible();
    await expect(page.getByRole("link", { name: "Davet talebi bırakın" })).toHaveAttribute(
        "href",
        "/tanitim#bekleme-listesi",
    );
    await expect(page.getByText(/Parolanızı unuttuysanız/)).toBeVisible();
    await expect(page.getByRole("link", { name: "Kullanım Şartları" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Aydınlatma Metni" })).toBeVisible();

    const password = page.getByLabel("Parola", { exact: true });
    await expect(password).toHaveAttribute("type", "password");
    await page.getByRole("button", { name: "Parolayı göster" }).click();
    await expect(password).toHaveAttribute("type", "text");
    await page.getByRole("button", { name: "Parolayı gizle" }).click();
    await expect(password).toHaveAttribute("type", "password");
});
