import { BRAND_CACHE_CONTROL, BrandMark } from "@hukuk/web-core/components/brand-image";
import { BRAND_COLORS } from "@hukuk/web-core/lib/brand-colors";
import { ImageResponse } from "next/og";
import { getTranslations } from "next-intl/server";

/* eslint-disable no-restricted-syntax -- ImageResponse needs style objects (see brand-image.tsx) */

export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

export default async function OpengraphImage() {
    const t = await getTranslations("brand");
    return new ImageResponse(
        <div
            style={{
                display: "flex",
                flexDirection: "column",
                justifyContent: "center",
                width: "100%",
                height: "100%",
                padding: 96,
                background: BRAND_COLORS.bg,
            }}
        >
            <BrandMark size={160} />
            <div
                style={{
                    display: "flex",
                    marginTop: 48,
                    fontSize: 104,
                    fontWeight: 600,
                    color: BRAND_COLORS.ink,
                }}
            >
                {t("name")}
            </div>
            <div
                style={{
                    display: "flex",
                    marginTop: 16,
                    maxWidth: 900,
                    fontSize: 38,
                    lineHeight: 1.35,
                    color: BRAND_COLORS.ink2,
                }}
            >
                {t("description")}
            </div>
        </div>,
        { ...size, headers: { "Cache-Control": BRAND_CACHE_CONTROL } },
    );
}
