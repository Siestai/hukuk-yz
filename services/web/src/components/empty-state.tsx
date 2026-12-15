import { Button } from "@hukuk/ui";
import { useTranslations } from "next-intl";

import { HarbourMark } from "./harbour-mark";

/** The keys of the example questions under `chat.empty.examples`, in the order they are shown. */
const EXAMPLES = ["notice", "severance", "reinstatement", "registration"] as const;

/**
 * A new conversation: what to ask, how to ask it and what the answer is (and is not). An example
 * only fills the question box through `onPick`; it never sends, so it never spends the day's
 * allowance. `disabled` (the allowance is used up, or an answer is on its way) switches them off.
 */
export function EmptyState({
    disabled,
    onPick,
}: {
    disabled: boolean;
    onPick: (text: string) => void;
}) {
    const t = useTranslations("chat.empty");
    return (
        <div className="grid justify-items-center gap-4 pt-6 text-center">
            <HarbourMark />
            <h2 className="text-2xl font-medium tracking-tight text-ink md:text-4xl">
                {t("title")}
            </h2>
            <p className="max-w-prose text-sm text-ink-2">{t("hint")}</p>
            <section aria-labelledby="empty-examples" className="grid w-full gap-2 text-left">
                <h3 id="empty-examples" className="text-sm font-semibold text-ink-2">
                    {t("examplesLabel")}
                </h3>
                <ul className="grid grid-cols-1 gap-2 md:grid-cols-2">
                    {EXAMPLES.map((key) => (
                        <li key={key} className="grid">
                            <Button
                                type="button"
                                variant="outline"
                                disabled={disabled}
                                onClick={() => onPick(t(`examples.${key}`))}
                                className="h-auto min-h-11 justify-start whitespace-normal py-3 text-left leading-snug text-base pointer-coarse:h-auto md:text-sm"
                            >
                                {t(`examples.${key}`)}
                            </Button>
                        </li>
                    ))}
                </ul>
                <p className="text-xs text-ink-2">{t("examplesNote")}</p>
            </section>
            <section aria-labelledby="empty-how" className="grid w-full gap-1 text-left">
                <h3 id="empty-how" className="text-sm font-semibold text-ink-2">
                    {t("howTo.title")}
                </h3>
                <ul className="list-disc pl-5 text-sm text-ink-2">
                    <li>{t("howTo.facts")}</li>
                    <li>{t("howTo.missing")}</li>
                </ul>
            </section>
            <p className="text-sm text-ink-2">{t("limits")}</p>
        </div>
    );
}
