"""The chat contract (task 15): what the web UI, the agent and the eval set exchange.

Drawn from the screens in `docs/design/chat-ui/` (alternative B): the understood case
("Anladığım olay"), the questions that complete it, the answer in three presentation modes, the
basis viewer, the feedback form. One `Answer` carries the data of all three modes; the mode only
changes what the UI shows, so switching it needs no new model call.

The texts in these models are Turkish and user-facing; the field names are English. Error codes
use `ErrorCode`, like the rest of the API.
"""

import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, RootModel, model_validator

from hukuk_models import Band, ErrorCode, LegalStatus, SourceKind
from hukuk_models.document_kunye import whole_citation
from hukuk_models.law_domain import LawDomain

DISCLAIMER = "Hukuki görüş değildir."

ChatMode = Literal["short", "detailed", "reasoned"]
# Source categories of the knowledge base (md. 28); the labels are those of `source_category`.
CitationCategory = Literal[
    "statute",
    "treaty",
    "decision",
    "admin_act",
    "collective_agreement",
    "case_document",
    "doctrine",
    "calc",
    "regulation",
    "general_letter",
]
# `analyzed`: no reviewer has approved the record yet. It is read only as a test source
# (decision K1) and shown as "onaysız (test)".
ReviewStatus = Literal["approved", "analyzed"]
Verification = Literal["verified", "unverified", "not_applicable"]
FactStatus = Literal["known", "unknown", "assumed_never"]
InputKind = Literal["choice", "date", "number", "text"]
# `general`: the answer to a `bilgi` question, the rule itself, applied to no case (task 26b).
AnswerStatus = Literal["definite", "conditional", "general"]
# `bilgi`: the question asks for the rule and tells no case; `olay`: it tells one's case (#133).
QuestionType = Literal["bilgi", "olay"]
HoldingResult = Literal["met", "not_met", "not_applicable", "unknown"]
# What a holding row says of the right (task 26d): `kosul` what the right needs to arise, `usul`
# the acts to use it or start payment, `tutar` the amount, `sure` a period, `yaptirim` a sanction.
RowAspect = Literal["kosul", "usul", "tutar", "sure", "yaptirim"]
# What a question asks of the rule: the row aspects, `dayanak` (which provision) and
# `karsilastirma` (how two rules, statuses or rights differ; task 154a).
AskedAspect = Literal["kosul", "usul", "tutar", "sure", "yaptirim", "dayanak", "karsilastirma"]
FeedbackKind = Literal["wrong_source", "wrong_conclusion", "missing", "unclear", "other"]
# Why a source the topic must read was not read: `unmapped` (the künye names no record),
# `not_found`, `gap` (no text on file for the date), `not_in_force`, `truncated` (not shown whole).
MissingReason = Literal["unmapped", "not_found", "gap", "not_in_force", "truncated"]


TITLE_MAX = 48
PIN_LIMIT = 3


def clamp_title(title: str) -> str:
    """The title cut at a word boundary to at most `TITLE_MAX` characters (no ellipsis)."""
    title = " ".join(title.split())
    if len(title) <= TITLE_MAX:
        return title
    head = title[: TITLE_MAX + 1]
    # A cut that falls inside a word drops that word; one long word is cut hard.
    return (head.rsplit(" ", 1)[0] if " " in head else head[:TITLE_MAX]).rstrip(" ,;:-–.")[
        :TITLE_MAX
    ]


class ChatModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CitationRef(ChatModel):
    """A source the answer rests on. Tapping it opens the full text of `source_id` with the part
    given by `quote` (and `char_start`..`char_end` in that text) highlighted."""

    # The record in the knowledge base (a UUID there; the fixtures use readable ids).
    source_id: str
    category: CitationCategory
    label: str  # as shown, e.g. "4857 sayılı İş Kanunu m.18/1"
    ref: str  # the künye the eval set matches, e.g. "4857 m.18/1"
    review_status: ReviewStatus
    # The review-queue confidence band of an `analyzed` source; None for an approved one.
    band: Band | None = None
    # Official-source check; for decisions it is the check against karararama.yargitay.gov.tr.
    verification: Verification
    # Validity of the text in force (md. 4). `valid_to` None: still in force. `valid_from` None:
    # not recorded.
    valid_from: date | None = None
    valid_to: date | None = None
    # Task 27c: the kind of a document unit or genelge section (yönetmelik, tebliğ, genel yazı,
    # genelge, iç emri, talimat) and the legal status of the document as a whole. A `mulga`
    # document is named "mülga" wherever it is cited; `bilinmiyor` shows in the source card only.
    kind: SourceKind | None = None
    legal_status: LegalStatus | None = None
    # The part of the source the answer relies on; the offsets are into the source's full text.
    quote: str | None = None
    char_start: Annotated[int, Field(ge=0)] | None = None
    char_end: Annotated[int, Field(ge=0)] | None = None
    # "Cevaptaki kullanım": what the answer uses this source for.
    used_for: str | None = None

    @model_validator(mode="after")
    def _span(self) -> Self:
        if (self.char_start is None) != (self.char_end is None):
            raise ValueError("char_start and char_end go together")
        if self.char_start is not None and self.char_end is not None:
            if self.char_end <= self.char_start:
                raise ValueError("char_end must be after char_start")
        if self.valid_from and self.valid_to and self.valid_to < self.valid_from:
            raise ValueError("valid_to must not be before valid_from")
        return self


class Fact(ChatModel):
    key: str
    label: str
    # Known: what the user said. Unknown: None. Assumed never: the user said it does not apply
    # ("Yer altı işi değil", "Önceki çalışma yok"); never inferred from silence.
    value: str | None = None
    status: FactStatus

    @model_validator(mode="after")
    def _value_matches_status(self) -> Self:
        if (self.status == "unknown") != (self.value is None):
            raise ValueError("an unknown fact has no value, a known one has")
        return self


class CaseFacts(ChatModel):
    """ "Anladığım olay": the case as the agent understood it. The user can correct it."""

    title: str
    facts: list[Fact]
    # The date whose law applies (md. 4); None while unknown.
    event_date: date | None = None

    @model_validator(mode="after")
    def _unique_keys(self) -> Self:
        keys = [f.key for f in self.facts]
        if len(keys) != len(set(keys)):
            raise ValueError("fact keys must be unique")
        return self


class QuestionOption(ChatModel):
    value: str
    label: str


class QuestionInput(ChatModel):
    kind: InputKind
    options: list[QuestionOption] = []
    # "Bilmiyorum" exists on every question (md. 22).
    allow_unknown: Literal[True] = True
    # The latest date the question accepts (a date question whose fact cannot lie ahead: today).
    max_date: date | None = None

    @model_validator(mode="after")
    def _options_match_kind(self) -> Self:
        # A date may carry options: the answers that name no date ("Tutanak tutulmadı"), shown
        # next to the picker.
        if (self.kind == "choice" and not self.options) or (
            self.kind not in ("choice", "date") and self.options
        ):
            raise ValueError("a choice has options, a date may, other inputs have none")
        return self


class ClarificationQuestion(ChatModel):
    id: str
    # The fact this question completes; the answer fills it in.
    fact_key: str
    text: str
    # "Neden soruyorum", with its sources.
    why: str
    source_refs: list[CitationRef] = []
    input: QuestionInput


class Clarification(ChatModel):
    """ "Tamamlanması gereken bilgiler" (md. 22). The user answers, marks "Bilmiyorum" or skips;
    skipping gives a conditional answer."""

    questions: list[ClarificationQuestion]
    # Position of the question on screen, 1-based; `total` is the number of questions.
    index: Annotated[int, Field(ge=1)]
    total: Annotated[int, Field(ge=1)]

    @model_validator(mode="after")
    def _counts(self) -> Self:
        if self.total != len(self.questions):
            raise ValueError("total must be the number of questions")
        if self.index > self.total:
            raise ValueError("index must not exceed total")
        ids = [q.id for q in self.questions]
        if len(ids) != len(set(ids)):
            raise ValueError("question ids must be unique")
        return self


class FactChip(ChatModel):
    """A fact the answer rests on, shown above it; tapping it edits the fact."""

    fact_key: str
    label: str
    status: FactStatus


class AnswerPoint(ChatModel):
    text: str
    citations: list[CitationRef]
    # The point rests on at least one `analyzed` citation: shown as "onaysız (test)" (K1).
    # Always derived from the citations, whatever was given.
    unreviewed: bool = False

    @model_validator(mode="after")
    def _unreviewed_from_citations(self) -> Self:
        self.unreviewed = any(c.review_status == "analyzed" for c in self.citations)
        return self


# One line of an assumption note: short enough to read as a line (task 29b-2).
ASSUMPTION_MAX_CHARS = 240


class AnswerAssumption(ChatModel):
    """A fact the answer takes at its ordinary value instead of asking it ("Varsayım: Yer altı işi
    değildir"), written as one line. A `definite` answer that rests on one lists it here (task
    29b-2): a certainty that hides its assumption is the risk this field exists for."""

    key: str
    label: str
    text: Annotated[str, Field(min_length=1, max_length=ASSUMPTION_MAX_CHARS)]

    @model_validator(mode="after")
    def _one_line(self) -> Self:
        if len(self.text.splitlines()) > 1:
            raise ValueError("an assumption is one line")
        return self


# "Şu durumda değişir" shows at most this many branches (task 29b-2); the web reads the list as is.
MAX_MISSING_INFO = 2


class MissingInfo(ChatModel):
    """What a conditional answer depends on: if `condition`, then `result`. In a `general` answer:
    what varies with the case ("duruma göre değişenler")."""

    fact_key: str | None = None
    condition: str
    result: str
    citations: list[CitationRef] = []


class HoldingRow(ChatModel):
    """One row of the hüküm haritası: a condition of the norm, the case's value for it, the
    outcome. In a `general` answer the row is a rule applied to no case: no `fact_value`, and the
    `result` (written by code, `unknown`) is not shown."""

    condition: str
    # The words of the norm the condition comes from; the agent checks them against the source.
    condition_quote: str
    citation: CitationRef
    fact_value: str | None = None
    result: HoldingResult
    # None on a row of an answer stored before task 26d, or one the model left unlabelled.
    aspect: RowAspect | None = None
    # The fact keys the row's result depends on. Empty on a row stored before task 29b-2 fix: such
    # a row is excused by no assumption (the safe side).
    depends_on_facts: list[str] = []


class HoldingMap(ChatModel):
    # Empty only on the "kaynak yetersiz" answer (`Answer.source_gap`): no row was verified.
    rows: list[HoldingRow]
    reasoning_summary: str
    citations: list[CitationRef] = []


# The kind of a numeric threshold a condition row states (task 154c): days of contribution, years
# of insurance, an age, years of service. Only the first two are computed.
ThresholdKind = Literal["prim_gunu", "sigortalilik_yili", "yas", "hizmet_yili"]


class CalculationAlternative(ChatModel):
    """One alternative condition of a computed case (task 154c), e.g. "N gün prim" or "X yıl
    sigortalılık ve M gün prim", every number written by code from verified rows."""

    # Code-written: the thresholds of the alternative ("7.000 gün prim").
    label: str
    # The künye of the source the thresholds are quoted from.
    ref: str
    # Days of contribution still missing (threshold - given, never below 0); None: the
    # alternative has no day threshold, or the day count was not given.
    missing_days: Annotated[int, Field(ge=0)] | None = None
    # The date the years-of-insurance condition is (or was) met; None: no such condition, or no
    # start date given.
    years_met_on: date | None = None
    # The earliest date every computed condition of the alternative is met; None: not computable.
    earliest: date | None = None
    # Thresholds of the alternative that are not computed (an age, years with the same employer).
    open_conditions: list[str] = []


class Calculation(ChatModel):
    """What a calculation needs ("brüt ücret gerekli"); since task 154c, in a case that gives a
    start date or a day count, also the result code computed against the verified thresholds
    (md. 29: never the model's arithmetic)."""

    title: str
    needs: list[str] = []
    # The case values the computation used, as written by code ("Prim günü: 5.800").
    inputs: list[str] = []
    alternatives: list[CalculationAlternative] = []
    # The earliest date over the alternatives; None when any alternative is not computable.
    earliest: date | None = None
    # Code-written, user-facing: the result in one sentence (task 29b-3: for an amount, the
    # amounts, with no alternative), the assumptions, the conditions of the result that were not
    # computed.
    summary: str | None = None
    assumptions: list[str] = []
    conditions: list[str] = []

    @model_validator(mode="after")
    def _needs_or_result(self) -> Self:
        if not self.needs and not self.alternatives and not self.summary:
            raise ValueError("a calculation says what it needs or what it computed")
        return self


class ReadSources(ChatModel):
    """ "Okunanlar", written by the harness from its trace, never by the model. The counts are
    those of the distinct sources in `items`; the parts of one document unit count once."""

    statute_articles: Annotated[int, Field(ge=0)]
    decisions: Annotated[int, Field(ge=0)]
    admin_acts: Annotated[int, Field(ge=0)]
    # Task 27c; an answer stored before it has none.
    regulations: Annotated[int, Field(ge=0)] = 0
    general_letters: Annotated[int, Field(ge=0)] = 0
    items: list[CitationRef]

    @model_validator(mode="after")
    def _counts_match_items(self) -> Self:
        def distinct(category: str) -> int:
            # The parts of one document unit ("<key> m.4/1", "<key> m.4/2") are one source.
            return len(
                {
                    whole_citation(c.ref) or c.source_id
                    if category in ("regulation", "general_letter")
                    else c.source_id
                    for c in self.items
                    if c.category == category
                }
            )

        counts = (
            (self.statute_articles, distinct("statute")),
            (self.decisions, distinct("decision")),
            (self.admin_acts, distinct("admin_act")),
            (self.regulations, distinct("regulation")),
            (self.general_letters, distinct("general_letter")),
        )
        if any(stated != actual for stated, actual in counts):
            raise ValueError("counts must match the distinct sources in items")
        return self


class MissingSource(ChatModel):
    ref: str  # the künye of the topic's must-read list, as written there
    reason: MissingReason


class SourceGap(ChatModel):
    """ "Kaynak yetersiz" (md. 25): why no source-backed answer could be given. Written by the
    harness from its trace, never by the model: the topic, the must-read sources that could not
    be read, what the user told, and what would make the question answerable."""

    topic: str
    missing_sources: list[MissingSource]
    # What the user said: known facts and those said not to apply, never the unknown ones.
    given_facts: list[Fact]
    next_step: str

    @model_validator(mode="after")
    def _only_given(self) -> Self:
        if any(f.status == "unknown" for f in self.given_facts):
            raise ValueError("given_facts holds what the user said, not unknown facts")
        return self


def read_stored_answer(data: Any) -> Any:
    """Prepare a stored answer (a dict) for reading. An answer stored before the two-branch limit
    may hold more branches: reading keeps the first `MAX_MISSING_INFO` and moves the rest, by their
    `condition`, to `further_unknowns`, so nothing is hidden. `Answer` itself stays strict: new
    drafts are checked by the gate on the draft schema and never pass through here."""
    if not isinstance(data, dict):
        return data
    branches = data.get("missing_info")
    if not isinstance(branches, list) or len(branches) <= MAX_MISSING_INFO:
        return data
    moved = [b.get("condition") for b in branches[MAX_MISSING_INFO:] if isinstance(b, dict)]
    unknowns = list(data.get("further_unknowns") or [])
    unknowns += [m for m in moved if isinstance(m, str) and m not in unknowns]
    return {**data, "missing_info": branches[:MAX_MISSING_INFO], "further_unknowns": unknowns}


class Answer(ChatModel):
    status: AnswerStatus
    # The type of the question answered; `bilgi` is answered `general` (or with the source gap).
    question_type: QuestionType = "olay"
    # "Verdiğiniz bilgilere göre."
    status_note: str
    headline: str
    fact_chips: list[FactChip]
    points: Annotated[list[AnswerPoint], Field(min_length=1)]
    # Short mode shows the first `short_point_count` points, detailed mode all of them.
    short_point_count: Annotated[int, Field(ge=1)] = 3
    missing_info: Annotated[list[MissingInfo], Field(max_length=MAX_MISSING_INFO)] = []
    # Labels of the critical unknown facts that did not fit in the branches (shown as one line,
    # "netleşmesi gereken diğer bilgiler"); none is hidden. An answer stored before it has none.
    further_unknowns: list[str] = []
    # Task 29b-2. One line each; the facts the answer takes at their ordinary value. An answer
    # stored before it has none.
    assumptions: list[AnswerAssumption] = []
    # "Önemli farklar" of a `bilgi` answer (task 29b-2): what differs inside the rule asked, with
    # sources. Never in a case answer.
    differences: list[AnswerPoint] = []
    # The map of a `general` answer is empty (task 29b-2): it judges no case, so no row is shown.
    holding_map: HoldingMap
    calculations: list[Calculation] = []
    read_sources: ReadSources
    applied_law_date: date
    applied_law_text: str  # "03.10.2026 tarihinde yürürlükte olan metin"
    disclaimer: Literal["Hukuki görüş değildir."] = "Hukuki görüş değildir."
    # Set on the fallback answer that could not pass the gate.
    source_gap: SourceGap | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.short_point_count > len(self.points):
            raise ValueError("short_point_count must not exceed the number of points")
        if not self.holding_map.rows and self.source_gap is None and self.status != "general":
            raise ValueError(
                "an answer rests on a holding map row, unless it is general or says the source gap"
            )
        if len({a.key for a in self.assumptions}) != len(self.assumptions):
            raise ValueError("an assumption is listed once")
        if self.differences and self.question_type != "bilgi":
            raise ValueError("differences belong to a bilgi answer")
        if self.status == "conditional" and not self.missing_info and self.source_gap is None:
            raise ValueError(
                "a conditional answer says what it depends on (missing_info), "
                "unless it says the source gap"
            )
        if self.question_type == "bilgi" and self.status != "general" and self.source_gap is None:
            raise ValueError("a bilgi question is answered general, unless with the source gap")
        if self.status == "general":
            if self.question_type != "bilgi":
                raise ValueError("a general answer answers a bilgi question")
            if any(chip.status == "unknown" for chip in self.fact_chips):
                raise ValueError("a general answer judges no case: it has no unknown fact chip")
            if self.calculations:
                raise ValueError("a general answer has no calculation")
            if any(row.fact_value is not None for row in self.holding_map.rows):
                raise ValueError("a general answer applies its rules to no fact")
        if self.status == "definite":
            if self.missing_info:
                raise ValueError("a definite answer has no missing_info")
            if any(chip.status == "unknown" for chip in self.fact_chips):
                raise ValueError("a definite answer cannot rest on an unknown fact")
            shown = {a.key for a in self.assumptions}
            if any(
                row.result == "unknown" and not shown & set(row.depends_on_facts)
                for row in self.holding_map.rows
            ):
                # Only an assumption (task 29b-2) of a fact the row depends on closes a row that
                # is unknown; it must show. An unrelated assumption closes nothing.
                raise ValueError(
                    "a definite answer has no unknown row in its holding map, "
                    "unless it states the assumption that closes it"
                )
        # md. 25: nothing is cited that was not read.
        read = {item.source_id for item in self.read_sources.items}
        cited = [c for point in self.points for c in point.citations]
        cited += [row.citation for row in self.holding_map.rows] + self.holding_map.citations
        cited += [c for info in self.missing_info for c in info.citations]
        cited += [c for diff in self.differences for c in diff.citations]
        if unread := {c.source_id for c in cited} - read:
            raise ValueError(f"cited but not read: {sorted(unread)}")
        if self.applied_law_date.strftime("%d.%m.%Y") not in self.applied_law_text:
            raise ValueError("applied_law_text must name applied_law_date")
        return self


# Stream events (SSE). `type` is the discriminator.


class StepEvent(ChatModel):
    """A live status line ("Kaynaklar okunuyor"); `node` is the name of the step."""

    type: Literal["step"] = "step"
    node: str
    label: str


class FactsEvent(ChatModel):
    """The facts as understood, and what kind of question they come from: the UI shows the case
    ("Anladığım olay") only for an `olay` question. `domain` None: not decided."""

    type: Literal["facts"] = "facts"
    facts: CaseFacts
    question_type: QuestionType = "olay"
    domain: LawDomain | None = None


class ClarificationEvent(ChatModel):
    type: Literal["clarification"] = "clarification"
    clarification: Clarification


class AnswerEvent(ChatModel):
    type: Literal["answer"] = "answer"
    answer: Answer


class ErrorEvent(ChatModel):
    type: Literal["error"] = "error"
    code: ErrorCode
    params: dict[str, str | int] = {}
    # True: the delivery is still pending on the server, so the same request can be sent again.
    retryable: bool = False
    # With `answer_not_verified`: what was missing.
    source_gap: SourceGap | None = None


class RunUsage(ChatModel):
    models: list[str]
    input_tokens: Annotated[int, Field(ge=0)]
    output_tokens: Annotated[int, Field(ge=0)]
    cost: Annotated[float, Field(ge=0)] | None = None
    latency_ms: Annotated[int, Field(ge=0)]


class DoneEvent(ChatModel):
    """The last event. `turn_id` is the assistant turn the feedback goes to (None when the
    stream ended in an error)."""

    type: Literal["done"] = "done"
    turn_id: uuid.UUID | None = None
    trace_id: str | None = None
    usage: RunUsage | None = None


AnyChatEvent = StepEvent | FactsEvent | ClarificationEvent | AnswerEvent | ErrorEvent | DoneEvent


class ChatEvent(RootModel[Annotated[AnyChatEvent, Field(discriminator="type")]]):
    """One event of the `text/event-stream` of `POST /chat/conversations/{id}/messages`: the SSE
    `event:` line is its `type`, the `data:` line is its JSON."""


# Requests and records.


class ClarificationAnswer(ChatModel):
    question_id: str
    # The text of the answer: an option value, an ISO date, a number or free text. None with
    # `unknown` set ("Bilmiyorum").
    value: Annotated[str, Field(max_length=500)] | None = None
    unknown: bool = False

    @model_validator(mode="after")
    def _one_or_the_other(self) -> Self:
        if self.unknown == (self.value is not None):
            raise ValueError("an answer has a value or says unknown, not both and not neither")
        return self


class MessageRequest(ChatModel):
    """A question (`text`), the answers to the open questions, or the choice to skip them. The
    mode is only the presentation the user has open."""

    request_id: uuid.UUID | None = None
    text: Annotated[str, Field(min_length=1, max_length=4000)] | None = None
    clarification_answers: Annotated[list[ClarificationAnswer], Field(min_length=1)] | None = None
    skip: bool = False
    mode: ChatMode = "short"

    @model_validator(mode="after")
    def _exactly_one(self) -> Self:
        given = [self.text is not None, self.clarification_answers is not None, self.skip]
        if sum(given) != 1:
            raise ValueError("send a text, clarification answers or skip")
        return self


class Turn(ChatModel):
    id: uuid.UUID
    role: Literal["user", "assistant"]
    created_at: datetime
    # User turns carry one of these three (what the user sent).
    text: str | None = None
    clarification_answers: list[ClarificationAnswer] | None = None
    skipped: bool = False
    # Assistant turns carry facts and either a clarification, an answer or the error the turn
    # ended in (stored so that it can get feedback).
    facts: CaseFacts | None = None
    # Of the facts event (task 26b); a turn stored before it is an `olay` with no domain.
    question_type: QuestionType = "olay"
    domain: LawDomain | None = None
    clarification: Clarification | None = None
    answer: Answer | None = None
    error: ErrorEvent | None = None
    trace_id: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _read_stored_answer(cls, data: Any) -> Any:
        if isinstance(data, dict) and "answer" in data:
            return {**data, "answer": read_stored_answer(data["answer"])}
        return data

    @model_validator(mode="after")
    def _role_fields(self) -> Self:
        sent = [self.text is not None, self.clarification_answers is not None, self.skipped]
        replied = [self.facts, self.clarification, self.answer, self.error]
        if self.role == "user":
            if sum(sent) != 1 or any(r is not None for r in replied):
                raise ValueError("a user turn is a text, answers or a skip")
        else:
            if any(sent):
                raise ValueError("an assistant turn has no user input")
            if sum(r is not None for r in (self.clarification, self.answer, self.error)) > 1:
                raise ValueError("a turn asks, answers or fails, only one of them")
            if all(r is None for r in replied):
                raise ValueError(
                    "an assistant turn has facts, a clarification, an answer or an error"
                )
        return self


class Conversation(ChatModel):
    durable_delivery: bool = False
    id: uuid.UUID
    # Empty until the first question is understood; then the title of the case facts.
    title: str
    created_at: datetime
    updated_at: datetime
    # Pinned to the top of the list; at most `PIN_LIMIT` per user.
    pinned: bool = False
    # False for another user's conversation (an admin reads those); only own ones can be pinned.
    own: bool = True


class ConversationDetail(Conversation):
    turns: list[Turn]
    pending_request: MessageRequest | None = None
    # Completed delivery failure that is not an assistant turn (those stored before failed turns
    # were kept, task 19) and not a request awaiting resume.
    terminal_error: ErrorEvent | None = None


class ChatQuota(ChatModel):
    """The day's question allowance; `limit` and `remaining` are None for an unlimited role."""

    limit: int | None
    used: int
    remaining: int | None
    # The next midnight in Türkiye, as UTC.
    resets_at: datetime


class ConversationList(ChatModel):
    items: list[Conversation]


class FeedbackIn(ChatModel):
    rating: Literal["up", "down"] | None = None
    # The point the feedback is about (index into `Answer.points`); None: the whole answer.
    point_index: Annotated[int, Field(ge=0)] | None = None
    kind: FeedbackKind | None = None
    comment: Annotated[str, Field(max_length=4000)] = ""
    # What the right answer is, in the user's words (optional).
    correction: Annotated[str, Field(max_length=4000)] = ""

    @model_validator(mode="after")
    def _says_something(self) -> Self:
        if self.rating is None and self.kind is None and not self.comment and not self.correction:
            raise ValueError("feedback has a rating, a kind or a comment")
        return self


class Feedback(FeedbackIn):
    id: uuid.UUID
    turn_id: uuid.UUID
    created_at: datetime


class FeedbackExport(Feedback):
    """Admin-only feedback export, including the submitting user's identity."""

    user_id: uuid.UUID


FEEDBACK_KINDS: tuple[FeedbackKind, ...] = (
    "wrong_source",
    "wrong_conclusion",
    "missing",
    "unclear",
    "other",
)

# The rating filter of the admin feedback screen; `none` is feedback with no rating.
FeedbackRatingFilter = Literal["up", "down", "none"]


class FeedbackAdminItem(ChatModel):
    """One feedback row of the admin screen (task 37): the feedback, who sent it, the answer it is
    about and the question before it. Stored turns older than the current schema leave the fields
    read from the payload empty."""

    id: uuid.UUID
    rating: Literal["up", "down"] | None
    kind: FeedbackKind | None
    point_index: int | None
    comment: str
    correction: str
    created_at: datetime
    user_id: uuid.UUID
    user_email: str
    user_display_name: str
    turn_id: uuid.UUID
    conversation_id: uuid.UUID
    mode: ChatMode
    model: str | None
    turn_created_at: datetime
    # `Answer.headline` of the turn; None for a turn without an answer.
    answer_headline: str | None
    # The text of `Answer.points[point_index]`; None when the feedback is about the whole answer.
    point_text: str | None
    # The last question the user asked in the conversation before the answer.
    question_text: str | None


class FeedbackAdminList(ChatModel):
    items: list[FeedbackAdminItem]
    # Pass it back as `cursor` for the next page; None on the last page.
    next_cursor: str | None


class FeedbackKindCount(ChatModel):
    kind: FeedbackKind
    count: int


class FeedbackSummary(ChatModel):
    """The counts of the feedback a filter selects (the same filter as the list)."""

    total: int
    up: int
    down: int
    unrated: int
    # Every kind, zero included; feedback with no kind is in `total` only.
    kinds: list[FeedbackKindCount]
