import { useTranslations } from "next-intl";

import type { Block, LegalText } from "@/content/legal";

function BlockView({ block }: { block: Block }) {
    switch (block.kind) {
        case "p":
            return <p className="text-base leading-relaxed text-ink">{block.text}</p>;
        case "list":
            return (
                <ul className="list-disc space-y-1.5 pl-6 text-base leading-relaxed text-ink">
                    {block.items.map((item) => (
                        <li key={item}>{item}</li>
                    ))}
                </ul>
            );
        case "lettered":
            return (
                <ul className="space-y-1.5 text-base leading-relaxed text-ink">
                    {block.items.map((item) => (
                        <li key={item}>{item}</li>
                    ))}
                </ul>
            );
    }
}

/** A legal text of `src/content/legal.ts`, with the draft banner on top. `numbered`: the terms. */
export function LegalDocument({ text, numbered }: { text: LegalText; numbered?: boolean }) {
    const t = useTranslations("legal");
    return (
        <article className="grid grid-cols-1 gap-6">
            <p
                role="note"
                className="rounded-md border border-medium bg-medium-soft px-4 py-3 text-sm font-medium text-ink"
            >
                {t("draftBanner")}
            </p>
            <header className="grid gap-2">
                <h1 className="text-2xl font-medium tracking-tight text-ink wrap-anywhere">
                    {text.title}
                </h1>
                <p className="text-sm text-ink-2">{t("updated", { date: text.updated })}</p>
            </header>
            {text.sections.map((section, index) => (
                <section key={section.id} aria-labelledby={section.id} className="grid gap-3">
                    <h2 id={section.id} className="text-lg font-semibold text-ink wrap-anywhere">
                        {numbered ? `${index + 1}. ` : ""}
                        {section.heading}
                    </h2>
                    {section.blocks.map((block, i) => (
                        <BlockView key={i} block={block} />
                    ))}
                </section>
            ))}
        </article>
    );
}
