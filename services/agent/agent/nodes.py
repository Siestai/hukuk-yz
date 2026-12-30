"""The six nodes of the graph. Each one is orchestration: it takes what the state holds, calls a
pure module (facts, plan, holding, gate) or a model, asks the knowledge base, and writes the
result back. The legal rules live in those modules, not here."""

import asyncio
import logging
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal, NamedTuple, Protocol, TypedDict

from langgraph.config import get_stream_writer
from langgraph.types import interrupt
from pydantic import BaseModel
from pydantic_ai.exceptions import UnexpectedModelBehavior

from agent import prompts
from agent.amount_calc import amount_calculation, wage_pick
from agent.case_calc import RowThreshold, case_calculation, computes
from agent.classify import (
    Aspects,
    Classified,
    asked_aspects,
    asks_of_its_own,
    asks_when_ahead,
    classify,
    gives_facts_only,
)
from agent.facts import (
    Assumption,
    alias_picks,
    apply_answers,
    build_facts,
    clarification_for,
    critical_unknown,
    fact_roles,
    follow_up,
    guard_fill,
    needed_of,
    needed_without,
    said_in_message,
    status_order,
    today_tr,
    with_aspect_facts,
    with_facts,
)
from agent.gate import (
    SCHEMA_FAILED,
    GateDrops,
    check_draft,
    cited_by_status,
    draft_texts,
    holding_issue,
    not_answered,
    progressive_in,
    progressive_sentences,
)
from agent.holding import (
    CHARS_PER_TOKEN,
    Verified,
    _row_key,
    _same_row,
    assumed_unknown_rows,
    grouping_feedback,
    holding_feedback,
    holding_input,
    is_thin,
    thin_feedback,
    thresholds_of,
    union_verified,
    verify_rows,
)
from agent.insufficient import source_gap
from agent.kb import GROUP_CATEGORIES, KbClient, KbHit, Unreadable
from agent.kunye import (
    admin_act_section,
    document_keys,
    document_match,
    mapped,
    named_document,
    parent_section,
    provision_ref,
)
from agent.llm import Llm, StopRun
from agent.llm_schemas import (
    MAX_BRANCH_FACTS,
    AskGuardOutput,
    GapReadDraft,
    HoldingDraft,
    IntakeOutput,
    RuleMapDraft,
    ThreadRelation,
    draft_output_type,
)
from agent.plan import NAMED_LAW_QUOTA, Plan, _article, make_plan, statute_first
from agent.sources import (
    MAX_NAMED_SOURCE_CHARS,
    MAX_SOURCE_CHARS,
    ReadSource,
    as_read_source,
    citation,
    covers,
    merge,
    shown,
    split_ref,
    unit_of,
    valid_on,
)
from agent.topics import GENERAL, SourceRef, Topic, get_topic, load_topics
from agent.trace import current_trace
from hukuk_models.chat import (
    AskedAspect,
    CaseFacts,
    CitationRef,
    Clarification,
    ClarificationAnswer,
    FactsEvent,
    HoldingRow,
    MissingReason,
    QuestionType,
    StepEvent,
)
from hukuk_models.document_kunye import document_kunye
from hukuk_models.law_domain import LawDomain
from hukuk_models.statute_groups import (
    STATUTE_GROUP,
    STATUTE_NAMED_QUOTA,
    STATUTE_RELATED_GROUP,
    named_group_law,
)

logger = logging.getLogger(__name__)

# The draft is made once more when it fails the gate (docs/tasks/17-agent-v1.md); the last one
# loses its "-iyor" sentences instead (task 19). A holding map with rows the model can mend (a key
# the template does not have, a quote not in the text read, an "-iyor" form) is made once more
# too, told all of it at once; then those rows drop.
DRAFT_ATTEMPTS = 2
# Hits of a free search that are read. Raised from 5 to 8 so that the sections of a genelge the
# search finds are not crowded out by other categories; the per-source and total character budgets
# (`sources.py`) are unchanged, and the parents these hits bring are capped by `PARENT_READS`.
SEARCH_LIMIT = 8
# The sources a query's free search adds to the read, over all queries (task 25c; before it,
# IB-001 read 40 of them and the holding map got 53 sources). What the template requires
# (`must_read`) and what the question names by künye are read first and do not count; a free hit
# on a source already read costs nothing either. The per-type quotas of one query are in `plan.py`.
# The cap is split per source type (`kb.GROUP_CATEGORIES`, task 27c: each type its own), so the
# raw-question query (the first, and the one that finds most) cannot starve the topic queries
# after it; within a type the read order is kept. Task 27e (review; the rule of 27c, each list its
# own quota): the core statutes have `FREE_PER_CATEGORY`, each law the question names that is not
# core (at most `plan.MAX_NAMED_LAWS`) its own `FREE_PER_NAMED_LAW` and the laws added after the
# core list their own `FREE_STATUTE_RELATED`, so neither starves the core statutes of the topic
# queries nor is starved by them. All are statutes in `cap_sources` (after the core statutes of
# the same query, `statute_first`), and `TOTAL_READ_CAP` binds them all.
FREE_PER_CATEGORY = 5
FREE_PER_NAMED_LAW = NAMED_LAW_QUOTA
FREE_STATUTE_RELATED = 2
FREE_SEARCH_SOURCES = len(GROUP_CATEGORIES) * FREE_PER_CATEGORY
# The sources that reach the holding map in one turn, whatever brought them in (task 25d; after
# 25c, IB-001 still read 34: must_read, named sources and their parent sections are outside the free
# cap). Kept in this order: must_read, named (künye) not must_read, parents of those, then the free
# sources in K10 order (task 27c): statute, regulation, admin_act (and the parents of free
# sections), general_letter, decision. A must_read that does not fit goes to `missing` as
# `truncated`. A document unit read in parts ("m.4/1", "m.4/2") is one source here
# (`sources.unit_of`); its parts stay within the holding map's character budget (`holding_input`).
TOTAL_READ_CAP = 30
# The tiers of `cap_sources` after the first three (must_read 0, named 1, their parents 2): one per
# type in the order of the grouped search, the parents of free genelge sections right after them.
_FREE_TIERS = {
    c: 3 + n + (n > GROUP_CATEGORIES.index("admin_act")) for n, c in enumerate(GROUP_CATEGORIES)
}
_FREE_PARENT_TIER = _FREE_TIERS["admin_act"] + 1
_LAST_TIER = max(_FREE_TIERS.values())


def free_list(hit: KbHit) -> str:
    """The free read budget a hit counts against (`FREE_PER_CATEGORY`): its type, or for a
    statute of a named law or of the later laws, that list (task 27e)."""
    if hit.category == "statute" and hit.group is not None and hit.group != STATUTE_GROUP:
        return hit.group
    return hit.category


def free_budget(key: str) -> int:
    """The sources a turn's free searches may add to the read from one list (`free_list`)."""
    if named_group_law(key) is not None:
        return FREE_PER_NAMED_LAW
    return FREE_STATUTE_RELATED if key == STATUTE_RELATED_GROUP else FREE_PER_CATEGORY


def free_search_cap(laws: Sequence[str]) -> int:
    """All the free budgets of a turn whose plan names `laws`."""
    return FREE_SEARCH_SOURCES + FREE_STATUTE_RELATED + FREE_PER_NAMED_LAW * len(laws)


# The sections of a genelge named as a whole ("2020/8") that are read, of those the search finds.
WHOLE_ACT_SECTIONS = 6
# The parent sections read in one retrieval, whatever the number of hits: a parent is context, not a
# source the template required, so it does not grow the read budget.
PARENT_READS = WHOLE_ACT_SECTIONS
# The ask guard's model call (task 26c) waits this long; then the questions are asked as they were.
ASK_GUARD_SECONDS = 20.0
# Task 39: the gap read, the one extra round after the holding map, asks for at most this many
# provisions and waits this long for the model; then the turn goes on as it was.
GAP_READ_QUOTA = 3
GAP_READ_SECONDS = 30.0
# Why the gap read has its own quota of three outside `TOTAL_READ_CAP`: that cap shapes the
# free search, whose sources compete for the holding input; the gap sources are named by a model
# that has seen what the first round could not decide, so they are read like the provisions of
# the intake (the named limit, shown to the holding map as required sources, first). Three
# keeps the whole read at `TOTAL_READ_CAP + GAP_READ_QUOTA` at most, and the holding input's
# own character budget (`holding_input`) still binds what the model is shown.

STEP_LABELS = {
    # Neutral: the step is shown before the question's type is known (task 26b).
    "intake": "Soru inceleniyor",
    "clarify": "Eksik bilgiler belirleniyor",
    "plan": "Okunacak kaynaklar belirleniyor",
    "retrieve": "Kaynaklar okunuyor",
    "holding_map": "Hüküm haritası çıkarılıyor",
    "gap_read": "Eksik hüküm okunuyor",
    "draft": "Cevap hazırlanıyor ve atıflar doğrulanıyor",
}


class State(TypedDict, total=False):
    """The graph state: JSON only, so that the Postgres checkpoint can hold it. `facts` and
    `topic` stay across the turns of a thread; the rest is made anew for every question."""

    delivery: dict[str, Any]
    question: str
    topic: str
    facts: dict[str, Any]
    clarification: dict[str, Any] | None
    plan: dict[str, Any]
    read: list[dict[str, Any]]
    unread: list[str]
    missing: list[dict[str, Any]]
    rows: list[dict[str, Any]]
    # The verified thresholds of the rows (task 154c, `case_calc.RowThreshold.as_state`).
    thresholds: list[dict[str, Any]]
    answer: dict[str, Any] | None
    # The "kaynak yetersiz" content of a fallback (`SourceGap`); None otherwise.
    source_gap: dict[str, Any] | None
    # Whether the answers of this question already got their one follow-up clarification.
    followed_up: bool
    # The question's type and field (`agent.classify`): a `bilgi` question asks nothing, its map
    # is a map of rules and its answer is `general`; `olay` is the case flow.
    question_type: QuestionType
    domain: LawDomain | None
    # The intake's legal-language search queries of this question (task 26c).
    search_queries: list[str]
    # What the question asks of the rule (task 26d, `agent.classify.asked_aspects`).
    asked_aspects: list[AskedAspect]
    # The question this turn answers (task 154a): the message, or, for a message that continues
    # the former question and asks nothing itself ("Olay tarihi 01.12.2026"), the former
    # question with the message after it. Plan, holding map and draft answer it; it stays in the
    # checkpoint for the next turn. Never traced (the user's words, KVKK md.31).
    asked_question: str
    # The facts the intake gave the role `ask` (`IntakeOutput.needed_facts`, task 29b-1); None: no
    # analysis (a thread from before task 154a): nothing is asked, `facts.critical_unknown`
    # counts every critical unknown fact a branch.
    needed_facts: list[str] | None
    # The role `branch`: the facts the answer writes as short branches (at most two).
    branch_facts: list[str]
    # The role `assume`: `facts.Assumption`s as dicts; the draft takes them as given, never asks.
    assumptions: list[dict[str, str]]
    # The holding rows (source id, quote) that are `unknown` for an assumed fact alone (task
    # 29b-2): they do not stop a definite answer, which then states the assumption.
    assumed_rows: list[list[str]]
    # The determining provisions the intake named (task 154b), as parsed künyes
    # (`kunye.provision_ref`; `{"ref", "category"}`): never the model's own words.
    provisions: list[dict[str, Any]]
    # The gap read of this question (task 39): None until the node ran, then
    # `{"reason", "requested", "read"}` (künyes). Set once per question: no loop.
    gap_read: dict[str, Any] | None
    gate: dict[str, Any]
    # The dropped rows as the model wrote them; only with `Deps.keep_dropped_text`.
    dropped_text: list[dict[str, str]]


class Node(Protocol):
    async def __call__(self, state: State) -> dict[str, Any]: ...


@dataclass(frozen=True)
class Deps:
    llm: Llm
    kb: KbClient
    today: Callable[[], date] = today_tr
    # Keep the raw quotes of the dropped rows in the state (`dropped_text`): the eval only, whose
    # questions are public; never in the trace or the log.
    keep_dropped_text: bool = False


def _step(node: str) -> None:
    get_stream_writer()(StepEvent(node=node, label=STEP_LABELS[node]).model_dump(mode="json"))


def _facts_event(facts: CaseFacts, question_type: QuestionType, domain: LawDomain | None) -> None:
    event = FactsEvent(facts=facts, question_type=question_type, domain=domain)
    get_stream_writer()(event.model_dump(mode="json"))


def _dumps(items: list[BaseModel]) -> list[dict[str, Any]]:
    return [i.model_dump(mode="json") for i in items]


class Missing(TypedDict):
    """A source that was to be read and was not, for the trace and the source gap."""

    ref: str
    reason: MissingReason


def _missing(ref: str, reason: MissingReason) -> Missing:
    return {"ref": ref, "reason": reason}


async def _read_parents(
    kb: KbClient,
    found: Sequence[ReadSource],
    as_of: date,
    tried: set[str],
    have: Iterable[ReadSource] = (),
) -> list[ReadSource]:
    """The parent sections of the genelge sections `found` ("2.5.1.6": "2.5"), read whole. One
    that is already read (`have`, `found`) or was tried (`tried`, which this adds to), or cannot
    be read, is left out: a parent is read for the context it gives, it is not a source the
    template required. At most `PARENT_READS` are tried in all (`tried` counts them)."""
    seen = tried | {s.ref for s in [*have, *found]}
    parents = []
    for source in found:
        parent = parent_section(source.ref) if source.category == "admin_act" else None
        if parent is None or parent in seen:
            continue
        if len(tried) >= PARENT_READS:
            break
        seen.add(parent)
        tried.add(parent)
        read = await kb.read_section(parent, as_of)
        if isinstance(read, Unreadable):
            continue
        if (section := as_read_source(read)) is not None and valid_on(section, as_of):
            parents.append(section)
    return parents


# The categories read unit by unit (a genelge section, a unit of a yönetmelik, tebliğ or genel
# yazı), not by a search for their künye.
_UNIT_CATEGORIES = ("admin_act", "regulation", "general_letter")


def _whole(ref: SourceRef) -> str | None:
    """The genelge ("2020/8") or document (its key) a künye names whole; None for a künye of one
    section or unit, or not of these categories."""
    if ref.category == "admin_act":
        act = admin_act_section(ref.ref)
        return act.act if act is not None and act.section is None else None
    doc = document_kunye(ref.ref)
    return doc.key if doc is not None and doc.unit is None else None


# The document units read in one node run, by künye and date (`_resolve` reads a unit to find its
# key; the read after it takes the same result instead of reading it again).
UnitReads = dict[tuple[str, date], list[KbHit] | Unreadable]


async def _document_unit(
    kb: KbClient, ref: str, as_of: date, reads: UnitReads | None
) -> list[KbHit] | Unreadable:
    """`kb.read_unit`, once per künye and date within `reads`."""
    if reads is not None and (ref, as_of) in reads:
        return reads[(ref, as_of)]
    read = await kb.read_unit(ref, as_of)
    if reads is not None:
        reads[(ref, as_of)] = read
    return read


async def _read_unit(
    kb: KbClient, ref: str, category: str, as_of: date, reads: UnitReads | None = None
) -> list[KbHit] | Unreadable:
    """A genelge section (`read_section`) or a document unit (`read_unit`: the unit, or its
    parts), whole."""
    if category == "admin_act":
        read = await kb.read_section(ref, as_of)
        return read if isinstance(read, Unreadable) else [read]
    return await _document_unit(kb, ref, as_of, reads)


async def _read_units(
    kb: KbClient,
    ref: SourceRef,
    as_of: date,
    queries: Sequence[str],
    tried: set[str],
    reads: UnitReads | None = None,
) -> tuple[list[ReadSource], list[Missing]]:
    """The genelge sections or document units `ref` names, each read whole. A künye of the whole
    act ("2020/8") or document (its key) names the first `WHOLE_ACT_SECTIONS` units of it that
    the search finds for `queries`; every one of them that is not read is missing with its own
    reason, and the act itself when none is read."""
    whole = _whole(ref)
    wanted = [] if whole is not None else [ref.ref]
    if whole is not None:
        for query in queries:
            hits = await kb.search(
                query, categories=[ref.category], as_of=as_of, limit=SEARCH_LIMIT
            )
            wanted += [h.ref for h in hits if covers(h.ref, whole) and h.ref not in wanted]
        wanted = wanted[:WHOLE_ACT_SECTIONS]
    sources = []
    missing = []
    for unit in wanted:
        read = await _read_unit(kb, unit, ref.category, as_of, reads)
        if isinstance(read, Unreadable):
            missing.append(_missing(unit, read.reason))
            continue
        # A unit read in parts is read only if every part is.
        found = [s for h in read if (s := as_read_source(h)) is not None]
        if not found or len(found) < len(read):
            missing.append(_missing(unit, "not_found"))
        elif not all(valid_on(s, as_of) for s in found):
            missing.append(_missing(unit, "not_in_force"))
        else:
            sources += found
    if whole is not None and not sources:
        missing.insert(0, _missing(ref.ref, "not_found"))
    sources += await _read_parents(kb, sources, as_of, tried)
    return sources, missing


async def _resolve(
    kb: KbClient, ref: SourceRef, as_of: date, reads: UnitReads | None = None
) -> SourceRef:
    """A regulation named as a person writes it ("Yıllık Ücretli İzin Yönetmeliği m.4") as the
    künye of the knowledge base: the first key it may be (`kunye.document_keys`) that has a
    document, else the document a search for the name finds whose key the name means
    (`kunye.document_match`: the longest word suffix of the name, so "İş Kanunu ve Yıllık Ücretli
    İzin Yönetmeliği" finds the izin yönetmeliği). Any other künye, and a name neither finds, as
    it is (`unresolved`). The units read on the way are kept in `reads` for the read after."""
    named = named_document(ref.ref) if ref.category == "regulation" else None
    if named is None:
        return ref
    for key in document_keys(named):
        read = await _document_unit(kb, f"{key} {named.unit}", as_of, reads)
        if not (isinstance(read, Unreadable) and read.reason == "not_found"):
            return ref.model_copy(update={"ref": f"{key} {named.unit}"})
    name = " ".join([*named.words, named.head])
    hits = await kb.search(name, categories=["regulation"], as_of=as_of, limit=SEARCH_LIMIT)
    found = [doc.key for h in hits if (doc := document_kunye(h.ref)) is not None]
    if (match := document_match(named, found)) is not None:
        return ref.model_copy(update={"ref": f"{match} {named.unit}"})
    return ref


def unresolved(ref: SourceRef) -> bool:
    """`ref` is still a regulation's name after `_resolve`: no document of the knowledge base."""
    return ref.category == "regulation" and named_document(ref.ref) is not None


async def _read_ref(
    kb: KbClient,
    ref: SourceRef,
    as_of: date,
    queries: Sequence[str] = (),
    tried: set[str] | None = None,
    reads: UnitReads | None = None,
) -> tuple[list[ReadSource], list[Missing]]:
    """Reads the source `ref` names, in the version in force on `as_of`: the whole article,
    genelge section or document unit, or the passages of a decision the search returns. The
    second value names what was not read and why; with no source read, `ref` itself is among
    them. A regulation named by its name is read once the caller has resolved it (`_resolve`)."""
    if not mapped(ref):
        return [], [_missing(ref.ref, "unmapped")]
    if ref.category in _UNIT_CATEGORIES:
        return await _read_units(kb, ref, as_of, queries, set() if tried is None else tried, reads)
    # The künye of the article, so that the hit holds its other paragraphs too.
    if ref.category == "statute":
        hits = await kb.read_article(split_ref(ref.ref)[0], as_of)
    else:
        hits = await kb.search(ref.ref, categories=[ref.category], as_of=as_of, limit=SEARCH_LIMIT)
    source = next(
        (
            s
            for h in hits
            if covers(h.ref, ref.ref)
            and (s := as_read_source(h)) is not None
            and valid_on(s, as_of)
        ),
        None,
    )
    return ([source], []) if source is not None else ([], [_missing(ref.ref, "not_found")])


async def _read_named(
    kb: KbClient,
    ref: SourceRef,
    as_of: date,
    queries: Sequence[str],
    tried: set[str],
    reads: UnitReads | None = None,
) -> tuple[SourceRef | None, list[ReadSource]]:
    """Reads a provision the model named (task 154b, task 39): resolved and read. Which bands
    come back is the app's setting (`KB_TEST_SOURCE_BANDS`, decision K1); the agent filters none.
    Returns the resolved künye and what was read, or `(None, [])` when the knowledge base returns
    it in no band it is allowed to: that is only counted, never cited, never reported unread."""
    target = await _resolve(kb, ref, as_of, reads)
    sources: list[ReadSource] = []
    if not unresolved(target):
        sources, _ = await _read_ref(kb, target, as_of, queries, tried, reads)
    if not any(covers(s.ref, target.ref) for s in sources):
        return None, []
    return target, sources


def gap_trigger(state: State) -> str | None:
    """Why the gap read runs after the holding map (task 39), or None: a row is `unknown` (one
    that stays so for an assumed fact alone does not count) or no row was verified, and the gap
    read of this question has not run. A `bilgi` question judges no case: its map is of rules,
    every row `unknown` by code, and it never triggers."""
    if state.get("gap_read") is not None or state.get("question_type", "olay") == "bilgi":
        return None
    rows = [HoldingRow.model_validate(r) for r in state.get("rows", [])]
    if not rows:
        return "no_rows"
    return "unknown_rows" if _unknown_rows(state, rows) else None


def _unknown_rows(state: State, rows: Sequence[HoldingRow]) -> list[HoldingRow]:
    assumed = [(r[0], r[1]) for r in state.get("assumed_rows", [])]
    return [
        r
        for r in rows
        if r.result == "unknown" and not any(_same_row(_row_key(r), k) for k in assumed)
    ]


def after_holding_map(state: State) -> str:
    return "gap_read" if gap_trigger(state) is not None else "draft"


def after_gap_read(state: State) -> str:
    """The holding map runs once more only when the gap read brought a source in."""
    gap = state.get("gap_read") or {}
    return "holding_map" if gap.get("read") else "draft"


def cap_sources(
    read: Sequence[ReadSource],
    must_read: Sequence[SourceRef],
    named: set[str],
    free: set[str],
    cap: int = TOTAL_READ_CAP,
) -> tuple[list[ReadSource], list[tuple[ReadSource, int]]]:
    """At most `cap` of `read`, in the priority order of `TOTAL_READ_CAP`, each source counted
    once (a parent already read is one source). Returns the kept sources in their read order and
    the cut ones with their tier (0 must_read, 1 named but not must_read, 2 parent of those,
    3 free statute, 4 free regulation, 5 free admin_act, 6 free parent, 7 free general letter,
    8 free decision: `_FREE_TIERS`). Within a tier the read order stands: the sources read first
    are kept, the ones read last are cut."""

    def is_must(s: ReadSource) -> bool:
        return any(covers(s.ref, r.ref) for r in must_read)

    top = [s for s in read if is_must(s) or s.source_id in named]
    parents = {p for s in top if s.category == "admin_act" and (p := parent_section(s.ref))}
    tiers: dict[str, int] = {}
    for s in read:
        if is_must(s):
            tier = 0
        elif s.source_id in named:
            tier = 1
        elif s.ref in parents:
            tier = 2
        elif s.category == "admin_act" and s.source_id not in free:
            tier = _FREE_PARENT_TIER
        else:
            tier = _FREE_TIERS.get(s.category, _LAST_TIER)
        tiers[s.source_id] = tier
    # The parts of one document unit are one source (`unit_of`): kept or cut together, in the
    # best tier of any of them and at the place of the first.
    units: dict[str, list[int]] = {}
    for i, s in enumerate(read):
        units.setdefault(unit_of(s), []).append(i)
    unit_tier = {u: min(tiers[read[i].source_id] for i in idx) for u, idx in units.items()}
    order = sorted(units, key=lambda u: (unit_tier[u], units[u][0]))
    keep = {i for u in order[:cap] for i in units[u]}
    kept = [s for i, s in enumerate(read) if i in keep]
    cut = [(read[i], unit_tier[u]) for u in order[cap:] for i in units[u]]
    return kept, cut


def _named(ref: SourceRef) -> bool:
    """`ref` names one statute article, genelge section or document unit, not a whole act or
    document, nor a decision."""
    if ref.category == "statute":
        return True
    return ref.category in _UNIT_CATEGORIES and mapped(ref) and _whole(ref) is None


async def _question_sources(
    kb: KbClient, topic: Topic, keys: list[str], as_of: date
) -> dict[str, CitationRef]:
    """The citations behind the "neden soruyorum" of the questions of `keys`."""
    wanted = {
        b.ref: b
        for key in keys
        if (tf := topic.fact(key)) and tf.question
        for b in tf.question.basis
    }
    found = {}
    reads: UnitReads = {}
    for ref, basis in wanted.items():
        resolved = await _resolve(kb, basis, as_of, reads)
        sources, _ = await _read_ref(kb, resolved, as_of, reads=reads)
        if sources:
            found[ref] = citation(sources[0], sub=split_ref(ref)[1].removeprefix("/") or None)
    return found


class Guarded(NamedTuple):
    """The facts after the ask guard, and its trace: `checked`, `filled` (key, value, quote length,
    `from` model or quote), `rejected` (key, reason; a date's `value_shape`), or the `error` that
    left the questions as they were."""

    facts: CaseFacts
    trace: dict[str, Any]


def _query_origin(number: int, query: str, plan: Plan) -> str:
    """Who wrote the free search query, for the trace (the text itself is not traced)."""
    if query in plan.model_queries:
        return f"model:{plan.model_queries.index(query) + 1}"
    return "question" if number == 0 else f"template:{number - len(plan.model_queries)}"


@dataclass(frozen=True)
class Thread:
    """What the thread holds of its former turn, as the intake reads it (task 154a). Empty: the
    message is the first of the thread."""

    facts: CaseFacts | None = None
    topic: str | None = None
    question_type: QuestionType | None = None
    # The question the former turn answered (`State.asked_question`); None in a thread from
    # before task 154a.
    question: str | None = None
    search_queries: Sequence[str] = ()
    needed_facts: list[str] | None = None
    branch_facts: Sequence[str] = ()
    assumptions: Sequence[Assumption] = ()
    provisions: Sequence[SourceRef] = ()

    @classmethod
    def of(cls, state: State) -> "Thread":
        previous = state.get("facts")
        if not previous:
            return cls()
        return cls(
            facts=CaseFacts.model_validate(previous),
            topic=state.get("topic"),
            # A thread from before task 26b counts as a case.
            question_type=state.get("question_type", "olay"),
            question=state.get("asked_question"),
            search_queries=state.get("search_queries", []),
            needed_facts=state.get("needed_facts"),
            branch_facts=state.get("branch_facts", []),
            assumptions=[Assumption(**a) for a in state.get("assumptions", [])],
            provisions=[SourceRef.model_validate(p) for p in state.get("provisions", [])],
        )


RelationBy = Literal["model", "code"]


class IntakeDecision(NamedTuple):
    """What the intake decides of a message before any source is read (task 154a): the template,
    the facts, the type, the message's relation to the thread, the question answered and the
    facts to ask. `agent.eval_types --asks` measures this alone."""

    out: IntakeOutput
    topic: Topic
    facts: CaseFacts
    kind: Classified
    aspects: Aspects
    # The relation after the code guard, and who decided it; None: the first message.
    relation: ThreadRelation | None
    relation_by: RelationBy | None
    # The message continues the former question and asks nothing itself: that question is answered.
    continues: bool
    asked_question: str
    search_queries: list[str]
    needed: list[str] | None
    # The roles `branch` and `assume` of the unknown facts (task 29b-1).
    branch: list[str]
    assumptions: list[Assumption]
    # The determining provisions the intake named that are a künye (task 154b); the others drop.
    provisions: list[SourceRef]
    # The fact keys to ask, after the ask guard; empty for a `bilgi` question.
    asked: list[str]
    alias_filled: list[str]
    guard: Guarded | None
    # The question asks when its event can happen: the event date is no needed fact (task 154d).
    event_ahead: bool = False


async def decide_intake(llm: Llm, question: str, thread: Thread, today: date) -> IntakeDecision:
    """The intake's decision of `question` in `thread`: one fast-model call reads the question
    (topic, facts, scope, relation, the facts that would change the answer), code decides the
    rest, and the ask guard (a second call, only when a question is about to be asked) checks
    that a fact to ask is not written in the message after all.

    Thread rule (task 154a): a message right after a turn that only gives facts
    (`classify.gives_facts_only`) continues the former question whatever the model says; else
    the model's relation counts. A `yeni` question starts clean: the earlier facts are neither
    carried nor used for its type (the model saw them only to judge the relation). A `devam`
    message that asks nothing itself answers the former question again, in its template, with
    the facts the message adds; its type is the former one unless the message tells a case."""
    earlier = thread.facts
    out = await llm.run(
        "fast",
        IntakeOutput,
        prompts.INTAKE_INSTRUCTIONS,
        prompts.intake_prompt(question, load_topics(), earlier, thread.question, today),
    )
    relation: ThreadRelation | None = None
    relation_by: RelationBy | None = None
    if earlier is not None:
        if gives_facts_only(question):
            relation, relation_by = "devam", "code"
        elif out.relation is not None:
            relation, relation_by = out.relation, "model"
    continues = relation == "devam" and not asks_of_its_own(question)
    if continues and thread.topic is not None:
        out = out.model_copy(update={"topic": thread.topic})
    topic = get_topic(out.topic)
    # A new question: only the facts the message itself says (the model saw the earlier ones and
    # may copy them; an option the earlier ones did not hold is its pick from this message).
    if relation == "yeni":
        out = said_in_message(topic, out, question, earlier)
    # What the user gave in earlier turns stays given, in this topic or, by key, in the one they
    # were moved to (a correction changes the fact it corrects, nothing else); not for a new
    # question of its own.
    carried = None if relation == "yeni" else earlier
    facts = build_facts(topic, out, carried, question=question, today=today)
    # A branch the model left unknown that the message names by one option's aliases.
    if picks := alias_picks(topic, facts, question):
        out = with_facts(out, picks)
        facts = build_facts(topic, out, carried, question=question, today=today)
    # The wage the message writes in a form code reads ("brüt 40.000 TL") is never asked (29b-3).
    if wage := wage_pick(topic, facts, question):
        out = with_facts(out, [wage])
        facts = build_facts(topic, out, carried, question=question, today=today)
    # The facts of the earlier turns are judged by the template they were given in.
    kind = classify(
        question,
        model_type=out.question_type,
        model_domain=out.domain,
        topic=topic,
        earlier=carried,
        earlier_topic=get_topic(thread.topic) if carried is not None else None,
        earlier_type=thread.question_type if earlier is not None else None,
        general=topic.id == GENERAL,
        relation=relation,
        today=today,
    )
    asked_question = question
    search_queries = list(out.search_queries)
    # Only the template's own facts; a list of none of them counts as no analysis.
    roles = fact_roles(topic, facts, out)
    needed, branch, assumptions = roles.ask, roles.branch, roles.assume
    ask_role = needed
    provisions = [ref for p in out.provisions if (ref := provision_ref(p)) is not None]
    if continues and thread.question is not None:
        asked_question = f"{thread.question}\n{question}"
        search_queries = list(thread.search_queries) or search_queries
        needed = needed if needed is not None else needed_of(topic, thread.needed_facts)
        ask_role = needed
        branch = branch or [k for k in thread.branch_facts if topic.fact(k) is not None]
        assumptions = assumptions or list(thread.assumptions)
        provisions = list(thread.provisions) or provisions
    # The date of an event the question asks the time of ("hangi tarihte emekli olabilirim") is
    # what is asked, not a fact of the case: neither asked nor a branch; the law applied is
    # today's (task 154d).
    event_ahead = False
    if topic.event_date_fact is not None and asks_when_ahead(asked_question):
        event_ahead = True
        needed = needed_without(topic, needed, topic.event_date_fact)
        ask_role = [k for k in ask_role or [] if k != topic.event_date_fact]
    aspects = asked_aspects(asked_question, out.asked_aspects)
    # A fact the question's aspect asks for (the wage of an amount, task 29b-3) is asked exactly
    # then, whatever the intake model listed.
    needed = with_aspect_facts(topic, facts, needed, aspects.aspects, kind.question_type)
    ask_role = with_aspect_facts(topic, facts, ask_role, aspects.aspects, kind.question_type)
    # A date fact is the input of a time limit or an amount; when the answer is a list of steps
    # (`usul` asked, no `sure`/`tutar`: "ne yapmalıyım"), it is a branch, not a question
    # (task 29b-1 review).
    date_key = topic.event_date_fact
    steps_only = "usul" in aspects.aspects and not {"sure", "tutar"} & set(aspects.aspects)
    if date_key is not None and steps_only and date_key in (ask_role or []):
        needed = needed_without(topic, needed, date_key)
        ask_role = [k for k in ask_role or [] if k != date_key]
        if len(branch) < MAX_BRANCH_FACTS and date_key not in branch:
            branch = [*branch, date_key]
    guard = None
    asked: list[str] = []
    # A bilgi (KURAL) question is answered with the rule, not with questions about a case it has
    # not. The template-free path asks nothing either (task 154d): the general template's facts
    # (the date, the status) are the scope of the rule, written as branches or assumptions. An
    # olay question asks only the facts of the role `ask`: no analysis, no question (task 29b-1).
    if (
        kind.question_type == "olay"
        and topic.id != GENERAL
        and (asked := critical_unknown(topic, facts, ask_role or []))
    ):
        # Before a question is asked: is its fact written in the message after all?
        guard = await ask_guard(llm, topic, out, facts, carried, asked, question, today)
        facts = guard.facts
        asked = critical_unknown(topic, facts, ask_role or [])
    return IntakeDecision(
        out=out,
        topic=topic,
        facts=facts,
        kind=kind,
        aspects=aspects,
        relation=relation,
        relation_by=relation_by,
        continues=continues,
        asked_question=asked_question,
        search_queries=search_queries,
        needed=needed,
        branch=branch,
        assumptions=assumptions,
        provisions=provisions,
        asked=asked,
        alias_filled=[p.key for p in picks],
        guard=guard,
        event_ahead=event_ahead,
    )


def draft_needed(topic: Topic, needed: list[str] | None, branch: list[str]) -> list[str]:
    """The facts the draft must write a branch for: the asked ones and the branch facts; with no
    analysis (an old record) every critical fact but those the template assumes at their default,
    which the draft states as assumptions, never as branches (task 29b-1 review)."""
    if needed is None:
        return [f.key for f in topic.facts if f.critical and not f.default and not f.asked_aspects]
    return [*needed, *branch]


def empty_analysis(made: IntakeDecision) -> bool:
    """The model left the analysis of an `olay` question empty (no `needed_facts`, no
    `deciding_fact`): no question comes out of it, silently. Only made visible (trace, log); the
    question rule is unchanged (task 29b-1 review)."""
    return (
        made.kind.question_type == "olay"
        and made.topic.id != GENERAL
        and not made.out.needed_facts
        and not made.out.deciding_fact
    )


async def ask_guard(
    llm: Llm,
    topic: Topic,
    out: IntakeOutput,
    facts: CaseFacts,
    earlier: CaseFacts | None,
    asked: list[str],
    question: str,
    today: date,
) -> Guarded:
    """The ask guard (task 26c): one fast-model call reads whether the facts about to be asked
    are written in the message; `facts.guard_fill` keeps only what it can verify. A failed or
    slow call changes nothing: the questions are asked as they were."""
    trace_out: dict[str, Any] = {"checked": asked}
    try:
        found = await asyncio.wait_for(
            llm.run(
                "fast",
                AskGuardOutput,
                prompts.ASK_GUARD_INSTRUCTIONS,
                prompts.ask_guard_prompt(question, topic, asked),
            ),
            ASK_GUARD_SECONDS,
        )
    except StopRun:
        raise
    except Exception as exc:
        # Any other failure (a model or provider error, an invalid answer, the wait, a network
        # error the provider did not wrap) fails open to asking; only its type is logged.
        logger.warning("ask guard failed: %s", type(exc).__name__)
        return Guarded(facts, {**trace_out, "error": type(exc).__name__})
    result = guard_fill(
        topic, out, facts, earlier, found.answers, asked, question=question, today=today
    )
    # The user's own words stay out of the trace (KVKK md.31): only the quote's length.
    filled = [
        {
            "key": f["key"],
            "value": f["value"],
            "quote_chars": len(f["quote"]),
            "from": f["from"],
        }
        for f in result.filled
    ]
    return Guarded(result.facts, {**trace_out, "filled": filled, "rejected": result.rejected})


def _answered(state: State) -> str:
    """The question this turn answers (`State.asked_question`); a thread checkpointed before
    task 154a has only the message."""
    return state.get("asked_question") or state["question"]


def make_nodes(deps: Deps) -> dict[str, Node]:
    trace = current_trace

    async def intake(state: State) -> dict[str, Any]:
        question = state["question"]
        async with trace().node("intake", {"question_chars": len(question)}) as rec:
            _step("intake")
            today = deps.today()
            made = await decide_intake(deps.llm, question, Thread.of(state), today)
            topic, facts, kind = made.topic, made.facts, made.kind
            rule = kind.question_type == "bilgi"
            sources = (
                {}
                if rule
                else await _question_sources(deps.kb, topic, made.asked, facts.event_date or today)
            )
            # Exactly the facts the intake decided to ask (none on the template-free path).
            clarification = (
                None
                if rule
                else clarification_for(topic, facts, sources, today=today, needed=made.asked)
            )
            _facts_event(facts, kind.question_type, kind.domain)
            if clarification:
                # Here, not in `clarify`: that node runs again when the user answers.
                _step("clarify")
            rec.output = {
                "topic": topic.id,
                "question_type": kind.question_type,
                "domain": kind.domain,
                "decided_by": kind.decided_by,
                # The question analysis (task 154a): enums and fact keys only.
                "scope": made.out.scope,
                "relation": made.relation,
                "relation_by": made.relation_by,
                "continues": made.continues,
                "needed_facts": made.needed,
                "branch_facts": made.branch,
                "assumed_facts": [a.key for a in made.assumptions],
                "asked": made.asked,
                "event_ahead": made.event_ahead,
                "unknown_critical": critical_unknown(topic, facts),
                "event_date": facts.event_date,
                "search_queries": made.search_queries,
                # Künyes only, and how many the model wrote that are none (task 154b).
                "provisions": [p.ref for p in made.provisions],
                "provisions_dropped": len(made.out.provisions) - len(made.provisions),
                "alias_filled": made.alias_filled,
                "asked_aspects": made.aspects.aspects,
                "aspects_by": made.aspects.decided_by,
            }
            if made.guard is not None:
                rec.output["ask_guard"] = made.guard.trace
            if empty_analysis(made):
                rec.output["warning"] = "olay_without_needed_facts"
                logger.warning("olay question with no needed_facts and no deciding_fact")
            return {
                "topic": topic.id,
                "facts": facts.model_dump(mode="json"),
                "clarification": clarification.model_dump(mode="json") if clarification else None,
                "plan": {},
                "read": [],
                "unread": [],
                "missing": [],
                "rows": [],
                "answer": None,
                "source_gap": None,
                "gate": {},
                "gap_read": None,
                "followed_up": False,
                "question_type": kind.question_type,
                "domain": kind.domain,
                "search_queries": made.search_queries,
                "asked_aspects": made.aspects.aspects,
                "asked_question": made.asked_question,
                "needed_facts": made.needed,
                "branch_facts": made.branch,
                "assumptions": [a._asdict() for a in made.assumptions],
                "provisions": _dumps(list(made.provisions)),
            }

    async def clarify(state: State) -> dict[str, Any]:
        async with trace().node("clarify", {"pending": bool(state.get("clarification"))}) as rec:
            if not state.get("clarification"):
                return {}
            clarification = Clarification.model_validate(state["clarification"])
            # The graph stops here; the checkpoint holds the state until the user answers or skips.
            reply = interrupt(clarification.model_dump(mode="json"))
            if reply["skip"]:
                rec.output = {"skipped": True}
                return {"clarification": None}
            answers = [ClarificationAnswer.model_validate(a) for a in reply["answers"]]
            topic = get_topic(state["topic"])
            previous = CaseFacts.model_validate(state["facts"])
            facts = apply_answers(topic, clarification, answers, previous, today=deps.today())
            _facts_event(facts, state.get("question_type", "olay"), state.get("domain"))
            # An answer that puts the case into a branch asks the facts it brought into the
            # branch, once: the answers to the follow-up open no further round. Only the facts the
            # intake gave the role `ask` are asked (task 29b-1), none of them with a default.
            asked_role = state.get("needed_facts") or []
            more = None
            if not state.get("followed_up"):
                more = follow_up(
                    topic,
                    clarification,
                    facts,
                    {},
                    today=deps.today(),
                    previous=previous,
                    needed=asked_role,
                )
            if more is not None:
                sources = await _question_sources(
                    deps.kb,
                    topic,
                    [q.fact_key for q in more.questions],
                    facts.event_date or deps.today(),
                )
                more = follow_up(
                    topic,
                    clarification,
                    facts,
                    sources,
                    today=deps.today(),
                    previous=previous,
                    needed=asked_role,
                )
                _step("clarify")
            rec.output = {
                "answered": len(answers),
                "follow_up": [q.fact_key for q in more.questions] if more else [],
            }
            return {
                "facts": facts.model_dump(mode="json"),
                "clarification": more.model_dump(mode="json") if more else None,
                "followed_up": True,
            }

    async def plan(state: State) -> dict[str, Any]:
        async with trace().node("plan", {"topic": state["topic"]}) as rec:
            _step("plan")
            made = make_plan(
                get_topic(state["topic"]),
                _answered(state),
                CaseFacts.model_validate(state["facts"]),
                deps.today(),
                question_type=state.get("question_type", "olay"),
                domain=state.get("domain"),
                search_queries=state.get("search_queries", []),
                provisions=[SourceRef.model_validate(p) for p in state.get("provisions", [])],
            )
            rec.output = {
                "as_of": made.as_of,
                "must_read": [r.ref for r in made.must_read],
                # The laws the question names that are searched each in its own list, and those
                # over `MAX_NAMED_LAWS` that are not (task 27e).
                "laws": made.laws,
                "laws_ignored": made.laws_ignored,
                # Those of them a date the question writes brought in (task 27e2).
                "laws_by_date": made.laws_by_date,
                "queries": len(made.queries),
                "model_queries": len(made.model_queries),
                "model_named": [r.ref for r in made.model_named],
            }
            return {"plan": made.model_dump(mode="json")}

    async def retrieve(state: State) -> dict[str, Any]:
        made = Plan.model_validate(state["plan"])
        async with trace().node("retrieve", {"as_of": made.as_of}) as rec:
            _step("retrieve")
            read: list[ReadSource] = []
            unread = []
            missing: list[Missing] = []
            named: set[str] = set()
            tried_parents: set[str] = set()
            # A regulation named by its name is read, required and cited by its künye from here
            # on (task 27c): the plan the later nodes read carries the künye. The units read to
            # find it are not read again (`reads`).
            reads: UnitReads = {}
            resolved = {
                (r.ref, r.category): await _resolve(deps.kb, r, made.as_of, reads)
                for r in [*made.must_read, *made.must_cite]
            }
            # A name the question writes that names no document of the knowledge base is free
            # text, not a required source: it is traced, not read and not reported unread (a name
            # the template requires stays required, md. 25).
            template = {(r.ref, r.category) for r in get_topic(state["topic"]).must_read}
            not_found = [
                r.ref
                for r in made.must_read
                if unresolved(resolved[(r.ref, r.category)]) and (r.ref, r.category) not in template
            ]
            made = made.model_copy(
                update={
                    "must_read": [
                        resolved[(r.ref, r.category)]
                        for r in made.must_read
                        if r.ref not in not_found
                    ],
                    "must_cite": [resolved[(r.ref, r.category)] for r in made.must_cite],
                }
            )
            # The sections of a whole genelge are found with the question and the template's
            # queries, as before task 26c: the model's queries add only their own free search.
            section_queries = [q for q in made.queries if q not in made.model_queries]
            for ref in made.must_read:
                sources, not_read = await _read_ref(
                    deps.kb, ref, made.as_of, section_queries, tried_parents, reads
                )
                if not sources:
                    unread.append(ref.ref)
                if _named(ref):
                    named |= {s.source_id for s in sources}
                missing += [m for m in not_read if m not in missing]
                read = merge(read, sources)
            # The determining provisions the intake named (task 154b): one the knowledge base has
            # in a readable band is read as a must-read is; any other is counted, never cited,
            # never reported unread. Which bands come back is the app's setting alone
            # (`KB_TEST_SOURCE_BANDS`, decision K1); the agent reads what the app returns.
            by_model = {"resolved": 0, "unresolved": 0}
            model_read: list[SourceRef] = []
            for ref in made.model_named:
                target, sources = await _read_named(
                    deps.kb, ref, made.as_of, section_queries, tried_parents, reads
                )
                if target is None:
                    by_model["unresolved"] += 1
                    continue
                by_model["resolved"] += 1
                model_read.append(target)
                named |= {s.source_id for s in sources if covers(s.ref, target.ref)}
                read = merge(read, sources)
            made = made.model_copy(update={"model_named": model_read})
            free: dict[str, ReadSource] = {}
            # The budget (`free_list`) each free source was counted against.
            free_lists: dict[str, str] = {}
            per_query = []
            for number, query in enumerate(made.queries):
                hits = await deps.kb.search_grouped(
                    query,
                    quotas=made.search_quotas(),
                    as_of=made.as_of,
                    domain=made.domain,
                    laws=made.laws,
                )
                # What the search returned, per type in its ranking, before the statute cut.
                by_type: dict[str, list[str]] = {
                    c: [h.ref for h in hits if h.category == c] for c in GROUP_CATEGORIES
                }
                per_query.append({"query": _query_origin(number, query, made), **by_type})
                have = {s.source_id for s in read}
                hits = statute_first(
                    hits,
                    made.domain,
                    made.quotas.get(STATUTE_GROUP, 0),
                    have | free.keys(),
                    related=made.quotas.get(STATUTE_RELATED_GROUP, 0),
                    named=made.quotas.get(STATUTE_NAMED_QUOTA, 0),
                )
                found = []
                for h in hits:
                    source = as_read_source(h)
                    if source is None:
                        continue
                    if source.source_id not in have | free.keys():
                        key = free_list(h)
                        if sum(k == key for k in free_lists.values()) >= free_budget(key):
                            continue
                        free[source.source_id] = source
                        free_lists[source.source_id] = key
                    found.append(source)
                read = merge(read, found)
                read = merge(
                    read, await _read_parents(deps.kb, found, made.as_of, tried_parents, read)
                )
            read, over_cap = cap_sources(
                read, [*made.must_read, *made.model_named], named, set(free), TOTAL_READ_CAP
            )
            for ref in made.must_read:
                if ref.ref in unread or not any(covers(c.ref, ref.ref) for c, _ in over_cap):
                    continue
                # Whole or partly cut: a whole act with some sections kept is `truncated` too.
                if not any(covers(s.ref, ref.ref) for s in read):
                    unread.append(ref.ref)
                missing.append(_missing(ref.ref, "truncated"))
            cut = [
                shown(s, MAX_NAMED_SOURCE_CHARS if s.source_id in named else MAX_SOURCE_CHARS)
                for s in read
            ]
            truncated = {
                s.source_id for s, c in zip(read, cut, strict=True) if c.passages != s.passages
            }
            read = cut
            for ref in made.must_read:
                if ref.ref not in unread and any(
                    covers(s.ref, ref.ref) and s.source_id in truncated for s in read
                ):
                    unread.append(ref.ref)
                    missing.append(_missing(ref.ref, "truncated"))
            rec.output = {
                "read": [s.ref for s in read],
                "free_search": dict(Counter(s.category for s in free.values())),
                "free_search_by_list": dict(Counter(free_lists.values())),
                "queries": per_query,
                "free_search_cap": free_search_cap(made.laws),
                "read_cap": TOTAL_READ_CAP,
                # A unit read in parts counts once, as against the cap.
                "read_by_category": dict(
                    Counter(c for c, _ in {(s.category, unit_of(s)) for s in read})
                ),
                "unresolved_names": not_found,
                "named_by_model": by_model,
                "over_cap": [
                    {"ref": c.ref, "category": c.category, "tier": t} for c, t in over_cap
                ],
                "unreviewed": [
                    {"ref": s.ref, "band": s.band} for s in read if s.review_status == "analyzed"
                ],
                "missing_source": missing,
            }
            return {
                "read": _dumps(list(read)),
                "unread": unread,
                "missing": list(missing),
                "plan": made.model_dump(mode="json"),
            }

    async def holding_map(state: State) -> dict[str, Any]:
        topic = get_topic(state["topic"])
        facts = CaseFacts.model_validate(state["facts"])
        read = [ReadSource.model_validate(s) for s in state["read"]]
        plan_made = Plan.model_validate(state["plan"])
        applied_on = plan_made.as_of
        # The model is shown, and its rows are checked against, the sources within the budget.
        # The provisions the intake named and that were read (task 154b) are shown as must-reads.
        shown_to_model = holding_input(read, [*plan_made.must_read, *plan_made.model_named])
        # A bilgi question judges no case: its map is a map of rules, whose case fields code sets.
        rule_map = state.get("question_type", "olay") == "bilgi"
        # The facts the answer takes at their ordinary value count as given for the rows (29b-2).
        assumptions = [] if rule_map else [Assumption(**a) for a in state.get("assumptions", [])]
        assumed = {a.key for a in assumptions}
        async with trace().node(
            "holding_map",
            {"sources": len(read), "after_gap_read": state.get("gap_read") is not None},
        ) as rec:
            # The second run, after the gap read, is the same step: shown once.
            if state.get("gap_read") is None:
                _step("holding_map")
            verified = Verified([], {}, 0, [])
            drafts: list[HoldingDraft] = []
            feedback: list[str] = []
            first_rows = 0
            thin = False
            regrouped: str | None = None
            if shown_to_model.sources:

                async def made(feedback: list[str]) -> HoldingDraft:
                    prompt = prompts.holding_prompt(
                        topic,
                        facts,
                        shown_to_model.sources,
                        question=_answered(state),
                        feedback=feedback,
                        rule_map=rule_map,
                        assumptions=assumptions,
                    )
                    if rule_map:
                        rules = await deps.llm.run(
                            "fast", RuleMapDraft, prompts.RULE_MAP_INSTRUCTIONS, prompt
                        )
                        return rules.as_holding()
                    return await deps.llm.run(
                        "fast", HoldingDraft, prompts.HOLDING_INSTRUCTIONS, prompt
                    )

                draft = await made([])
                drafts = [draft]
                verified = verify_rows(
                    draft, shown_to_model.sources, applied_on, facts=facts, assumed=assumed
                )
                first_rows = len(verified.rows)
                # Corrected once; the rows that still fail drop below. The correction adds to the
                # rows of the first draft and cannot take one away.
                feedback = holding_feedback(draft, shown_to_model.sources, applied_on, facts)
                thin = is_thin(verified.rows, rule_map=rule_map) and any(
                    s.category == "statute"
                    or any(covers(s.ref, r.ref) for r in plan_made.must_read)
                    for s in shown_to_model.sources
                )
                if thin:
                    feedback = [*feedback, thin_feedback(verified.rows, rule_map=rule_map)]
                # Task 154d: thresholds the case computes with that neither the model's ids nor
                # the source's words group into alternatives: one targeted correction.
                if not rule_map and computes(
                    question=_answered(state),
                    facts=facts,
                    question_type=state.get("question_type", "olay"),
                    asked_aspects=state.get("asked_aspects", []),
                    today=deps.today(),
                ):
                    found, _ = thresholds_of([draft], verified.rows, shown_to_model.sources)
                    regrouped = grouping_feedback(found, verified.rows)
                if regrouped is not None:
                    feedback = [*feedback, regrouped]
                if feedback:
                    draft = await made(feedback)
                    drafts.append(draft)
                    verified = union_verified(
                        verified,
                        verify_rows(
                            draft, shown_to_model.sources, applied_on, facts=facts, assumed=assumed
                        ),
                    )
            dropped = sum(verified.dropped_by.values())
            # Task 154c: the numbers of the rows' conditions, each in its verified quote.
            thresholds, thresholds_dropped = thresholds_of(
                drafts, verified.rows, shown_to_model.sources
            )
            rec.output = {
                "rows": len(verified.rows),
                "rule_map": rule_map,
                "dropped": dropped,
                "dropped_by": verified.dropped_by,
                "dropped_rows": [d.trace for d in verified.dropped_rows],
                # Task 154c: the thresholds kept (number in the quote) and dropped, by code.
                "thresholds": len(thresholds),
                "thresholds_dropped_by": dict(thresholds_dropped),
                "corrected": bool(feedback),
                "thin": thin,
                "regrouped": regrouped is not None,
                "first_draft_rows": first_rows,
                "sources_shown": len(shown_to_model.sources),
                "input_tokens_est": shown_to_model.tokens,
                "left_out": shown_to_model.left_out,
                "cut": [
                    {"ref": c.ref, "category": c.category, "before": c.before, "after": c.after}
                    for c in shown_to_model.cut
                ],
            }
            update: dict[str, Any] = {
                "rows": _dumps(list(verified.rows)),
                "assumed_rows": [
                    list(k) for k in assumed_unknown_rows(drafts, verified.rows, facts, assumed)
                ],
                "thresholds": [t.as_state(n) for n, t in thresholds],
                "gate": {
                    "rows_dropped": dropped,
                    "rows_dropped_by": verified.dropped_by,
                    "subs_dropped": verified.subs_dropped,
                },
            }
            # A required source with no room in the holding input was not read for the rows: the
            # answer is flagged source-insufficient, not only traced. A provision the intake named
            # is no required source (task 154b): left out, it is only traced.
            left_out = [
                ref
                for ref in shown_to_model.left_out
                if any(covers(ref, r.ref) for r in plan_made.must_read)
            ]
            if left_out:
                unread = list(state["unread"])
                missing: list[Any] = list(state.get("missing", []))
                for ref in left_out:
                    if ref not in unread:
                        unread.append(ref)
                    if (m := _missing(ref, "truncated")) not in missing:
                        missing.append(m)
                update["unread"] = unread
                update["missing"] = missing
            if deps.keep_dropped_text:
                update["dropped_text"] = [
                    {
                        "reason": d.reason,
                        "source_id": d.source_id,
                        "condition_quote": d.condition_quote,
                    }
                    for d in verified.dropped_rows
                ]
            return update

    async def gap_read(state: State) -> dict[str, Any]:
        """Task 39: the one extra round. A row the holding map left unknown (or no row at all)
        may be unknown because the provision that decides it was never named. A small model
        names at most `GAP_READ_QUOTA` künyes from the question, the unknown rows and what was
        read; code reads those the knowledge base has (as the intake's provisions are read)
        and the holding map runs once more over the whole. The model's names never make a
        claim citable: only a source read and a verified quote do (md. 25)."""
        made = Plan.model_validate(state["plan"])
        read = [ReadSource.model_validate(s) for s in state["read"]]
        rows = [HoldingRow.model_validate(r) for r in state.get("rows", [])]
        reason = gap_trigger(state) or "unknown_rows"
        unknown = _unknown_rows(state, rows)
        async with trace().node(
            "gap_read", {"reason": reason, "unknown_rows": len(unknown), "sources": len(read)}
        ) as rec:
            _step("gap_read")
            requested: list[str] = []
            read_refs: list[str] = []
            out: dict[str, Any] = {"reason": reason, "requested": requested, "read": read_refs}
            rec.output = {
                "reason": reason,
                "requested": requested,
                "read": read_refs,
                "not_read": 0,
                "dropped": 0,
                "already_read": 0,
            }
            try:
                asked = await asyncio.wait_for(
                    deps.llm.run(
                        "fast",
                        GapReadDraft,
                        prompts.GAP_READ_INSTRUCTIONS,
                        prompts.gap_read_prompt(_answered(state), unknown, read, reason),
                    ),
                    GAP_READ_SECONDS,
                )
            except StopRun:
                raise
            except Exception as exc:
                # Fails open, as the ask guard: the turn goes on with the map it has.
                logger.warning("gap read failed: %s", type(exc).__name__)
                rec.output["error"] = type(exc).__name__
                return {"gap_read": out}
            parsed = [(p, provision_ref(p.ref)) for p in asked.provisions]
            rec.output["dropped"] = sum(ref is None for _, ref in parsed)
            # A künye already read, or one the plan required that was not readable, is not asked
            # again; each künye once (a statute as its article, as `_model_named`).
            have = {_article(r) for r in [*made.must_read, *made.model_named]}
            tried = set(state.get("unread", []))
            new: list[SourceRef] = []
            for _, ref in parsed:
                if ref is None:
                    continue
                key = _article(ref)
                if key in have or ref.ref in tried or any(covers(s.ref, key[0]) for s in read):
                    rec.output["already_read"] += 1
                    continue
                have.add(key)
                new.append(SourceRef(ref=key[0], category=ref.category))
            section_queries = [q for q in made.queries if q not in made.model_queries]
            reads: UnitReads = {}
            tried_parents: set[str] = set()
            gained: list[SourceRef] = []
            added: list[ReadSource] = []
            for ref in new[:GAP_READ_QUOTA]:
                requested.append(ref.ref)
                target, sources = await _read_named(
                    deps.kb, ref, made.as_of, section_queries, tried_parents, reads
                )
                if target is None:
                    # Counted only: no citation, and not in the "okunamadı" list (as task 154b).
                    rec.output["not_read"] += 1
                    continue
                read_refs.append(target.ref)
                gained.append(target)
                added = merge(
                    added,
                    [shown(s, MAX_NAMED_SOURCE_CHARS) for s in sources],
                )
            if not added:
                return {"gap_read": out}
            read = merge(read, added)
            made = made.model_copy(update={"model_named": [*made.model_named, *gained]})
            return {
                "gap_read": out,
                "read": _dumps(list(read)),
                "plan": made.model_dump(mode="json"),
            }

    async def draft(state: State) -> dict[str, Any]:
        topic = get_topic(state["topic"])
        facts = CaseFacts.model_validate(state["facts"])
        read = [ReadSource.model_validate(s) for s in state["read"]]
        rows = [HoldingRow.model_validate(r) for r in state["rows"]]
        made = Plan.model_validate(state["plan"])
        question_type = state.get("question_type", "olay")
        aspects = state.get("asked_aspects", [])
        # Only the unknown facts that change this answer need a branch (task 154a).
        needed = draft_needed(topic, state.get("needed_facts"), state.get("branch_facts", []))
        output_type = draft_output_type(topic, facts, question_type=question_type, needed=needed)
        # The required citations of the branch that were read, whole (task 26d).
        must_cite = [
            r.ref
            for r in made.must_cite
            if r.ref not in state["unread"] and any(covers(s.ref, r.ref) for s in read)
        ]
        # Of a group (task 26e), one cited is enough.
        cite_groups = {r.ref: r.group for r in made.must_cite if r.group}
        order = status_order(topic, facts)
        # Task 29b-2: the assumptions the draft may rest on, and the rows they close (a bilgi
        # question has none: it judges no case).
        listed = (
            []
            if question_type == "bilgi"
            else [Assumption(**a) for a in state.get("assumptions", [])]
        )
        assumed_rows = [(r[0], r[1]) for r in state.get("assumed_rows", [])]
        today = deps.today()
        # Task 154c: the case computed by code against the verified thresholds (md. 29).
        calc, groups_dropped = case_calculation(
            question=_answered(state),
            facts=facts,
            thresholds=[
                (t["row"], RowThreshold.from_state(t)) for t in state.get("thresholds", [])
            ],
            question_type=question_type,
            asked_aspects=aspects,
            today=today,
        )
        # Task 29b-3: the amount of ihbar or kıdem tazminatı, from `hukuk_calc` (md. 29); a
        # question that asks an amount has no threshold computation beside it.
        amount = amount_calculation(
            topic=topic,
            question=_answered(state),
            facts=facts,
            question_type=question_type,
            asked_aspects=aspects,
        )
        if amount is not None:
            calc = amount
        async with trace().node("draft", {"rows": len(rows), "sources": len(read)}) as rec:
            _step("draft")
            drops = GateDrops(
                rows=state["gate"].get("rows_dropped", 0),
                subs=state["gate"].get("subs_dropped", 0),
            )
            issues: list[str] = []
            issue_counts: dict[str, int] = {}
            answer = None
            kept = None
            uncited: list[str] = []
            attempts = 0
            blocked = holding_issue(rows)
            if blocked:
                code, feedback = blocked
                issues = [feedback]
                issue_counts = {code: 1}
            for attempt in range(1, 1 if blocked else DRAFT_ATTEMPTS + 1):
                attempts = attempt
                try:
                    output = await deps.llm.run(
                        "strong",
                        output_type,
                        prompts.DRAFT_INSTRUCTIONS,
                        prompts.draft_prompt(
                            topic,
                            facts,
                            rows,
                            read,
                            state["unread"],
                            issues,
                            question=_answered(state),
                            question_type=question_type,
                            asked_aspects=aspects,
                            status_order=bool(order),
                            must_cite=must_cite,
                            cite_groups=cite_groups,
                            calculation=calc,
                            applied_on=made.as_of,
                            assumptions=listed,
                        ),
                    )
                    if forms := progressive_in(output):
                        output = await deps.llm.run(
                            "strong",
                            draft_output_type(
                                topic,
                                facts,
                                question_type=question_type,
                                original=output,
                                needed=needed,
                            ),
                            prompts.REWRITE_INSTRUCTIONS,
                            prompts.rewrite_prompt(
                                output.model_dump_json(),
                                forms,
                                progressive_sentences(draft_texts(output)),
                                question=_answered(state),
                            ),
                        )
                except UnexpectedModelBehavior:
                    # The typed retries are spent: the honest fallback, not an error turn.
                    issues, issue_counts = [SCHEMA_FAILED], {"draft_schema": 1}
                    break
                result = check_draft(
                    output,
                    topic=topic,
                    facts=facts,
                    rows=rows,
                    read=read,
                    applied_on=made.as_of,
                    date_assumed=made.as_of_assumed,
                    unread=state["unread"],
                    final=attempt == DRAFT_ATTEMPTS,
                    question_type=question_type,
                    asked_aspects=aspects,
                    must_cite=must_cite,
                    cite_groups=cite_groups,
                    needed=needed,
                    calc=calc,
                    question=_answered(state),
                    today=today,
                    assumptions=listed,
                    assumed_rows=assumed_rows,
                )
                drops.citations += result.drops.citations
                drops.points += result.drops.points
                drops.sentences += result.drops.sentences
                drops.branches += result.drops.branches
                drops.subs += result.drops.subs
                drops.usul += result.drops.usul
                drops.known += result.drops.known
                issues = result.issues
                issue_counts = result.issue_counts
                uncited = result.uncited
                if result.kept is not None:
                    kept = result
                if result.answer is not None:
                    answer = result.answer
                    break
            if answer is None and kept is not None:
                # The correction asked for a soft issue alone failed: the first answer stands.
                answer, uncited = kept.kept, kept.uncited
                issues, issue_counts = kept.issues, kept.issue_counts
            fell_back = answer is None
            if answer is None:
                answer = not_answered(
                    topic=topic,
                    facts=facts,
                    rows=rows,
                    read=read,
                    applied_on=made.as_of,
                    date_assumed=made.as_of_assumed,
                    gap=source_gap(topic, facts, state.get("missing", [])),
                    unread=state["unread"],
                    question_type=question_type,
                    needed=needed,
                    calc=calc,
                )
            cited = cited_by_status(answer)
            gate = {
                "citations_dropped": drops.citations,
                "points_dropped": drops.points,
                "rows_dropped": drops.rows,
                "rows_dropped_by": state["gate"].get("rows_dropped_by", {}),
                "subs_dropped": drops.subs,
                "sentences_dropped": drops.sentences,
                "branches_dropped": drops.branches,
                "usul_dropped": drops.usul,
                "known_branches_dropped": drops.known,
                "uncited_required": uncited if not fell_back else [],
                "cited_approved": cited.approved,
                "cited_unreviewed": cited.unreviewed,
                "attempts": attempts,
                "fallback": fell_back,
                "issues": issues,
            }
            rec.output = {k: v for k, v in gate.items() if k != "issues"}
            rec.output["issue_counts"] = issue_counts
            rec.output["asked_aspects"] = aspects
            rec.output["status_order"] = order
            rec.output["must_cite"] = must_cite
            # The draft was told to branch on the regime by date (rows apply by a date range).
            rec.output["regime_rule"] = prompts.date_scoped(rows)
            # Non-personal facts of the computation only (KVKK md. 31, task 154c review): no
            # missing days, no date, nothing derived from the user's facts; the answer has them.
            rec.output["calculation"] = (
                None
                if calc is None
                else {**calc.trace(), "groups_dropped_by": dict(groups_dropped)}
            )
            # The draft sees every source read, unbudgeted in v1 (docs/tasks/25, "draft input
            # budget: follow-up"); its size is traced next to the holding input's.
            draft_chars = sum(len(p.text) for s in read for p in s.passages)
            rec.output["input_chars"] = draft_chars
            rec.output["input_tokens_est"] = draft_chars // CHARS_PER_TOKEN
            gap = answer.source_gap
            return {
                "answer": answer.model_dump(mode="json"),
                "source_gap": gap.model_dump(mode="json") if gap else None,
                "gate": gate,
            }

    return {
        "intake": intake,
        "clarify": clarify,
        "plan": plan,
        "retrieve": retrieve,
        "holding_map": holding_map,
        "gap_read": gap_read,
        "draft": draft,
    }
