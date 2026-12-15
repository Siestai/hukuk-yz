import { brandManifest } from "@hukuk/web-core/lib/brand-manifest";
import type { MetadataRoute } from "next";
import { getTranslations } from "next-intl/server";

export default async function manifest(): Promise<MetadataRoute.Manifest> {
    const t = await getTranslations("brand");
    return brandManifest({
        name: t("name"),
        shortName: t("name"),
        description: t("description"),
    });
}
