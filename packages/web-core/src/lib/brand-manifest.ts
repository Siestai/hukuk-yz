import type { MetadataRoute } from "next";

import { BRAND_COLORS } from "./brand-colors";

/** The sizes of the manifest icons, served by `app/brand-icon/[size]/route.tsx` of each app. */
export const MANIFEST_ICON_SIZES = [192, 512] as const;

/** The web app manifest of an app; the texts come from its messages. */
export function brandManifest(texts: {
    name: string;
    shortName: string;
    description: string;
}): MetadataRoute.Manifest {
    return {
        name: texts.name,
        short_name: texts.shortName,
        description: texts.description,
        start_url: "/",
        display: "standalone",
        background_color: BRAND_COLORS.bg,
        theme_color: BRAND_COLORS.bg,
        icons: MANIFEST_ICON_SIZES.map((size) => ({
            src: `/brand-icon/${size}`,
            sizes: `${size}x${size}`,
            type: "image/png",
        })),
    };
}
