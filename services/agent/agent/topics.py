"""Topic templates (`agent/topics/*.yaml`): what the agent may ask, and what it must read.

The questions of the clarification are chosen from the template of the topic, never made up;
the texts, the sources and the reading lists come from the topic cards (docs/tasks/17-agent-v1.md).
"""

import re
from datetime import date
from functools import cache
from pathlib import Path
from typing import Annotated, Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from agent.kunye import admin_act_section
from hukuk_models.chat import AskedAspect, CitationCategory, InputKind
from hukuk_models.law_domain import LawDomain

TOPICS_DIR = Path(__file__).parent / "topics"
GENERAL = "genel"
# In a condition, the state of a fact nothing is known of (or whose value is no option).
UNKNOWN = "unknown"


class TopicModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourceRef(TopicModel):
    """A künye to read: "4857 m.18/1", "9. HD E.2016/28920 K.2017/17860"."""

    ref: str
    category: CitationCategory


class Branched(TopicModel):
    """An item a template reads or searches in a branch only (`when`), or in every branch
    (`common`). In a template with a branch fact (`Topic.branch_facts`) every item says which of
    the two it is (task 26c); in one without, an item with neither is read in every branch."""

    # Read only when every fact named is in one of the listed states, as in
    # `TopicFact.asked_when`; out of it the item is not read and does not count as unread.
    when: dict[str, list[str]] = {}
    common: bool = False

    @model_validator(mode="after")
    def _when_or_common(self) -> Self:
        if self.when and self.common:
            raise ValueError("an item is read in a branch (when) or in every branch (common)")
        return self


class DateCondition(TopicModel):
    """A date a must-read is read on (task 154b): the template's date fact `fact` (a scope date
    the intake fills from the question, such as the first insurance date) is known and falls in
    [`on_or_after`, `before`). An unknown date never holds: the source is not read, and so not
    unread either. One bound may be left open."""

    fact: str
    on_or_after: date | None = None
    before: date | None = None

    @model_validator(mode="after")
    def _bounded(self) -> Self:
        if self.on_or_after is None and self.before is None:
            raise ValueError(f"when_date {self.fact}: on_or_after, before or both")
        if self.on_or_after is not None and self.before is not None:
            if self.on_or_after >= self.before:
                raise ValueError(f"when_date {self.fact}: on_or_after is before before")
        return self

    def holds(self, day: date | None) -> bool:
        return (
            day is not None
            and (self.on_or_after is None or self.on_or_after <= day)
            and (self.before is None or day < self.before)
        )


class MustRead(SourceRef, Branched):
    """A source the topic requires to be read."""

    # Read only when a date the question gives is in a range (task 154b), besides `when`; its
    # citation is required (`cite`) under the same date condition.
    when_date: DateCondition | None = None

    # The answer must cite it (task 26d) when it was read and its branch is known to hold: the
    # source that imposes the obligation a penalty question asks about, or that decides which
    # insurance status governs. A template's data, reviewed by an expert; never a low-band source.
    cite: bool = False
    # The answer must cite it only in this branch (task 26e): the same shape as `when`, held on
    # known facts only (an unknown value never demands a citation, so it lists no unknown). None:
    # in every branch it is read in, as above.
    cite_when: dict[str, list[str]] | None = None
    # The required sources of one group are alternatives (task 26e): citing any one of them is
    # enough ("4857 m.24" or "4857 m.25" as the ground of a justified termination).
    cite_group: Annotated[str, Field(min_length=1)] | None = None

    @model_validator(mode="after")
    def _cite_scope(self) -> Self:
        if (self.cite_when is not None or self.cite_group is not None) and not self.cite:
            raise ValueError(f"{self.ref}: cite_when and cite_group are for a cite: true source")
        return self


class TemplateQuery(Branched):
    """A search query of the template, in the words of the sources. A plain string in the YAML
    is a query with no `when`: it is searched in every branch."""

    text: Annotated[str, Field(min_length=1)]


class NotRead(TopicModel):
    """A künye the template names (in its texts or as a question basis) that the agent does not
    read, and why: "low bant", "KB'de yok". It changes no behaviour; the template audit
    (`tests/test_topics.py`) requires every such künye to be read or listed here."""

    ref: str
    reason: Annotated[str, Field(min_length=1)]


class Option(TopicModel):
    value: str
    label: str
    # Choosing it means the user said the fact does not apply ("Yer altı işi değil").
    assumed_never: bool = False
    # Words that name the option in a user's message (task 26c), for a branch fact only: when the
    # intake leaves the fact unknown and the aliases of exactly one option occur in the message,
    # code picks that option (`facts.alias_picks`). General vocabulary of the option, never the
    # phrasing of a particular question.
    aliases: list[Annotated[str, Field(min_length=2)]] = []
    # The labels the option had before a change (154b review): a fact stored with an earlier label
    # (a conversation open across the release) still names the option (`facts._matching_option`).
    # Kept for one release, then dropped.
    former_labels: list[Annotated[str, Field(min_length=2)]] = []


class Question(TopicModel):
    text: str
    why: str
    kind: InputKind
    options: list[Option] = []
    basis: list[SourceRef] = []

    @model_validator(mode="after")
    def _options_match_kind(self) -> Self:
        # A date may carry options: the answers that name no date ("Tutanak tutulmadı").
        if (self.kind == "choice" and not self.options) or (
            self.kind not in ("choice", "date") and self.options
        ):
            raise ValueError("a choice has options, a date may, other inputs have none")
        return self

    @model_validator(mode="after")
    def _basis_names_a_section(self) -> Self:
        # "Neden soruyorum" shows the text it rests on: a whole genelge is not such a text.
        for basis in self.basis:
            if basis.category != "admin_act":
                continue
            found = admin_act_section(basis.ref)
            if found is not None and found.section is None:
                raise ValueError(f"a question basis names a section of the genelge: {basis.ref}")
        return self


# The insurance history of a social security case, as separate facts (task 26d): the first
# status, the last one, whether one was subject to more than one, and the first insurance date.
StatusRole = Literal["first_status", "last_status", "several_statuses", "first_date"]
# The roles every template that holds the history has; `first_date` is optional.
STATUS_ROLES: tuple[StatusRole, ...] = ("first_status", "last_status", "several_statuses")
# The option values of the `several_statuses` fact.
SEVERAL_YES = "evet"
SEVERAL_NO = "hayir"


class TopicFact(TopicModel):
    key: str
    label: str
    # The fact's part of the insurance history (task 26d), None for any other fact.
    status_role: StatusRole | None = None
    # An unknown critical fact is asked, and while it is unknown the answer is conditional.
    critical: bool = False
    question: Question | None = None
    # The values the intake picks from for a fact that is never asked: the branch of the topic
    # the question is about ("Ücretin düşürülmesi").
    options: list[Option] = []
    # The fact is critical only in a branch: when every fact named here is in one of the listed
    # states, an option value or UNKNOWN. Pure code decides it; the model asks nothing else.
    asked_when: dict[str, list[str]] = {}
    # The ordinary value of the fact (filter S2, task 29b-1), one Turkish sentence: while the fact
    # is unknown in its branch it is assumed, never asked, and the answer writes the assumption.
    # Critical or not (a fact the question does not mention, like an earlier finding, is ordinarily
    # absent). A partner decision, not a guess: each default names who decided it in the template.
    default: Annotated[str, Field(min_length=3)] | None = None
    # A date fact that by nature is often still ahead (an askerlik sevk date): a date after today
    # is a known date, not an unknown one. Off, the question carries today as its upper bound.
    allow_future: bool = False
    # The fact is the input of what these aspects of the question ask for (task 29b-3: the wage,
    # the input of an amount, for "tutar"). It is asked, unknown and in its branch, exactly when
    # the question asks one of them, whatever the intake model listed, and never otherwise.
    asked_aspects: list[AskedAspect] = []
    # Facts this fact's question asks too (the wage question asks the regular benefits "varsa"):
    # when this fact is asked they are not asked again.
    also_asks: list[str] = []

    @model_validator(mode="after")
    def _critical_is_asked(self) -> Self:
        if self.critical and self.question is None:
            raise ValueError(f"critical fact {self.key} needs a question")
        if self.options and self.question is not None:
            raise ValueError(
                f"{self.key}: the options of an asked fact are the options of its question"
            )
        if self.asked_when and not self.critical:
            raise ValueError(f"{self.key}: asked_when is for a critical fact only")
        if self.asked_aspects and not self.critical:
            raise ValueError(f"{self.key}: asked_aspects is for a critical fact only")
        if self.allow_future and (self.question is None or self.question.kind != "date"):
            raise ValueError(f"{self.key}: allow_future is for a date fact only")
        return self

    @property
    def choices(self) -> list[Option]:
        return self.question.options if self.question is not None else self.options


class CalculationNeed(TopicModel):
    title: str
    needs: Annotated[list[str], Field(min_length=1)]


class Topic(TopicModel):
    id: str
    title: str
    # Tells the intake model what the topic covers.
    description: str
    facts: list[TopicFact]
    # The field of law of the topic (task 26b: every template but the general one names it). A
    # decision search is limited to it (task 25c) unless it is `karma`; the general template's
    # field is the question's (`agent.classify`).
    domain: LawDomain | None = None
    # The fact whose date is the event date (md. 4), if the topic has one.
    event_date_fact: str | None = None
    # A first insurance before this date calls for the status determination first (task 26d):
    # the date a template's sources draw the line of the governing provision at. Data, not code.
    status_transition: date | None = None
    must_read: list[MustRead] = []
    # What the template names but does not read, with the reason (task 26a).
    not_read: list[NotRead] = []
    queries: list[TemplateQuery] = []
    # The distinctions the cards warn about; they go into the prompts as rules.
    traps: list[str] = []
    calculations: list[CalculationNeed] = []

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        keys = [f.key for f in self.facts]
        if len(keys) != len(set(keys)):
            raise ValueError("fact keys must be unique")
        if self.event_date_fact is not None:
            fact = next((f for f in self.facts if f.key == self.event_date_fact), None)
            if fact is None or fact.question is None or fact.question.kind != "date":
                raise ValueError("event_date_fact must be a fact asked as a date")
        for fact in self.facts:
            if fact.key in fact.asked_when:
                raise ValueError(f"{fact.key}: a condition does not name the fact itself")
            self._check_condition(fact.key, "asked_when", fact.asked_when)
            if missing := [k for k in fact.also_asks if self.fact(k) is None]:
                raise ValueError(
                    f"{fact.key}: also_asks names facts the template has not: {missing}"
                )
        for source in self.must_read:
            self._check_condition(source.ref, "when", source.when)
            if source.cite_when is not None:
                self._check_cite_when(source.ref, source.cite_when, source.when)
            if source.when_date is not None:
                self._check_date_condition(source.ref, source.when_date)
        for query in self.queries:
            self._check_condition(query.text, "when", query.when)
        if read := {r.ref for r in self.not_read} & {r.ref for r in self.must_read}:
            raise ValueError(f"not_read names a source the template reads: {sorted(read)}")
        self._check_branches()
        self._check_aliases()
        self._check_status_history()
        return self

    @field_validator("queries", mode="before")
    @classmethod
    def _plain_queries(cls, value: object) -> object:
        if isinstance(value, list):
            return [{"text": q} if isinstance(q, str) else q for q in value]
        return value

    @property
    def branch_facts(self) -> set[str]:
        """The facts that split the template into branches (task 26c): a fact with options that is
        never asked (the intake picks it), and a fact with options another fact's `asked_when` or
        an item's `when` names."""
        named = {
            key
            for condition in [
                *(f.asked_when for f in self.facts),
                *(r.when for r in self.must_read),
                *(q.when for q in self.queries),
            ]
            for key in condition
        }
        return {f.key for f in self.facts if f.choices and (f.question is None or f.key in named)}

    def _check_branches(self) -> None:
        """The branch rule: with a branch fact, every must_read and query says its branch (`when`)
        or that it is read in every branch (`common: true`)."""
        if not self.branch_facts:
            return
        unlabelled = [r.ref for r in self.must_read if not (r.when or r.common)]
        unlabelled += [q.text for q in self.queries if not (q.when or q.common)]
        if unlabelled:
            raise ValueError(
                f"a template with the branch facts {sorted(self.branch_facts)} labels every "
                f"must_read and query with when or common: true; unlabelled: {unlabelled}"
            )

    def status_fact(self, role: StatusRole) -> TopicFact | None:
        return next((f for f in self.facts if f.status_role == role), None)

    def _check_status_history(self) -> None:
        """The insurance history is held whole or not at all: the first and the last status (the
        same options) and whether there were several (yes / no), each once; the first date is a
        date question; a transition date needs it."""
        roles = [f.status_role for f in self.facts if f.status_role is not None]
        if len(roles) != len(set(roles)):
            raise ValueError("a status role is held by one fact")
        if self.status_transition is not None and "first_date" not in roles:
            raise ValueError("status_transition needs the first_date fact")
        if not roles:
            return
        if missing := [r for r in STATUS_ROLES if r not in roles]:
            raise ValueError(f"the insurance history is held whole; missing roles: {missing}")
        first, last, several = (self.status_fact(r) for r in STATUS_ROLES)
        assert first is not None and last is not None and several is not None
        if not first.choices or {o.value for o in first.choices} != {o.value for o in last.choices}:
            raise ValueError("the first and the last status have the same options")
        # Picked by the intake, never asked: they change what is read (a `when`), not what the
        # user must answer; the last status and the first date keep the template's own rule.
        if asked := [f.key for f in (first, several) if f.question is not None]:
            raise ValueError(f"the first status and several statuses are never asked: {asked}")
        if {o.value for o in several.choices} != {SEVERAL_YES, SEVERAL_NO}:
            raise ValueError(f"{several.key}: the options are {SEVERAL_YES} and {SEVERAL_NO}")
        date_fact = self.status_fact("first_date")
        if date_fact is not None and (
            date_fact.question is None or date_fact.question.kind != "date"
        ):
            raise ValueError(f"{date_fact.key}: the first insurance date is asked as a date")

    def _check_aliases(self) -> None:
        branches = self.branch_facts
        for fact in self.facts:
            if not any(o.aliases for o in fact.choices):
                continue
            if fact.key not in branches:
                raise ValueError(f"{fact.key}: aliases are for the options of a branch fact")
            if fact.question is not None and fact.question.kind != "choice":
                raise ValueError(f"{fact.key}: aliases are for a choice, not a date")
            seen: set[str] = set()
            for option in fact.choices:
                words = {alias_form(a) for a in option.aliases}
                if shared := words & seen:
                    raise ValueError(f"{fact.key}: an alias names two options: {sorted(shared)}")
                seen |= words

    def _check_condition(self, owner: str, name: str, condition: dict[str, list[str]]) -> None:
        for key, states in condition.items():
            branch = self.fact(key)
            if branch is None:
                raise ValueError(f"{owner}: {name} names no fact {key}")
            values = {o.value for o in branch.choices}
            if not values:
                raise ValueError(f"{owner}: {name} fact {key} has no options")
            if UNKNOWN in values:
                raise ValueError(f"{key}: {UNKNOWN} is no option value, it is the unknown state")
            if not states:
                raise ValueError(f"{owner}: {name} {key} lists no value")
            if wrong := sorted(set(states) - values - {UNKNOWN}):
                raise ValueError(f"{owner}: {wrong} not an option of {key}")
            # Without "unknown", the condition holds only once the branch is known: so the branch
            # fact must be asked whenever it is unknown, or the fact (the source) drops silently.
            always_asked = branch.critical and all(
                UNKNOWN in other for other in branch.asked_when.values()
            )
            if UNKNOWN not in states and not always_asked:
                raise ValueError(
                    f"{owner}: {key} is not always asked while unknown (never asked or "
                    f"conditional), so the condition lists {UNKNOWN}"
                )

    def _check_cite_when(
        self, owner: str, condition: dict[str, list[str]], when: dict[str, list[str]]
    ) -> None:
        """`cite_when` holds on known facts only: the rules of `when`, but it never lists the
        unknown state (it could not demand a citation) and needs not, as no source drops. A
        value the source's `when` leaves out of a fact it names could never demand a citation
        (the source is not read there), so it is refused; a `common` source has no `when`."""
        if not condition:
            raise ValueError(f"{owner}: cite_when names no fact")
        for key, states in condition.items():
            if not states or UNKNOWN in states:
                raise ValueError(f"{owner}: cite_when {key} lists known values, never {UNKNOWN}")
            self._check_condition(owner, "cite_when", {key: [*states, UNKNOWN]})
            if key in when and (outside := sorted(set(states) - set(when[key]))):
                raise ValueError(f"{owner}: cite_when {key} {outside} not in its when")

    def _check_date_condition(self, owner: str, condition: DateCondition) -> None:
        """A date condition names a date fact other than the event date: a scope date the
        question gives or not (task 154b); the condition itself asks nothing. The event date
        picks the law's version (md. 4), not a source."""
        fact = self.fact(condition.fact)
        if fact is None or fact.question is None or fact.question.kind != "date":
            raise ValueError(f"{owner}: when_date names no date fact {condition.fact}")
        if fact.key == self.event_date_fact:
            raise ValueError(f"{owner}: when_date names the event date {fact.key}")

    def fact(self, key: str) -> TopicFact | None:
        return next((f for f in self.facts if f.key == key), None)


@cache
def load_topics(directory: Path = TOPICS_DIR) -> dict[str, Topic]:
    topics = {}
    for path in sorted(directory.glob("*.yaml")):
        topic = Topic.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        if topic.id != path.stem:
            raise ValueError(f"{path.name}: id must be {path.stem}")
        topics[topic.id] = topic
    if GENERAL not in topics:
        raise ValueError("the general template is missing")
    return topics


def alias_form(text: str) -> str:
    """`text` as aliases (and search queries) are compared: Turkish case folding ("İ" → "i",
    "I" → "ı"), single spaces."""
    return " ".join(text.replace("İ", "i").replace("I", "ı").casefold().split())


def get_topic(topic_id: str | None) -> Topic:
    """The template of `topic_id`; the general one for a topic without a template."""
    topics = load_topics()
    return topics.get(topic_id or GENERAL, topics[GENERAL])


MONTHS = "ocak şubat mart nisan mayıs haziran temmuz ağustos eylül ekim kasım aralık".split()

# A date as Turkish users write it, day first in the numeric forms: "1.2.2008", "01/02/2008",
# "1-2-2008", "2008-02-01" (ISO) and "1 Şubat 2008" (in `alias_form`).
_DATE = re.compile(
    r"(?<!\d)(?:(?P<d>\d{1,2})\s*[./-]\s*(?P<m>\d{1,2})\s*[./-]\s*(?P<y>\d{4})"
    r"|(?P<iy>\d{4})-(?P<im>\d{1,2})-(?P<id>\d{1,2})"
    rf"|(?P<td>\d{{1,2}})\s+(?P<tm>{'|'.join(MONTHS)})\s+(?P<ty>\d{{4}}))(?!\d)"
)


def _date_of(match: re.Match[str]) -> date | None:
    if match["tm"]:
        day, month, year = int(match["td"]), MONTHS.index(match["tm"]) + 1, int(match["ty"])
    elif match["iy"]:
        day, month, year = int(match["id"]), int(match["im"]), int(match["iy"])
    else:
        day, month, year = int(match["d"]), int(match["m"]), int(match["y"])
    try:
        return date(year, month, day)
    except ValueError:
        return None


def parse_date(value: str) -> date | None:
    """`value` as one date: ISO, or as the user writes it (`_DATE`); None for anything else."""
    match = _DATE.fullmatch(alias_form(value))
    return _date_of(match) if match else None


def dated_spans(text: str) -> list[tuple[date, int, int]]:
    """Each valid date written in `text` with its span, in `alias_form(text)` (the caller searches
    that form for the words around it)."""
    return [
        (day, m.start(), m.end())
        for m in _DATE.finditer(alias_form(text))
        if (day := _date_of(m)) is not None
    ]


def dates_in(text: str) -> list[date]:
    """The distinct valid dates written in `text` (`_DATE`), in order."""
    found = (_date_of(m) for m in _DATE.finditer(alias_form(text)))
    return list(dict.fromkeys(d for d in found if d is not None))
