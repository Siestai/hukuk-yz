import type { components } from "@hukuk/web-core/api/schema";

type Schemas = components["schemas"];

export type Answer = Schemas["Answer"];
export type ChatQuota = Schemas["ChatQuota"];
export type CaseFacts = Schemas["CaseFacts"];
export type Calculation = Schemas["Calculation"];
export type Fact = Schemas["Fact"];
export type CitationRef = Schemas["CitationRef"];
export type Clarification = Schemas["Clarification"];
export type ClarificationAnswer = Schemas["ClarificationAnswer"];
export type ClarificationQuestion = Schemas["ClarificationQuestion"];
export type Conversation = Schemas["Conversation"];
export type ConversationDetail = Schemas["ConversationDetail"];
export type FeedbackIn = Schemas["FeedbackIn"];
export type HoldingRow = Schemas["HoldingRow"];
export type MessageRequest = Schemas["MessageRequest"];
export type ErrorEvent = Schemas["ErrorEvent"];
export type SourceGap = Schemas["SourceGap"];
export type Turn = Schemas["Turn"];
export type ChatMode = NonNullable<MessageRequest["mode"]>;
/** `bilgi`: the question asks for the rule; `olay`: it tells a case (task 26b). */
export type QuestionType = Turn["question_type"];
export type LawDomain = NonNullable<Turn["domain"]>;
/** What the user sends: a question, answers to the open questions, or the choice to skip them. */
export type Reply = {
    text?: string;
    clarification_answers?: ClarificationAnswer[];
    skip?: boolean;
};

export type ChatEvent = Schemas["ChatEvent"];
