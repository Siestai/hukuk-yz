import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { LegalDocument } from "@/components/legal-document";
import { LegalPage } from "@/components/legal-page";
import { PRIVACY_NOTICE } from "@/content/legal";

export async function generateMetadata(): Promise<Metadata> {
    const t = await getTranslations("legal");
    return { title: t("privacyPageTitle") };
}

export default function PrivacyNoticePage() {
    return (
        <LegalPage>
            <LegalDocument text={PRIVACY_NOTICE} />
        </LegalPage>
    );
}
