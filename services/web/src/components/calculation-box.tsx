"use client";

import { useFormatter, useTranslations } from "next-intl";

import type { Calculation } from "@/lib/chat-types";
import { FoldSection } from "./fold-section";

/** An ISO date ("2030-02-28") as a calendar day, with no time zone shift. */
function calendarDay(iso: string): Date {
    const [year = 0, month = 1, day = 1] = iso.split("-").map(Number);
    return new Date(year, month - 1, day);
}

function Items({ items }: { items: string[] }) {
    return (
        <ul className="list-disc pl-5 text-ink-2">
            {items.map((item, position) => (
                <li key={position} className="wrap-anywhere">
                    {item}
                </li>
            ))}
        </ul>
    );
}

/**
 * One calculation of an answer: what it needs, or (task 154c) what code computed for the case:
 * the missing days and the earliest date of each alternative, the assumptions and the conditions
 * not computed. Every number and text is the API's, written by code; the UI only formats dates.
 */
export function CalculationBox({ calculation: given }: { calculation: Calculation }) {
    // An answer stored before task 154c has only the title and the needs.
    const calculation = {
        ...given,
        needs: given.needs ?? [],
        inputs: given.inputs ?? [],
        alternatives: given.alternatives ?? [],
        assumptions: given.assumptions ?? [],
        conditions: given.conditions ?? [],
    };
    const t = useTranslations("chat.answer");
    const format = useFormatter();
    const day = (iso: string) =>
        format.dateTime(calendarDay(iso), { day: "2-digit", month: "2-digit", year: "numeric" });
    const computed = calculation.alternatives.length > 0;
    if (!computed && calculation.inputs.length === 0) {
        return (
            <FoldSection
                title={t("calculation", { title: calculation.title })}
                hint={t("needs", { needs: calculation.needs.join(", ") })}
            >
                <Items items={calculation.needs} />
            </FoldSection>
        );
    }
    return (
        <FoldSection
            title={t("calculation", { title: calculation.title })}
            hint={
                calculation.earliest
                    ? t("calc.earliest", { date: day(calculation.earliest) })
                    : null
            }
            open
        >
            <div className="grid gap-3 text-sm">
                {calculation.summary ? (
                    <p className="wrap-anywhere font-semibold text-ink">{calculation.summary}</p>
                ) : null}
                {calculation.alternatives.length > 0 ? (
                    <section className="grid gap-2">
                        <h4 className="font-semibold text-ink">{t("calc.alternatives")}</h4>
                        <ul className="grid gap-2">
                            {calculation.alternatives.map((alternative, index) => (
                                <li
                                    key={index}
                                    className="grid gap-0.5 rounded-md border border-line p-3"
                                >
                                    <p className="wrap-anywhere font-semibold text-ink">
                                        {alternative.label}{" "}
                                        <span className="font-normal text-ink-2">
                                            ({alternative.ref})
                                        </span>
                                    </p>
                                    {alternative.missing_days != null ? (
                                        <p className="text-ink-2">
                                            {t("calc.missingDays", {
                                                days: format.number(alternative.missing_days),
                                            })}
                                        </p>
                                    ) : null}
                                    {alternative.years_met_on ? (
                                        <p className="text-ink-2">
                                            {t("calc.yearsMet", {
                                                date: day(alternative.years_met_on),
                                            })}
                                        </p>
                                    ) : null}
                                    <p className="text-ink">
                                        {alternative.earliest
                                            ? t("calc.alternativeEarliest", {
                                                  date: day(alternative.earliest),
                                              })
                                            : t("calc.notComputed")}
                                    </p>
                                    {(alternative.open_conditions ?? []).length > 0 ? (
                                        <p className="wrap-anywhere text-ink-2">
                                            {t("calc.openConditions", {
                                                conditions: format.list(
                                                    alternative.open_conditions,
                                                ),
                                            })}
                                        </p>
                                    ) : null}
                                </li>
                            ))}
                        </ul>
                    </section>
                ) : null}
                {(
                    [
                        ["calc.missing", calculation.needs],
                        ["calc.inputs", calculation.inputs],
                        ["calc.assumptions", calculation.assumptions],
                        ["calc.conditions", calculation.conditions],
                    ] as const
                ).map(([key, items]) =>
                    items.length > 0 ? (
                        <section key={key} className="grid gap-1">
                            <h4 className="font-semibold text-ink">{t(key)}</h4>
                            <Items items={items} />
                        </section>
                    ) : null,
                )}
            </div>
        </FoldSection>
    );
}
