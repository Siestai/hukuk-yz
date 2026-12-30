"""What the models are asked to return. Narrow and typed: a model picks facts, rows, sources and
words; everything else of an `Answer` (read sources, citations, chips, dates, disclaimer) is
written by code from these."""

from collections.abc import Collection
from datetime import date
from typing import Annotated, Any, Literal, Self, get_args

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    WithJsonSchema,
    create_model,
    model_validator,
)

from agent.topics import Topic
from hukuk_models.chat import (
    MAX_MISSING_INFO,
    AnswerStatus,
    AskedAspect,
    CaseFacts,
    FactStatus,
    HoldingResult,
    QuestionType,
    RowAspect,
    ThresholdKind,
)
from hukuk_models.law_domain import LawDomain


class LlmModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class IntakeFact(LlmModel):
    key: str
    # What the user said, in their words; None when the question does not say.
    value: str | None = None
    # For a fact with options: the value of the option the question plainly fits, else None. The
    # user's words alone never pick an option (they would leave the fact unknown and re-asked).
    option: str | None = None
    # `assumed_never` only when the user says the fact does not apply; never from silence.
    status: FactStatus


# The legal-language search queries of the intake (task 26c): at most two, each cut to 25 words.
MAX_SEARCH_QUERIES = 2
MAX_QUERY_WORDS = 25


def _search_queries(value: Any) -> Any:
    """Queries past the limits are cut, not refused: a turn does not fail on a long query. An empty
    one drops; the first `MAX_SEARCH_QUERIES` stay, each cut to `MAX_QUERY_WORDS` words."""
    if value is None:
        return []
    if not isinstance(value, list):
        return value
    queries = [" ".join(q.split()[:MAX_QUERY_WORDS]) for q in value if isinstance(q, str)]
    return [q for q in queries if q][:MAX_SEARCH_QUERIES]


# The determining provisions the intake may name (task 154b): at most three künyes.
MAX_PROVISIONS = 3


def _provisions(value: Any) -> Any:
    """The named künyes, each once, the first `MAX_PROVISIONS`; an empty or non-text item drops,
    more of them are cut, not refused (a turn does not fail on them)."""
    if value is None:
        return []
    if not isinstance(value, list):
        return value
    written = [" ".join(p.split()) for p in value if isinstance(p, str)]
    return list(dict.fromkeys(p for p in written if p))[:MAX_PROVISIONS]


def _asked_aspects(value: Any) -> Any:
    """The aspects the question asks, each once, in the order given; an item that is no aspect
    drops, it does not fail the turn (task 26d)."""
    if value is None:
        return []
    if not isinstance(value, list):
        return value
    known = get_args(AskedAspect)
    return list(dict.fromkeys(a for a in value if a in known))


def _row_aspect(value: Any) -> Any:
    """A row's aspect; anything that is no row aspect (also `dayanak`) is no label: None."""
    return value if value in get_args(RowAspect) else None


# The question analysis of the intake (task 154a, 29b-1). `genel` (a KURAL question): the question
# asks the rule itself and gives no fact to apply; a date, a status or an entry year in it only
# picks the regime. `somut` (an UYGULAMA question): it gives facts of a subject and asks the
# outcome for them, whoever the subject is ("ben", "bir işçi").
QuestionScope = Literal["genel", "somut"]
# How a message stands to the thread's previous question: `devam` continues it (corrects it,
# adds a fact to it, asks it again); `yeni` asks a legal question of its own.
ThreadRelation = Literal["yeni", "devam"]


def _needed_facts(value: Any) -> Any:
    """The fact keys, each once, in the order given; None stays None (no analysis given)."""
    if not isinstance(value, list):
        return value
    return list(dict.fromkeys(k for k in value if isinstance(k, str) and k))


# The facts the intake gives a role other than `ask` (task 29b-1): at most two branch facts.
MAX_BRANCH_FACTS = 2


def _branch_facts(value: Any) -> Any:
    """The branch fact keys, each once, the first `MAX_BRANCH_FACTS`; more are cut, not refused."""
    if value is None:
        return []
    if not isinstance(value, list):
        return value
    keys = dict.fromkeys(k for k in value if isinstance(k, str) and k)
    return list(keys)[:MAX_BRANCH_FACTS]


class IntakeAssumption(LlmModel):
    """A fact the answer assumes at its ordinary value (filter S2, task 29b-1)."""

    key: str
    # The ordinary value as one short Turkish sentence ("Yer altı işi değildir").
    value: str | None = None


def _assumed_facts(value: Any) -> Any:
    """The assumed facts, one per key (the first); an item with no key drops."""
    if value is None:
        return []
    if not isinstance(value, list):
        return value
    seen: dict[str, Any] = {}
    for item in value:
        key = item.get("key") if isinstance(item, dict) else getattr(item, "key", None)
        if isinstance(key, str) and key and key not in seen:
            seen[key] = item
    return list(seen.values())


class IntakeOutput(LlmModel):
    # What the question asks of the rule (task 26d); counts only where the code patterns of
    # `agent.classify.asked_aspects` find none. Empty: no aspect, no aspect rule.
    asked_aspects: Annotated[list[AskedAspect], BeforeValidator(_asked_aspects)] = []
    # The question's scope (task 154a), the model's side of the type: `genel` is `bilgi`,
    # `somut` is `olay` (`question_type`); it decides only where the code signals of
    # `agent.classify` do not. Unset, the question is taken as a case, the safe side.
    scope: QuestionScope = "somut"
    # The message's relation to the thread's previous question (task 154a); None: not given, or
    # there is no previous question. Only `yeni` keeps the earlier facts out of this question.
    relation: ThreadRelation | None = None
    topic: str
    title: str
    event_date: date | None = None
    # The field of law; it counts only for the general template, which has none of its own.
    domain: LawDomain | None = None
    facts: list[IntakeFact]
    # Filter S1, the first step (task 29b-1 review): the key of a given fact that alone decides the
    # outcome the question asks (one unmet cumulative condition, for instance). Set, the three role
    # lists are emptied in code (`facts.fact_roles`): nothing is asked, branched or assumed. None:
    # no such fact, or an intake recorded without this field.
    deciding_fact: str | None = None
    # The role `ask` of the missing facts (filter S4, task 29b-1): the keys of the chosen
    # template's facts that are the input of the number, date or yes/no the question asks, that no
    # branch can stand for and that are given neither in the message nor (for `devam`) in the
    # thread. Only these are asked, of an `olay` question; the template's critical facts bound the
    # list. None: the intake was recorded without this analysis (before task 154a); it asks
    # nothing, and the facts that are unknown stay branches of the answer.
    needed_facts: Annotated[list[str] | None, BeforeValidator(_needed_facts)] = None
    # The role `branch` (filter S3): at most two facts the answer writes as short branches.
    branch_facts: Annotated[list[str], BeforeValidator(_branch_facts)] = []
    # The role `assume` (filter S2): facts an ordinary value closes; the answer assumes them.
    assumed_facts: Annotated[list[IntakeAssumption], BeforeValidator(_assumed_facts)] = []
    # The question rewritten in the language of the statutes and genelges, searched after the
    # question itself (task 26c); none when the question already speaks that language.
    search_queries: Annotated[
        list[str], BeforeValidator(_search_queries), Field(max_length=MAX_SEARCH_QUERIES)
    ] = []
    # The künyes of the provisions that decide this question (task 154b), as the model is sure of
    # them; code reads those the knowledge base has (`kunye.provision_ref`, `nodes.retrieve`). A
    # name never makes a claim citable: a citation still needs a quote of a source read (md. 25).
    provisions: Annotated[
        list[str], BeforeValidator(_provisions), Field(max_length=MAX_PROVISIONS)
    ] = []

    @model_validator(mode="before")
    @classmethod
    def _legacy_question_type(cls, data: Any) -> Any:
        """An intake recorded before task 154a labelled the type itself (`question_type`): it
        is read as the scope it means, so the scope stays the one source of the model's type."""
        if isinstance(data, dict) and "question_type" in data:
            data = dict(data)
            legacy = data.pop("question_type")
            data.setdefault("scope", "genel" if legacy == "bilgi" else "somut")
        return data

    @property
    def question_type(self) -> QuestionType:
        """The model's type of the question: its scope, named as the graph names types."""
        return "bilgi" if self.scope == "genel" else "olay"


class GuardFact(LlmModel):
    """What the ask guard read of one fact about to be asked (task 26c): `not_stated`, or the
    value and the exact words of the message that state it."""

    key: str
    status: Literal["stated", "not_stated"]
    value: str | None = None
    quote: str | None = None


class AskGuardOutput(LlmModel):
    answers: list[GuardFact]


class ThresholdDraft(LlmModel):
    """A number a condition row states (task 154c): kept only if the row's quote has it, with its
    unit, word for word (`agent.case_calc.threshold_in_quote`); code computes with it, never the
    model."""

    kind: ThresholdKind
    value: Annotated[int, Field(ge=1, le=100_000)]
    unit: Literal["gün", "yıl", "yaş"]


# The thresholds one row may state ("X yıldan beri sigortalı ... M gün": two).
MAX_ROW_THRESHOLDS = 3


def _thresholds(value: Any) -> Any:
    """The row's thresholds; an item that is no threshold drops, it does not fail the turn."""
    if value is None:
        return []
    if not isinstance(value, list):
        return value
    kinds, units = get_args(ThresholdKind), ("gün", "yıl", "yaş")
    kept = [
        t
        for t in value
        if isinstance(t, dict)
        and t.get("kind") in kinds
        and t.get("unit") in units
        and isinstance(t.get("value"), int)
        and not isinstance(t.get("value"), bool)
        and 1 <= t["value"] <= 100_000
    ]
    return kept[:MAX_ROW_THRESHOLDS]


def _alternative(value: Any) -> Any:
    """A group id: a short text; anything else is none."""
    if isinstance(value, int) and not isinstance(value, bool):
        value = str(value)
    if not isinstance(value, str) or not value.strip():
        return None
    return value.strip()[:20]


class RowDraft(LlmModel):
    source_id: str
    # The paragraph the condition is in ("1" for m.18/1); None for the whole source.
    sub: Annotated[str, Field(pattern=r"^[\w\- ]{1,20}$")] | None = None
    condition: str
    # The words of the source the condition comes from, copied exactly.
    condition_quote: str
    fact_value: str | None = None
    result: HoldingResult
    # All facts that can reverse this row, including exceptions and aggregation inputs.
    depends_on_facts: list[str] = []
    # What the row says of the right (task 26d); an unknown label is none.
    aspect: Annotated[RowAspect | None, BeforeValidator(_row_aspect)] = None
    # The numbers of the condition (task 154c), each as the quote writes it.
    thresholds: Annotated[list[ThresholdDraft], BeforeValidator(_thresholds)] = []
    # The alternative the row's thresholds belong to: rows of one alternative ("X yıl sigortalılık
    # ve M gün") share an id; another id is an "or" ("N gün"). Code keeps a group only if all its
    # rows cite the same source; ids are scoped to the draft (`holding.thresholds_of`).
    alternative: Annotated[str | None, BeforeValidator(_alternative)] = None


class HoldingDraft(LlmModel):
    rows: list[RowDraft]


# The provisions the gap read may ask for (task 39): at most three, as the intake's.
MAX_GAP_PROVISIONS = 3


class GapProvision(LlmModel):
    ref: str
    # One sentence: which unknown row the provision would decide. Never traced (it may carry the
    # case's words); only the künye is.
    reason: str


class GapReadDraft(LlmModel):
    """The provisions that would decide the rows the holding map left unknown (task 39)."""

    provisions: list[GapProvision] = []

    @model_validator(mode="after")
    def _cut(self) -> "GapReadDraft":
        """More than `MAX_GAP_PROVISIONS` are cut, not refused: a turn does not fail on them."""
        self.provisions = self.provisions[:MAX_GAP_PROVISIONS]
        return self


class RuleRowDraft(LlmModel):
    """A row of the map of rules of a `bilgi` question: a condition of the norm and its words. No
    case is judged, so the model writes no fact value and no result; code sets them."""

    source_id: str
    sub: Annotated[str, Field(pattern=r"^[\w\- ]{1,20}$")] | None = None
    condition: str
    # The words of the source the condition comes from, copied exactly.
    condition_quote: str
    aspect: Annotated[RowAspect | None, BeforeValidator(_row_aspect)] = None


class RuleMapDraft(LlmModel):
    rows: list[RuleRowDraft]

    def as_holding(self) -> HoldingDraft:
        """The rows as holding rows applied to no case: no fact value, the neutral `unknown`
        result, no dependency. The checks of `holding.verify_rows` apply to them unchanged."""
        return HoldingDraft(
            rows=[
                RowDraft(
                    source_id=r.source_id,
                    sub=r.sub,
                    condition=r.condition,
                    condition_quote=r.condition_quote,
                    result="unknown",
                    aspect=r.aspect,
                )
                for r in self.rows
            ]
        )


class CitationPick(LlmModel):
    source_id: str
    sub: Annotated[str, Field(pattern=r"^[\w\- ]{1,20}$")] | None = None
    # Exact words of the source; the gate drops a citation whose quote is not in the source.
    quote: str | None = None
    used_for: str | None = None


class PointDraft(LlmModel):
    text: str
    citations: list[CitationPick]


class MissingDraft(LlmModel):
    fact_key: str | None = None
    condition: str
    result: str
    citations: list[CitationPick] = []


class AssumptionDraft(LlmModel):
    """An assumption the draft's answer rests on (task 29b-2): the key of one of the assumptions
    the prompt lists, and the one line the answer shows ("Yer altı işi değildir")."""

    key: str
    text: str


class DraftOutput(LlmModel):
    status: AnswerStatus
    headline: str
    # The `row` numbers of the holding map rows whose result the headline states; the gate
    # refuses a headline that names none of them.
    headline_rows: list[int]
    points: Annotated[list[PointDraft], Field(min_length=1)]
    missing_info: list[MissingDraft] = []
    # Task 29b-2: the listed assumptions the answer rests on; the gate keeps those the list has.
    assumptions: list[AssumptionDraft] = []
    # Task 29b-2, a `bilgi` answer only: what differs inside the rule asked ("Önemli farklar"),
    # each with its source. Dropped from a case answer.
    differences: list[PointDraft] = []
    reasoning_summary: str


def draft_output_type(
    topic: Topic,
    facts: CaseFacts,
    *,
    question_type: QuestionType = "olay",
    original: DraftOutput | None = None,
    needed: Collection[str] | None = None,
) -> type[DraftOutput]:
    """Request-local key vocabulary and coverage; rewrite may change generated words only.

    Critical coverage is visible in the generation schema, not a claim of source support.
    The internal/public draft still serializes missing_info as an array.
    No shared model or schema is mutated.

    A `bilgi` question judges no case: its draft is `general`, and no unknown fact must have a
    branch (its branches are what varies with the case, optional). An `olay` draft is `definite`
    or `conditional`, with a branch for each of the first two unknown critical facts (of `needed`,
    the facts the question analysis says change this answer: `facts.critical_unknown`).
    """
    from agent.facts import critical_unknown

    general = question_type == "bilgi"
    status_type: Any = Literal["general"] if general else Literal["definite", "conditional"]

    keys = [f.key for f in topic.facts]
    # The provider is offered the template's keys only; a key outside them that still comes
    # back in an additional entry is parsed, and the gate has it corrected once, then drops it.
    key_type = Annotated[
        str | None,
        WithJsonSchema(
            {"anyOf": [{"type": "string", "enum": keys}, {"type": "null"}]}
            if keys
            else {"type": "null"}
        ),
    ]
    missing_type = create_model(
        "RequestMissingDraft", __base__=MissingDraft, fact_key=(key_type, None)
    )
    # At most two branches (task 29b-2): the first two critical unknown facts must be one; the
    # rest are named in a line of the answer, not asked of the model as branches.
    critical = [] if general else critical_unknown(topic, facts, needed)[:MAX_MISSING_INFO]
    required = frozenset(critical)
    frozen = _rewrite_structure(original) if original is not None else None

    class RequestDraftOutput(DraftOutput):
        @model_validator(mode="after")
        def request_contract(self) -> Self:
            represented = {m.fact_key for m in self.missing_info}
            if uncovered := required - represented:
                raise ValueError(f"Missing critical unknown facts: {sorted(uncovered)}")
            if frozen is not None and _rewrite_structure(self) != frozen:
                raise ValueError("Rewrite changed identifiers, citations or structure")
            return self

    missing_annotation: Any = list[missing_type]
    missing_default: Any = []
    if required:
        # Each required property carries the actual generated entry, never a coverage flag.
        # Keep the enum on additional entries; no null/invented key can replace a critical entry.
        critical_types = {
            key: create_model(
                f"CriticalMissing_{key}",
                __base__=MissingDraft,
                fact_key=(Annotated[Literal[key], Field(json_schema_extra={"enum": [key]})], ...),
            )
            for key in critical
        }
        critical_fields: dict[str, Any] = {
            key: (entry, ...) for key, entry in critical_types.items()
        }
        critical_type = create_model(
            "CriticalMissingInfo",
            __base__=LlmModel,
            **critical_fields,
        )
        wire_type = create_model(
            "MissingInfoCoverage",
            __base__=LlmModel,
            critical=(critical_type, ...),
            additional=(list[missing_type], []),
        )

        def from_wire(value: Any) -> Any:
            # Arrays remain valid internal input, with the same coverage validator below.
            # The provider is offered only the keyed object schema.
            if not isinstance(value, dict):
                return value
            wire = wire_type.model_validate(value).model_dump()
            entries = wire["critical"]
            additional = wire["additional"]
            if original is None:
                return [*entries.values(), *additional]
            # A rewrite retains the original array order, including nulls and duplicates.
            ordered = []
            for entry in original.missing_info:
                if entry.fact_key in entries:
                    ordered.append(entries.pop(entry.fact_key))
                elif additional:
                    ordered.append(additional.pop(0))
            return [*ordered, *entries.values(), *additional]

        missing_annotation = Annotated[
            list[missing_type], BeforeValidator(from_wire, json_schema_input_type=wire_type)
        ]
        missing_default = ...

    return create_model(
        "RequestDraftOutput",
        __base__=RequestDraftOutput,
        status=(status_type, ...),
        missing_info=(missing_annotation, missing_default),
    )


def _rewrite_structure(draft: DraftOutput) -> dict[str, Any]:
    data = draft.model_dump(mode="json")
    for field in ("headline", "reasoning_summary"):
        data.pop(field)
    for point in [*data["points"], *data["differences"]]:
        point.pop("text")
    for assumed in data["assumptions"]:
        assumed.pop("text")
    for missing in data["missing_info"]:
        missing.pop("condition")
        missing.pop("result")
    # used_for is generated language; all other citation fields are immutable.
    for item in [*data["points"], *data["differences"], *data["missing_info"]]:
        for pick in item["citations"]:
            pick.pop("used_for")
    return data
