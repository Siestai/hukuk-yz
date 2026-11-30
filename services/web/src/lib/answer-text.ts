import type { Answer } from "./chat-types";

export type AnswerTextLabels = {
    /** "Dayanak", before the sources of a point. */
    basis: string;
    /** "Koşullu cevap", before the note of a conditional answer. */
    conditional: string;
    /** "Genel bilgi", before the note of a general answer (a bilgi question, task 26b). */
    general: string;
    /** "Tamamlanması gereken bilgiler". */
    missing: string;
    /** "Duruma göre değişenler": the branches of a general answer. */
    variations: string;
};

/** The answer as plain text for a chat message: headline, points with their sources, the disclaimer. */
export function answerPlainText(answer: Answer, labels: AnswerTextLabels): string {
    const lines = [answer.headline, ""];
    const general = answer.status === "general";
    // A bilgi question (task 26b), also its md. 25 gap answer: what varies, not what is missing.
    const rule = answer.question_type === "bilgi";
    if (answer.status === "conditional")
        lines.push(`${labels.conditional}: ${answer.status_note}`, "");
    if (general) lines.push(`${labels.general}: ${answer.status_note}`, "");
    for (const point of answer.points) {
        lines.push(`- ${point.text}`);
        if (point.citations.length > 0) {
            lines.push(`  ${labels.basis}: ${point.citations.map((c) => c.label).join(", ")}`);
        }
    }
    if (answer.missing_info.length > 0) {
        lines.push("", `${rule ? labels.variations : labels.missing}:`);
        for (const info of answer.missing_info) lines.push(`- ${info.condition}: ${info.result}`);
    }
    lines.push("", answer.disclaimer);
    return lines.join("\n");
}
