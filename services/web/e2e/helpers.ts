import { expect, type Page } from "@playwright/test";

/** The first question of the SB-001 fixture, word for word. */
export const SB001 =
    "5 ay kıdeme sahip bir işçi. İşe iade davası açabilir mi gerekçesi ile birlikte açıkla";

export function credentials(): { email: string; password: string } {
    const email = process.env.E2E_EMAIL;
    const password = process.env.E2E_PASSWORD;
    if (!email || !password) {
        throw new Error("Set E2E_EMAIL and E2E_PASSWORD (a user of the e2e database).");
    }
    return { email, password };
}

/** Logs in as `email`; the page after it is the chat or, for a user who has not accepted the terms, /onay. */
export async function logIn(page: Page, email: string, password: string): Promise<void> {
    await page.goto("/giris");
    await page.getByLabel("E-posta").fill(email);
    await page.getByLabel("Parola", { exact: true }).fill(password);
    await page.getByRole("button", { name: "Giriş yap" }).click();
    // The chat, or the consent screen the chat redirects to: wait for either to be drawn.
    await page
        .getByRole("heading", { name: /Ne öğrenmek istiyorsunuz\?|Başlamadan önce/ })
        .waitFor();
}

/** What the session of the page says about the terms (the same `/auth/me` the pages use). */
export async function termsRequired(page: Page): Promise<boolean> {
    const me = await page.request.get("/api/auth/me");
    expect(me.ok()).toBe(true);
    return ((await me.json()) as { terms_required: boolean }).terms_required;
}

/** Ticks both boxes of the first-login consent screen, goes on, and checks the server stored it. */
export async function acceptTerms(page: Page): Promise<void> {
    await page.getByRole("checkbox", { name: /Kullanım Şartları'nı okudum/ }).check();
    await page.getByRole("checkbox", { name: /Aydınlatma Metni'ni okudum/ }).check();
    await page.getByRole("button", { name: "Devam et" }).click();
    await expect(page).not.toHaveURL(/\/onay$/);
    expect(await termsRequired(page)).toBe(false);
}

/**
 * Signs in as the e2e user, who has accepted the terms. If the consent screen shows up, that is an
 * error (a regression, or a new terms version) unless `E2E_ACCEPT_TERMS=1` says to accept it.
 */
export async function signIn(page: Page): Promise<void> {
    const { email, password } = credentials();
    await logIn(page, email, password);
    if (new URL(page.url()).pathname === "/onay") {
        if (process.env.E2E_ACCEPT_TERMS !== "1") {
            throw new Error("e2e kullanıcısı onay bekliyor; E2E_ACCEPT_TERMS=1 ile çalıştırın");
        }
        await acceptTerms(page);
    }
    await expect(page.getByRole("heading", { name: "Ne öğrenmek istiyorsunuz?" })).toBeVisible();
}

/** The page never scrolls sideways: nothing is wider than the screen. */
export async function expectNoHorizontalScroll(page: Page): Promise<void> {
    const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
}

export async function ask(page: Page, question: string): Promise<void> {
    await page.getByRole("textbox", { name: "Sorunuz" }).fill(question);
    await page.getByRole("button", { name: "Gönder" }).click();
}
