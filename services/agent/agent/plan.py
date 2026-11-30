"""The plan (no model): what the topic requires to be read in the branch of the facts, and the
date whose law applies."""

from datetime import date
from typing import get_args

from pydantic import BaseModel, Field

from agent.facts import holds
from agent.kb import Domain
from agent.kunye import named_in_question
from agent.topics import SourceRef, Topic
from hukuk_models.chat import CaseFacts, CitationCategory, QuestionType
from hukuk_models.law_domain import LawDomain

# Records of each source type a free search brings per query (task 25c, spec §25c): statutes,
# genelge sections, decisions. The knowledge base ranks each type alone (md. 28), so a type
# cannot crowd out another.
STATUTE_QUOTA = 3
ADMIN_ACT_QUOTA = 3
DECISION_QUOTA = 2
# A decision is a search aid, not the rule (md. 15-16, İbrahim 2 Ekim): in a `bilgi` question and in
# a social security question (whose decisions are filtered by `domain`) one decision is enough.
NARROW_DECISION_QUOTA = 1
DEFAULT_QUOTAS: dict[CitationCategory, int] = {
    "statute": STATUTE_QUOTA,
    "admin_act": ADMIN_ACT_QUOTA,
    "decision": DECISION_QUOTA,
}


class Plan(BaseModel):
    # The date whose law applies (md. 4): the event date, or today when it is not known.
    as_of: date
    as_of_assumed: bool
    must_read: list[SourceRef]
    queries: list[str]
    # The quotas of a free search per query, and the field of law the decisions are limited to
    # (none for `karma` or an unknown field: decisions of every field are searched).
    quotas: dict[CitationCategory, int] = Field(default_factory=lambda: dict(DEFAULT_QUOTAS))
    domain: Domain | None = None


def _with_named(must_read: list[SourceRef], question: str) -> list[SourceRef]:
    """`must_read` and the sources the question names by künye, each once."""
    return must_read + [
        r
        for r in named_in_question(question)
        if all((r.ref, r.category) != (m.ref, m.category) for m in must_read)
    ]


def make_plan(
    topic: Topic,
    question: str,
    facts: CaseFacts,
    today: date,
    *,
    question_type: QuestionType = "olay",
    domain: LawDomain | None = None,
) -> Plan:
    """`domain`: the question's field (`agent.classify`); None: the template's."""
    domain = domain or topic.domain
    narrow = question_type == "bilgi" or domain == "sosyal_guvenlik"
    return Plan(
        as_of=facts.event_date or today,
        as_of_assumed=facts.event_date is None,
        # A must-read out of the branch of the facts is not read, and so not unread either.
        must_read=_with_named(
            [
                SourceRef(ref=r.ref, category=r.category)
                for r in topic.must_read
                if holds(topic, facts, r.when)
            ],
            question,
        ),
        queries=[question, *topic.queries],
        quotas={**DEFAULT_QUOTAS, "decision": NARROW_DECISION_QUOTA if narrow else DECISION_QUOTA},
        domain=domain if domain in get_args(Domain) else None,
    )
