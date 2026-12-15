import type { Metadata } from "next";

/**
 * The public address of the chat app. A constant, not an env var: the closed beta has one host,
 * and a wrong env value would silently break the share previews. Relative metadata URLs
 * (the share image, the icons) resolve against it.
 */
export const SITE_URL = "https://glarus.siestai.com";

const LOCALE = "tr_TR";

/**
 * The title, description and share-card metadata of every page; the texts are messages. `title`
 * is the page's own title (the landing page has one); without it the brand name is the title.
 */
export function brandMetadata(brand: {
    name: string;
    description: string;
    title?: string;
}): Metadata {
    const title = brand.title ?? brand.name;
    return {
        metadataBase: new URL(SITE_URL),
        title,
        description: brand.description,
        applicationName: brand.name,
        openGraph: {
            title,
            description: brand.description,
            siteName: brand.name,
            locale: LOCALE,
            type: "website",
        },
        twitter: {
            card: "summary_large_image",
            title,
            description: brand.description,
        },
    };
}
