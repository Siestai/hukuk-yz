import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { LegalDocument } from "@/components/legal-document";
import { LegalPage } from "@/components/legal-page";
import { TERMS_OF_USE } from "@/content/legal";

export async function generateMetadata(): Promise<Metadata> {
    const t = await getTranslations("legal");
    return { title: t("termsPageTitle") };
}

export default function TermsOfUsePage() {
    return (
        <LegalPage>
            <LegalDocument text={TERMS_OF_USE} numbered />
        </LegalPage>
    );
}
