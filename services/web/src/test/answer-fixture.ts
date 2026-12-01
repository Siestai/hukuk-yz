import type { Answer, SourceGap } from "@/lib/chat-types";
import sb001 from "../../../../eval/fixtures/SB-001.answer.json";
import sb016General from "../../../../eval/fixtures/SB-016.general.answer.json";

/**
 * A stored answer as the API returns it: the counts of task 27c (regulations, general letters)
 * default to 0 for an answer written before them, as the fixture files are.
 */
function asServed(answer: typeof sb001 | typeof sb016General): Answer {
    return {
        ...answer,
        read_sources: { regulations: 0, general_letters: 0, ...answer.read_sources },
    } as Answer;
}

/** The conditional SB-001 answer of the fixture backend. */
export const conditionalAnswer = asServed(sb001);

/** The general answer to SB-016 as a bilgi question (task 26b): the rule, no case. */
export const generalAnswer = asServed(sb016General);

/** The "kaynak yetersiz" content of a fallback: one source missing, one fact given. */
export const sourceGap: SourceGap = {
    topic: "İşe iade",
    missing_sources: [
        { ref: "4857 m.18", reason: "not_found" },
        { ref: "7036 m.3", reason: "not_in_force" },
    ],
    given_facts: [{ key: "kidem", label: "Kıdem", value: "5 ay", status: "known" }],
    next_step: "Bu soru, şu kaynaklar bilgi tabanına eklendiğinde cevaplanabilir: 4857 m.18.",
};

/**
 * The md. 25 "kaynak yetersiz" answer to a bilgi question (task 26b): status `conditional`, type
 * `bilgi`; its rows still carry the result the gap kept, which a rule answer does not show.
 */
export const bilgiGapAnswer: Answer = {
    ...conditionalAnswer,
    question_type: "bilgi",
    fact_chips: conditionalAnswer.fact_chips.filter((chip) => chip.status !== "unknown"),
};
