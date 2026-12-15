import { expect, test } from "@playwright/test";

import { ask, expectNoHorizontalScroll, SB001, signIn } from "./helpers";

test("login, question, clarification, conditional answer, detailed mode, source, feedback", async ({
    page,
    isMobile,
}) => {
    await signIn(page);
    await expectNoHorizontalScroll(page);

    // B-1: the first of the questions; the facts card lists only what the question gave.
    await ask(page, SB001);
    await expect(page.getByRole("heading", { name: "Sorudan aldıklarım" })).toBeVisible();
    await expect(page.getByText("Bilinmiyor")).toHaveCount(0);
    await expect(page.getByText("Soru 1 / 6")).toBeVisible();
    await expectNoHorizontalScroll(page);

    // Two answers, the rest skipped.
    await page.getByRole("button", { name: "30 veya fazla" }).click();
    await expect(page.getByText("Soru 2 / 6")).toBeVisible();
    await page.getByRole("button", { name: "Belirsiz süreli" }).click();
    await expect(page.getByText("Soru 3 / 6")).toBeVisible();
    await page.getByRole("button", { name: "Soruları atla, koşullu cevabı göster" }).click();

    // B-2: a conditional answer with its quiet status word and the branches, no "müşteri" anywhere.
    await expect(page.getByText("Koşullu", { exact: true })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Şu durumda değişir" })).toBeVisible();
    await expect(page.getByText(/müşteri/i)).toHaveCount(0);
    await expectNoHorizontalScroll(page);
    if (!isMobile) {
        await expect(
            page
                .getByRole("navigation", { name: "Konuşmalar" })
                .getByText("İşe iade, 5 ay kıdem")
                .first(),
        ).toBeVisible();
    }

    // B-3: the detailed mode adds the reasoning; the holding table is gone.
    await page.getByRole("button", { name: "Ayrıntılı" }).click();
    await expect(page.getByRole("heading", { name: "Gerekçe" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Koşullar olaya uyuyor mu?" })).toHaveCount(0);
    await expectNoHorizontalScroll(page);

    // The source opens with the relied-on part highlighted.
    await page
        .getByRole("button", { name: /Dayanağı aç/ })
        .first()
        .click();
    await expect(page.locator("mark").first()).toBeVisible();
    await expectNoHorizontalScroll(page);
    if (isMobile) await page.getByRole("button", { name: "Dayanağı kapat" }).click();

    // Thumbs down, with the report form.
    await page.getByRole("button", { name: "Hatalı" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Gönder" }).click();
    await expect(page.getByText("Geri bildiriminiz alındı: hatalı.")).toBeVisible();
});

test("an example question fills the question box and is not sent", async ({ page }) => {
    await signIn(page);
    const question = "Kıdem tazminatına hak kazanma şartları nelerdir?";
    await page.getByRole("button", { name: question }).click();
    const box = page.getByRole("textbox", { name: "Sorunuz" });
    await expect(box).toHaveValue(question);
    await expect(box).toBeFocused();
    // Nothing was sent: the empty state is still there and no answer is on its way.
    await expect(page.getByRole("heading", { name: "Ne öğrenmek istiyorsunuz?" })).toBeVisible();
    await expectNoHorizontalScroll(page);
});
