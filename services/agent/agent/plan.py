"""The plan (no model): what the topic requires to be read in the branch of the facts, and the
date whose law applies."""

from collections.abc import Collection, Sequence
from datetime import date
from typing import get_args

from pydantic import BaseModel, Field

from agent.facts import holds, holds_date, holds_known
from agent.kb import Domain, KbHit
from agent.kunye import named_in_question, statute_article
from agent.sources import split_ref
from agent.topics import SourceRef, Topic, alias_form
from hukuk_models.chat import CaseFacts, QuestionType
from hukuk_models.law_domain import LawDomain, statutes_domain
from hukuk_models.statute_groups import (
    STATUTE_GROUP,
    STATUTE_NAMED_QUOTA,
    STATUTE_RELATED_GROUP,
    is_core,
    named_group_law,
    named_laws,
    question_dates,
    repealed_after,
)

# Records of each source type a free search brings per query (task 25c, spec §25c; task 27c the
# regulations and general letters): statutes, yönetmelik / tebliğ units, genelge sections, genel
# yazı units, decisions. The knowledge base ranks each type alone (md. 28), so a type cannot
# crowd out another; a new type comes with its own quota here. Task 27e: the statutes are three
# lists, the core laws (`STATUTE_QUOTA`), the laws added after them (`STATUTE_RELATED_QUOTA`) and
# each law the question names that is not core (`NAMED_LAW_QUOTA`, searched in that law alone).
STATUTE_QUOTA = 3
STATUTE_RELATED_QUOTA = 1
NAMED_LAW_QUOTA = 3
# The named laws (not core) a question is searched in, each its own list (task 27e review): the
# first ones the question names; the rest are not searched apart (`Plan.laws_ignored`, traced).
# Bounds the searches of a query and the holding map's sources (`nodes.free_search_cap`).
MAX_NAMED_LAWS = 3
REGULATION_QUOTA = 2
ADMIN_ACT_QUOTA = 3
GENERAL_LETTER_QUOTA = 1
DECISION_QUOTA = 2
# A decision is a search aid, not the rule (md. 15-16, İbrahim 2 Ekim): in a `bilgi` question and in
# a social security question (whose decisions are filtered by `domain`) one decision is enough.
NARROW_DECISION_QUOTA = 1
DEFAULT_QUOTAS: dict[str, int] = {
    STATUTE_GROUP: STATUTE_QUOTA,
    STATUTE_RELATED_GROUP: STATUTE_RELATED_QUOTA,
    STATUTE_NAMED_QUOTA: NAMED_LAW_QUOTA,
    "regulation": REGULATION_QUOTA,
    "admin_act": ADMIN_ACT_QUOTA,
    "general_letter": GENERAL_LETTER_QUOTA,
    "decision": DECISION_QUOTA,
}


class CiteRef(SourceRef):
    """A source the answer must cite; one of a `group` is enough (`MustRead.cite_group`)."""

    group: str | None = None


class Plan(BaseModel):
    # The date whose law applies (md. 4): the event date, or today when it is not known.
    as_of: date
    as_of_assumed: bool
    must_read: list[SourceRef]
    # Those of the template's must_read the answer must cite (task 26d, `MustRead.cite`): in a
    # branch the facts are known to be in (or common); the draft node keeps the ones read.
    must_cite: list[CiteRef] = []
    # The free searches, in this order (task 26c): the question, the intake's legal-language
    # queries, the template's queries of the branch; each once.
    queries: list[str]
    # Those of `queries` the intake model wrote: the turn's extra searches (at most two).
    model_queries: list[str] = []
    # The records of each list a free search reads per query (`kb.QUOTA_KEYS`), and the field of
    # law of the question (none for `karma` or an unknown field). The field limits the decisions
    # searched and puts the statutes of its own laws first (`statute_first`).
    quotas: dict[str, int] = Field(default_factory=lambda: dict(DEFAULT_QUOTAS))
    domain: Domain | None = None
    # The laws the question names that are not core (task 27e): each searched in its own list,
    # the first `MAX_NAMED_LAWS`; the others named are in `laws_ignored`. Task 27e2: with no
    # event date, a repealed law in force on the earliest date the question writes ("2005
    # yılında") is searched as if named, after the named ones; those are in `laws_by_date`,
    # also one that overflowed into `laws_ignored` (cross-check the two in a trace).
    laws: list[str] = []
    laws_ignored: list[str] = []
    laws_by_date: list[str] = []
    # The determining provisions the intake model named (task 154b) that `must_read` does not
    # hold: read like a must-read when the knowledge base has them in a readable band, else only
    # counted in the trace; never required to be cited, never reported unread. After `retrieve`
    # only those read remain.
    model_named: list[SourceRef] = []

    def search_quotas(self) -> dict[str, int]:
        """The quotas a free search asks for: with a field, twice the core statutes it reads, so
        that the field's own articles further down the ranking can come first."""
        if self.domain is None:
            return dict(self.quotas)
        return {**self.quotas, "statute": 2 * self.quotas.get("statute", 0)}


def _key(query: str) -> str:
    """A query as it is compared: Turkish case folding, single spaces."""
    return alias_form(query)


def _unique(queries: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    kept = []
    for query in queries:
        if (key := _key(query)) and key not in seen:
            seen.add(key)
            kept.append(query)
    return kept


def statute_first(
    hits: Sequence[KbHit],
    domain: Domain | None,
    read: int,
    have: Collection[str] = (),
    *,
    related: int = 0,
    named: int = 0,
) -> list[KbHit]:
    """The hits of one free search in the order they are read: the core statutes (`group`
    `statute`, or none) cut to `read` new ones, those of the laws of `domain` first
    (`hukuk_models.law_domain`; a law it does not map counts as another field's), each group in
    the search's order; then each named law's list cut to `named`, the later laws' list to
    `related` (task 27e); the other types as they came. A statute already read (`have`, by source
    id) costs nothing of a quota. A soft priority: the other statutes fill the slots the field's
    own leave. No field: the search's order."""

    def own(hit: KbHit) -> bool:
        found = statute_article(hit.ref)
        return found is not None and statutes_domain([int(found.number)]) == domain

    def cut(listed: Sequence[KbHit], quota: int) -> list[KbHit]:
        kept = []
        new = 0
        for hit in listed:
            if hit.source_id in have:
                kept.append(hit)
            elif new < quota:
                kept.append(hit)
                new += 1
        return kept

    statutes = [h for h in hits if h.category == "statute"]
    core = [h for h in statutes if h.group in (None, STATUTE_GROUP)]
    if domain is not None:
        core = sorted(core, key=lambda h: not own(h))
    kept = cut(core, read)
    for group in dict.fromkeys(h.group for h in statutes if named_group_law(h.group or "")):
        kept += cut([h for h in statutes if h.group == group], named)
    kept += cut([h for h in statutes if h.group == STATUTE_RELATED_GROUP], related)
    # The grouped search is read statutes first (`kb.read_order`): so they stay first.
    return [*kept, *(h for h in hits if h.category != "statute")]


def _with_named(must_read: list[SourceRef], question: str) -> list[SourceRef]:
    """`must_read` and the sources the question names by künye, each once."""
    return must_read + [
        r
        for r in named_in_question(question)
        if all((r.ref, r.category) != (m.ref, m.category) for m in must_read)
    ]


def _article(ref: SourceRef) -> tuple[str, str]:
    """A künye as a source is read: a statute article without its paragraph."""
    return (split_ref(ref.ref)[0] if ref.category == "statute" else ref.ref), ref.category


def _model_named(
    provisions: Sequence[SourceRef], must_read: Sequence[SourceRef]
) -> list[SourceRef]:
    """The model's provisions that `must_read` does not hold, each once, a statute as its
    article (it is read whole)."""
    have = {_article(r) for r in must_read}
    named: list[SourceRef] = []
    for ref in provisions:
        if (key := _article(ref)) not in have:
            have.add(key)
            named.append(SourceRef(ref=key[0], category=ref.category))
    return named


def make_plan(
    topic: Topic,
    question: str,
    facts: CaseFacts,
    today: date,
    *,
    question_type: QuestionType = "olay",
    domain: LawDomain | None = None,
    search_queries: Sequence[str] = (),
    provisions: Sequence[SourceRef] = (),
) -> Plan:
    """`domain`: the question's field (`agent.classify`); None: the template's.
    `search_queries`: the intake's legal-language rewrites of the question (task 26c).
    `provisions`: the determining provisions the intake named (task 154b, parsed künyes)."""
    domain = domain or topic.domain
    narrow = question_type == "bilgi" or domain == "sosyal_guvenlik"
    template = [q.text for q in topic.queries if holds(topic, facts, q.when)]
    queries = _unique([question, *search_queries, *template])
    # A model query the question already is, or a template query repeats, is no extra search.
    model = {_key(q) for q in search_queries} - {_key(question)}
    laws = [n for n in named_laws(question) if not is_core(n)]
    by_date: list[str] = []
    # An event date the intake found is the plan's date and brings a repealed law in through
    # `as_of` (task 27e); without one, the dates the question writes do (task 27e2).
    if facts.event_date is None and (dates := question_dates(question, today)):
        by_date = [n for n in repealed_after(min(dates)) if n not in laws and not is_core(n)]
        laws += by_date
    # A must-read out of the branch of the facts, or out of its date range (an unknown date
    # included), is not read, and so not unread either.
    must_read = _with_named(
        [
            SourceRef(ref=r.ref, category=r.category)
            for r in topic.must_read
            if holds(topic, facts, r.when) and holds_date(facts, r.when_date)
        ],
        question,
    )
    return Plan(
        as_of=facts.event_date or today,
        as_of_assumed=facts.event_date is None,
        must_read=must_read,
        must_cite=[
            CiteRef(ref=r.ref, category=r.category, group=r.cite_group)
            for r in topic.must_read
            if r.cite
            and holds_known(topic, facts, r.when if r.cite_when is None else r.cite_when)
            and holds_date(facts, r.when_date)
        ],
        queries=queries,
        model_queries=[q for q in queries if _key(q) in model],
        quotas={**DEFAULT_QUOTAS, "decision": NARROW_DECISION_QUOTA if narrow else DECISION_QUOTA},
        domain=domain if domain in get_args(Domain) else None,
        laws=laws[:MAX_NAMED_LAWS],
        laws_ignored=laws[MAX_NAMED_LAWS:],
        laws_by_date=by_date,
        model_named=_model_named(provisions, must_read),
    )
