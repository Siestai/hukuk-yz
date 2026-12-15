import { expect, test } from "@playwright/test";

// The brand files are public: a link preview or a browser asks for them without a session.
test.use({ storageState: { cookies: [], origins: [] } });

test("the share image, icons and manifest answer without a session", async ({ request }) => {
    for (const [path, type] of [
        ["/opengraph-image", "image/png"],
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

test("the login page links the manifest, icons and share card", async ({ page }) => {
    await page.goto("/giris");
    await expect(page.locator('meta[name="description"]')).toHaveAttribute(
        "content",
        /Kapalı beta/,
    );
    await expect(page.locator('meta[property="og:image"]')).toHaveAttribute(
        "content",
        /^https:\/\/glarus\.siestai\.com\/opengraph-image/,
    );
    await expect(page.locator('meta[name="twitter:card"]')).toHaveAttribute(
        "content",
        "summary_large_image",
    );
    await expect(page.locator('link[rel="apple-touch-icon"]')).toHaveCount(1);
    await expect(page.locator('link[rel="manifest"]')).toHaveAttribute(
        "href",
        "/manifest.webmanifest",
    );
});
