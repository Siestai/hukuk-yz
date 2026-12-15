import { expect, test } from "@playwright/test";

// The brand files are public: the browser asks for them before and without a session.
test.use({ storageState: { cookies: [], origins: [] } });

test("the icons and manifest answer without a session", async ({ request }) => {
    for (const [path, type] of [
        ["/apple-icon", "image/png"],
        ["/brand-icon/192", "image/png"],
        ["/brand-icon/512", "image/png"],
        ["/manifest.webmanifest", "application/manifest+json"],
        ["/icon.svg", "image/svg+xml"],
        ["/favicon.ico", "image/x-icon"],
    ] as const) {
        const response = await request.get(path, { maxRedirects: 0 });
        expect(response.status(), path).toBe(200);
        expect(response.headers()["content-type"], path).toContain(type);
    }
});

// The share image is a chat-app feature: the dashboard has none and is not previewed.
test("the dashboard has no share image", async ({ page, request }) => {
    const response = await request.get("/opengraph-image", { maxRedirects: 0 });
    expect(response.status()).toBe(404);
    await page.goto("/giris");
    await expect(page.locator('meta[property="og:image"]')).toHaveCount(0);
});

test("the login page links the manifest and icons, and is not indexed", async ({ page }) => {
    await page.goto("/giris");
    await expect(page.locator('meta[name="description"]')).toHaveAttribute(
        "content",
        "Glarus yönetim paneli",
    );
    await expect(page.locator('meta[name="robots"]')).toHaveAttribute("content", /noindex/);
    await expect(page.locator('link[rel="apple-touch-icon"]')).toHaveCount(1);
    await expect(page.locator('link[rel="manifest"]')).toHaveAttribute(
        "href",
        "/manifest.webmanifest",
    );
});
