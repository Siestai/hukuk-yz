import type { FeedbackItem } from "@/lib/feedback";

export const feedbackItem: FeedbackItem = {
    id: "00000000-0000-0000-0000-000000000001",
    rating: "down",
    kind: "wrong_source",
    point_index: 1,
    comment: "Kaynak yanlış",
    correction: "Doğrusu 4857 sayılı Kanun m. 17",
    created_at: "2026-12-15T09:30:00Z",
    user_id: "00000000-0000-0000-0000-0000000000a1",
    user_email: "ayse@example.test",
    user_display_name: "Ayşe Yılmaz",
    turn_id: "00000000-0000-0000-0000-0000000000b1",
    conversation_id: "00000000-0000-0000-0000-0000000000c1",
    mode: "detailed",
    model: "claude-sonnet-5-5",
    turn_created_at: "2026-12-15T09:29:00Z",
    answer_headline: "Kıdem tazminatı hak edilir",
    point_text: "İşçi bir yılı doldurmuştur.",
    question_text: "Kıdem tazminatı alabilir miyim?",
};

/** An older row: no rating, kind, question or answer could be read from it. */
export const bareFeedbackItem: FeedbackItem = {
    ...feedbackItem,
    id: "00000000-0000-0000-0000-000000000002",
    rating: null,
    kind: null,
    point_index: null,
    comment: "",
    correction: "",
    user_display_name: "Mehmet Kaya",
    model: null,
    answer_headline: null,
    point_text: null,
    question_text: null,
};
