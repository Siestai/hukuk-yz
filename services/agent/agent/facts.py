"""The case facts and the clarification, in pure code (no model, no KB).

The model only fills in what the question says; which questions are asked, in which order, with
which options and "neden soruyorum" text, comes from the topic template. An answer fills the fact
its question completes.
"""

import re
from collections.abc import Collection, Mapping, Sequence
from datetime import UTC, date, datetime
from typing import NamedTuple
from zoneinfo import ZoneInfo

from agent.llm_schemas import GuardFact, IntakeFact, IntakeOutput
from agent.topics import (
    MONTHS,
    SEVERAL_YES,
    UNKNOWN,
    DateCondition,
    Option,
    StatusRole,
    Topic,
    TopicFact,
    alias_form,
    dates_in,
    parse_date,
)
from hukuk_models.chat import (
    CaseFacts,
    CitationRef,
    Clarification,
    ClarificationAnswer,
    ClarificationQuestion,
    Fact,
    QuestionInput,
    QuestionOption,
    QuestionType,
    clamp_title,
)


def _norm(text: str) -> str:
    return " ".join(text.replace("İ", "i").replace("I", "ı").lower().split())


def _matching_option(fact: TopicFact, value: str) -> Option | None:
    """The option `value` names: its value, its label or one of its former labels."""
    key = _norm(value)
    return next(
        (
            o
            for o in fact.choices
            if key in (_norm(o.value), _norm(o.label), *(_norm(f) for f in o.former_labels))
        ),
        None,
    )


# The user's own words that a date is not known (any of these in the question keeps an "unknown").
# "yok" and "geçersiz" count only next to the word "tarih" ("tarihi yok"): "ihbar öneli yok" says
# nothing about a date given before.
_DENIAL = re.compile(
    r"bilmiyor|bilinmiyor|hatırlam|bilgim yok|belirsiz"
    r"|tarih\w*\s+(?:\w+\s+){0,2}?(?:yok|geçersiz)\b|\b(?:yok|geçersiz)\s+tarih"
)


def _supplied_value(found: IntakeFact | None) -> bool:
    return found is not None and found.status != "unknown" and bool((found.value or "").strip())


def _extracted(fact: TopicFact, extracted: IntakeOutput) -> Fact | None:
    """The fact as the intake model read it from the question; None: the question says nothing."""
    found = next((f for f in extracted.facts if f.key == fact.key), None)
    if found is None or found.status == "unknown":
        return None
    # The picked option wins over the user's words; an option the template has not is no pick.
    picked = _matching_option(fact, found.option) if fact.choices and found.option else None
    value = picked.label if picked else (found.value or "").strip()
    if not value:
        return None
    option = picked or _matching_option(fact, value)
    if option is not None:
        value = option.label
    status = "assumed_never" if found.status == "assumed_never" else "known"
    return Fact(key=fact.key, label=fact.label, value=value, status=status)


def stated_in(day: date, question: str) -> bool:
    """The question names `day`: "3.10.2026", "03/10/2026", "2026-10-03" or "3 Ekim 2026"."""
    text = _norm(question)
    day_no, year = rf"0?{day.day}", day.year
    month_no = rf"0?{day.month}"
    patterns = (
        rf"(?<!\d){day_no}\s*[./-]\s*{month_no}\s*[./-]\s*{year}(?!\d)",
        rf"(?<!\d){year}-{month_no}-{day_no}(?!\d)",
        rf"(?<!\d){day_no}\s+{MONTHS[day.month - 1]}\s+{year}(?!\d)",
    )
    return any(re.search(p, text) for p in patterns)


ISTANBUL = ZoneInfo("Europe/Istanbul")

# The event date is the date of the event itself (termination, death, accident, finding, penalty,
# application), never the day a job, an insurance or a status began (#127). The rule is in code:
# a prompt the model may not obey cannot decide which version of the law applies (md. 4).
# Words near a date in the question that say it is the day something began or changed ...
# (matched from the start of a word, so a stem takes Turkish suffixes but never sits inside
# another word: "dava" is not "davalı", "kaza" is not "kazanç".)
_BEGINNING = re.compile(
    r"(?<!\w)(?:başla|girdi|giriş|göreve|atan|geçti|geçiş|tescil|sigortalı ol|sigortalandı"
    r"|ilk sigorta|ssk lı|intisap)"
)
# ... and words that say it is the event, which win when both are near.
_EVENT = re.compile(
    r"(?<!\w)(?:fesih|feshed|çıkar|çıkış|ayrıl|istifa|ölüm|öldü|ölen|vefat|kaza(?!n)|tespit|ceza"
    r"|başvur|bildirim|tebliğ|dava(?!l)|denetim|karar|bildirge|verilme|verildi)"
)
# "işe giriş bildirgesi" is the hire declaration: it names a beginning, not an event.
_HIRE_DECLARATION = re.compile(r"(?<!\w)giriş\s+bildirge\w*")
_NEXT_DATE = re.compile(r"\d{1,2}\s*[./-]\s*\d{1,2}\s*[./-]\s*\d{4}|\d{4}-\d{1,2}-\d{1,2}")


def _date_spans(day: date, question: str) -> list[tuple[int, int]]:
    text = _norm(question)
    day_no, month_no = rf"0?{day.day}", rf"0?{day.month}"
    patterns = (
        rf"(?<!\d){day_no}\s*[./-]\s*{month_no}\s*[./-]\s*{day.year}(?!\d)",
        rf"(?<!\d){day.year}-{month_no}-{day_no}(?!\d)",
        rf"(?<!\d){day_no}\s+{MONTHS[day.month - 1]}\s+{day.year}(?!\d)",
    )
    return [m.span() for p in patterns for m in re.finditer(p, text)]


def _marks_a_beginning(day: date, question: str) -> bool:
    """The question names `day` only as the day something began or changed: the words after it
    (up to the next date, 45 characters) or just before it (25) say "başladım", "girdim",
    "geçtim" and the like, and none says what the event is."""
    text = _norm(question)
    for start, end in _date_spans(day, question):
        after = text[end : end + 45]
        if (nxt := _NEXT_DATE.search(after)) is not None:
            after = after[: nxt.start()]
        before = text[max(0, start - 25) : start]
        near = f"{before} {after}"
        if _BEGINNING.search(near) and not _EVENT.search(_HIRE_DECLARATION.sub(" ", near)):
            return True
    return False


def _supplied_dates(
    topic: Topic, extracted: IntakeOutput, earlier: Mapping[str, Fact]
) -> set[date]:
    """The dates given as template facts other than the event date (first insurance, hire, ...):
    they are those facts' dates, never the event date."""
    dates: set[date] = set()
    for tf in topic.facts:
        if tf.key == topic.event_date_fact or tf.question is None or tf.question.kind != "date":
            continue
        given = next((f.value for f in extracted.facts if f.key == tf.key), None)
        kept = earlier.get(tf.key)
        for value in (given, kept.value if kept else None):
            if value and (day := parse_date(value)) is not None:
                dates.add(day)
    return dates


def _not_an_event(day: date, question: str, other_dates: set[date]) -> bool:
    return day in other_dates or _marks_a_beginning(day, question)


def _stated_event_date(extracted: IntakeOutput, question: str, today: date) -> date | None:
    """The event date the intake model gave, if the question names it and it is not in the future;
    a date the model inferred or invented would pick the wrong version of the law, so it counts as
    unknown and is asked."""
    day = extracted.event_date
    return day if day and day <= today and stated_in(day, question) else None


def build_facts(
    topic: Topic,
    extracted: IntakeOutput,
    previous: CaseFacts | None,
    *,
    question: str,
    today: date,
) -> CaseFacts:
    """The facts of the template, from this question first, then from the earlier turns, matched by
    key (also when the topic changed: a fact the user gave stays given, and is not asked again);
    what neither says is unknown."""
    earlier = {f.key: f for f in previous.facts} if previous else {}
    supplied = {f.key: f for f in extracted.facts}
    other_dates = _supplied_dates(topic, extracted, earlier)
    # An event date that is a hire, first-insurance or status-change date is no event date at all:
    # it counts as not given (earlier turns' event date stays), whatever the model wrote.
    stated_event = _stated_event_date(extracted, question, today)
    if stated_event is not None and _not_an_event(stated_event, question, other_dates):
        stated_event = None
        extracted = extracted.model_copy(update={"event_date": None})
    facts = []
    for tf in topic.facts:
        fact = _extracted(tf, extracted)
        is_date = tf.question is not None and tf.question.kind == "date"
        if is_date:
            # An explicit unknown or rejected correction invalidates the earlier date.
            # Silence alone permits inheritance. Never resurrect a date after rejection.
            supplied_date = tf.key in supplied
            day = parse_date(fact.value or "") if fact else None
            # An option of a date fact is an answer that names no date ("Tutanak tutulmadı").
            no_date = fact is not None and _matching_option(tf, fact.value or "") is not None
            if not no_date and (
                day is None or (day > today and not tf.allow_future) or not stated_in(day, question)
            ):
                fact = None
            if (
                tf.key == topic.event_date_fact
                and day is not None
                and _not_an_event(day, question, other_dates)
            ):
                fact, supplied_date = None, False
            if tf.key == topic.event_date_fact and extracted.event_date is not None:
                if not supplied_date and stated_event is not None:
                    fact = Fact(
                        key=tf.key, label=tf.label, value=stated_event.isoformat(), status="known"
                    )
                elif stated_event is None or day != stated_event:
                    fact = None
                supplied_date = True
            kept = earlier.get(tf.key)
            # The model repeating the date an earlier turn gave, or writing "unknown" for it in a
            # message that does not deny it ("Soruyu tekrar düzgün algıla"), corrects nothing: only
            # the user's own word ("bilmiyorum") or another date replaces what they gave.
            if kept is not None and kept.status == "known":
                same = day is not None and day == parse_date(kept.value or "")
                silent = (
                    tf.key in supplied
                    and not _supplied_value(supplied[tf.key])
                    and not (tf.key == topic.event_date_fact and extracted.event_date is not None)
                )
                if same or (silent and _DENIAL.search(_norm(question)) is None):
                    supplied_date = False
            if not supplied_date:
                fact = kept
        else:
            fact = fact or earlier.get(tf.key)
            # A fact with options is known only as one of them: anything else tells no option
            # (and no branch), and the fact is then asked where it is critical.
            if fact and tf.choices:
                option = _matching_option(tf, fact.value or "")
                # A former label (an earlier turn before a label change) reads as the label now.
                fact = fact.model_copy(update={"value": option.label}) if option else None
        facts.append(fact or Fact(key=tf.key, label=tf.label, status="unknown"))
    # With a template date, the fact is the single source of truth, including unknown.
    event_date = (
        event_date_of(topic, facts)
        if topic.event_date_fact
        else (
            stated_event
            if extracted.event_date is not None
            else previous.event_date
            if previous
            else None
        )
    )
    return with_status_history(
        topic,
        CaseFacts(
            title=clamp_title(extracted.title) or clamp_title(topic.title),
            facts=facts,
            event_date=event_date,
        ),
    )


def event_date_of(topic: Topic, facts: list[Fact]) -> date | None:
    """The date of the template's event-date fact, if it is known."""
    if topic.event_date_fact is None:
        return None
    fact = next((f for f in facts if f.key == topic.event_date_fact), None)
    return parse_date(fact.value) if fact and fact.value else None


def _state(tf: TopicFact, fact: Fact | None) -> str:
    """The option value of the fact; UNKNOWN when it is unknown or its value is no option."""
    option = _matching_option(tf, fact.value) if fact and fact.value else None
    return option.value if option else UNKNOWN


def holds(topic: Topic, facts: CaseFacts, condition: Mapping[str, Sequence[str]]) -> bool:
    """Every fact `condition` names is in one of its listed states (an option value or UNKNOWN):
    the facts are in the branch of an `asked_when` or a must-read `when`."""
    by_key = {f.key: f for f in facts.facts}
    return all(
        _state(branch, by_key.get(key)) in states
        for key, states in condition.items()
        if (branch := topic.fact(key)) is not None
    )


def holds_date(facts: CaseFacts, condition: DateCondition | None) -> bool:
    """The date fact `condition` names is known and in its range (task 154b); no condition: it
    always holds. An unknown date, or a value that is no date, never holds."""
    if condition is None:
        return True
    fact = next((f for f in facts.facts if f.key == condition.fact), None)
    if fact is None or fact.status != "known" or not fact.value:
        return False
    return condition.holds(parse_date(fact.value))


def holds_known(topic: Topic, facts: CaseFacts, condition: Mapping[str, Sequence[str]]) -> bool:
    """Every fact `condition` names is known to be in one of its listed options: the branch is
    the case's, not one read because a fact is unknown. No condition: it always holds."""
    return holds(
        topic,
        facts,
        {key: [s for s in states if s != UNKNOWN] for key, states in condition.items()},
    )


def _status_state(topic: Topic, facts: CaseFacts, role: StatusRole) -> str:
    tf = topic.status_fact(role)
    if tf is None:
        return UNKNOWN
    return _state(tf, next((f for f in facts.facts if f.key == tf.key), None))


def with_status_history(topic: Topic, facts: CaseFacts) -> CaseFacts:
    """`facts` with the several-statuses fact known as "yes" when the first and the last status
    are known and differ (two statuses are more than one; task 26d). This holds over a "no" too:
    that value is the intake model's reading, not verifiably the user's own word, and the two
    statuses are the stronger evidence (the branch's determining sources are then read)."""
    several = topic.status_fact("several_statuses")
    first = _status_state(topic, facts, "first_status")
    last = _status_state(topic, facts, "last_status")
    if several is None or UNKNOWN in (first, last) or first == last:
        return facts
    if _status_state(topic, facts, "several_statuses") == SEVERAL_YES:
        return facts
    yes = next(o for o in several.choices if o.value == SEVERAL_YES)
    filled = Fact(key=several.key, label=several.label, value=yes.label, status="known")
    return facts.model_copy(
        update={"facts": [filled if f.key == several.key else f for f in facts.facts]}
    )


def status_order(topic: Topic, facts: CaseFacts) -> list[str]:
    """Why the answer must first say which provision, which insurance status governs (task 26d),
    as fixed codes: `several_statuses` (known yes), `status_changed` (the first and the last status
    known and different), `first_before_transition` (the first insurance date known and before the
    template's `status_transition`). Empty: no such order is imposed."""
    reasons = []
    if _status_state(topic, facts, "several_statuses") == SEVERAL_YES:
        reasons.append("several_statuses")
    first = _status_state(topic, facts, "first_status")
    last = _status_state(topic, facts, "last_status")
    if UNKNOWN not in (first, last) and first != last:
        reasons.append("status_changed")
    date_fact = topic.status_fact("first_date")
    if date_fact is not None and topic.status_transition is not None:
        given = next((f for f in facts.facts if f.key == date_fact.key), None)
        day = parse_date(given.value) if given and given.value else None
        if day is not None and day < topic.status_transition:
            reasons.append("first_before_transition")
    return reasons


def critical_unknown(
    topic: Topic, facts: CaseFacts, needed: Collection[str] | None = None
) -> list[str]:
    """The keys of the critical facts that are still unknown, in the branch the facts are in.
    `needed`: the facts the question analysis says would change the answer to this question
    (`IntakeOutput.needed_facts`, task 154a); only these count. The template bounds the list,
    the analysis can only take from it. None: no analysis, every such fact counts (the behaviour
    before task 154a). What this returns is asked of an `olay` question and, when still unknown,
    a branch of its answer (`missing_info`)."""
    by_key = {f.key: f for f in facts.facts}
    return [
        tf.key
        for tf in topic.facts
        if tf.critical
        and ((needed is None and not tf.asked_aspects) or (needed is not None and tf.key in needed))
        and (fact := by_key.get(tf.key)) is not None
        and fact.status == "unknown"
        and holds(topic, facts, tf.asked_when)
    ]


class Assumption(NamedTuple):
    """A fact the answer assumes at its ordinary value instead of asking it (filter S2)."""

    key: str
    label: str
    value: str


class FactRoles(NamedTuple):
    """What the intake makes of the facts a question leaves unknown (task 29b-1), by the filters
    S1 to S4 in this order. S1 (no effect on the answer) is a fact in none of the lists."""

    # Role `ask` (S4): None when the intake gave no analysis; then nothing is asked.
    ask: list[str] | None
    # Role `branch` (S3): at most two, the answer writes them as branches.
    branch: list[str]
    # Role `assume` (S2): the template's defaults first, then the intake's.
    assume: list[Assumption]


def fact_roles(topic: Topic, facts: CaseFacts, out: IntakeOutput) -> FactRoles:
    """The roles of the unknown facts of `topic` from the intake's lists. A fact the template
    gives a default is assumed whatever the model listed (the partners' decision is data, not the
    fast model's judgement); a fact that is given is none of the roles; a key of another template
    is dropped; a fact keeps its first role in the order ask, branch, assume. A given
    `deciding_fact` of the template (S1) empties all three lists."""
    unknown = {f.key for f in facts.facts if f.status == "unknown"}
    if out.deciding_fact and topic.fact(out.deciding_fact) and out.deciding_fact not in unknown:
        # S1: a given fact decides the outcome alone, so no other fact matters to it.
        return FactRoles([], [], [])
    by_key = {f.key: f for f in topic.facts}
    defaults = {
        tf.key: Assumption(tf.key, tf.label, tf.default)
        for tf in topic.facts
        if tf.default and tf.key in unknown and holds(topic, facts, tf.asked_when)
    }
    ask = needed_of(topic, out.needed_facts)
    if ask is not None:
        ask = [k for k in ask if k not in defaults]
    taken = set(ask or []) | set(defaults)
    branch = [k for k in out.branch_facts if k in unknown and k in by_key and k not in taken]
    taken |= set(branch)
    assumed = list(defaults.values())
    for item in out.assumed_facts:
        text = (item.value or "").strip()
        if text and item.key in unknown and item.key in by_key and item.key not in taken:
            assumed.append(Assumption(item.key, by_key[item.key].label, text))
    return FactRoles(ask, branch, assumed)


def with_aspect_facts(
    topic: Topic,
    facts: CaseFacts,
    keys: Sequence[str] | None,
    aspects: Sequence[str],
    question_type: QuestionType = "olay",
) -> list[str] | None:
    """`keys` (the role `ask`) after the facts that are asked by an aspect of the question
    (`TopicFact.asked_aspects`, task 29b-3): such a fact is in the list, when unknown and in its
    branch, exactly if the question asks one of its aspects, and out of it otherwise. None with
    nothing to add stays None (no analysis, nothing asked). Only an `olay` question asks a fact of
    its case: a `bilgi` question ("kıdem tazminatı tavanı ne kadar") asks the rule and adds none."""
    by_key = {f.key: f for f in facts.facts}
    kept = [k for k in keys or [] if not (tf := topic.fact(k)) or not tf.asked_aspects]
    added = [
        tf.key
        for tf in topic.facts
        if question_type == "olay"
        and tf.asked_aspects
        and set(tf.asked_aspects) & set(aspects)
        and (fact := by_key.get(tf.key)) is not None
        and fact.status == "unknown"
        and holds(topic, facts, tf.asked_when)
    ]
    if keys is None and not added:
        return None
    covered = {k for key in added if (tf := topic.fact(key)) for k in tf.also_asks}
    return [*(k for k in kept if k not in covered), *added]


def needed_without(topic: Topic, needed: Sequence[str] | None, key: str) -> list[str]:
    """`needed` (None: every critical fact of `topic`, as in `critical_unknown`) without `key`."""
    base = needed if needed is not None else [f.key for f in topic.facts if f.critical]
    return [k for k in base if k != key]


def needed_of(topic: Topic, keys: Sequence[str] | None) -> list[str] | None:
    """The keys of the analysis' `needed_facts` that are facts of `topic` (task 154a review): a
    key of another template or a misspelled one is dropped. None stays None (no analysis); a
    list that keeps none of a non-empty one counts as no analysis either (None: every critical
    unknown fact), so a broken analysis never silently asks nothing."""
    if keys is None:
        return None
    kept = [k for k in keys if topic.fact(k) is not None]
    return None if keys and not kept else kept


def _words_in(words: str, text: str) -> bool:
    """Every word of `words` (of two letters or more) starts a word of `text` (both in
    `alias_form`); no such word: False."""
    found = re.findall(r"\w{2,}", alias_form(words))
    return bool(found) and all(_alias_in(w, text) for w in found)


def _said_in(
    tf: TopicFact | None,
    found: IntakeFact,
    question: str,
    earlier: Mapping[str, Fact] | None = None,
) -> bool:
    """The message itself says the intake fact `found`: its value (a date as `stated_in` reads
    it), or the aliases or the label of the option picked, occur in it. An option the earlier
    facts (`earlier`, by key) did not hold is the model's pick from this message and counts as
    said (154b review); only one they held, the same option, may be copied and must be named.
    `earlier` None: every option must be named."""
    text = alias_form(question)
    option = _matching_option(tf, found.option) if tf and tf.choices and found.option else None
    if option is not None:
        if any(_alias_in(a, text) for a in option.aliases) or _words_in(option.label, text):
            return True
        if earlier is not None and tf is not None:
            held = earlier.get(found.key)
            copied = (
                held is not None
                and held.status != "unknown"
                and bool(held.value)
                and _matching_option(tf, held.value or "") == option
            )
            if not copied:
                return True
    value = (found.value or "").strip()
    if not value:
        return False
    if (day := parse_date(value)) is not None:
        return stated_in(day, question)
    return alias_form(value) in text


def said_in_message(
    topic: Topic, extracted: IntakeOutput, question: str, earlier: CaseFacts | None = None
) -> IntakeOutput:
    """`extracted` with only the facts the message itself says (task 154a review). For a `yeni`
    question: the model saw the earlier facts (`earlier`, the thread's) to judge the relation and
    may copy them; a fact it gives that the message does not say is dropped (left unknown), the
    safe side. An option is dropped only when the earlier facts held that same option and the
    message does not name it (154b review); a free-text value must occur in the message. An
    unknown fact stays as it is."""
    held = {f.key: f for f in earlier.facts} if earlier is not None else None
    kept = [
        f
        for f in extracted.facts
        if f.status == "unknown" or _said_in(topic.fact(f.key), f, question, held)
    ]
    return extracted.model_copy(update={"facts": kept})


def _alias_in(alias: str, text: str) -> bool:
    """`alias` starts a word of `text` (both in `alias_form`); as a stem it takes Turkish
    suffixes ("emekli" in "emekliliğim"), as `_BEGINNING` does, but never sits inside a word."""
    return re.search(rf"(?<!\w){re.escape(alias_form(alias))}", text) is not None


def _alias_affirmed(alias: str, text: str) -> bool:
    """`alias` occurs in `text` (as `_alias_in`) at least once not negated: the word it starts is
    not followed by "değil" or "değildir" ("bordro geçersiz değil" names no option; 154b
    review)."""
    found = re.finditer(rf"(?<!\w){re.escape(alias_form(alias))}\w*", text)
    return any(re.match(r"\s+değil", text[m.end() :]) is None for m in found)


def alias_picks(topic: Topic, facts: CaseFacts, message: str) -> list[IntakeFact]:
    """The branch facts still unknown in `facts` that the aliases of exactly one of their options
    name in `message` (task 26c), as intake facts that pick that option. Two options named: the
    message does not decide the branch, and the fact stays unknown."""
    text = alias_form(message)
    by_key = {f.key: f for f in facts.facts}
    branches = topic.branch_facts
    picks = []
    for tf in topic.facts:
        fact = by_key.get(tf.key)
        if tf.key not in branches or fact is None or fact.status != "unknown":
            continue
        named = [o for o in tf.choices if any(_alias_affirmed(a, text) for a in o.aliases)]
        if len(named) == 1:
            option = named[0]
            status = "assumed_never" if option.assumed_never else "known"
            picks.append(
                IntakeFact(key=tf.key, value=option.label, option=option.value, status=status)
            )
    return picks


def with_facts(extracted: IntakeOutput, added: Sequence[IntakeFact]) -> IntakeOutput:
    """`extracted` with `added` in place of what it said of the same facts."""
    keys = {f.key for f in added}
    return extracted.model_copy(
        update={"facts": [f for f in extracted.facts if f.key not in keys] + list(added)}
    )


class GuardResult(NamedTuple):
    """The facts after the ask guard, and what it filled and refused, for the trace."""

    extracted: IntakeOutput
    facts: CaseFacts
    filled: list[dict[str, str]]
    rejected: list[dict[str, str]]


def _guard_fact(tf: TopicFact, value: str) -> tuple[IntakeFact | None, str]:
    """The intake fact `value` makes of `tf`, or the reason it fits no value of the fact."""
    assert tf.question is not None
    kind = tf.question.kind
    option = _matching_option(tf, value)
    if kind == "choice" and option is None:
        return None, "not_an_option"
    if kind == "date" and option is None:
        day = parse_date(value)
        if day is None:
            return None, "not_a_date"
        value = day.isoformat()
    if option is not None:
        status = "assumed_never" if option.assumed_never else "known"
        return IntakeFact(key=tf.key, value=option.label, option=option.value, status=status), ""
    return IntakeFact(key=tf.key, value=value, status="known"), ""


def value_shape(value: str) -> str:
    """The form of a date value with no date in it, for the trace (KVKK md.31): a four-digit
    run as "yyyy", the others as "d" and "m" in the order the form puts them (ISO: month first),
    then "n"; words as "a". "1.2.2008": "d.m.yyyy"; "2008-02-01": "yyyy-mm-dd"."""
    runs = re.findall(r"\d+|[^\W\d_]+|[\W_]", value.strip())
    numbers = [r for r in runs if r.isdigit()]
    # Day first, as the user writes it; month first after a leading year (ISO).
    order = ["m", "d"] if numbers and len(numbers[0]) == 4 else ["d", "m"]
    shape = []
    for run in runs:
        if run.isdigit():
            placeholder = "y" if len(run) == 4 else order.pop(0) if order else "n"
            shape.append(placeholder * len(run))
        else:
            shape.append("a" if run[0].isalpha() else run)
    return "".join(shape)[:24]


def guard_fill(
    topic: Topic,
    extracted: IntakeOutput,
    facts: CaseFacts,
    previous: CaseFacts | None,
    answers: Sequence[GuardFact],
    asked: Sequence[str],
    *,
    question: str,
    today: date,
) -> GuardResult:
    """The facts of `asked` the ask guard found stated in `question` (task 26c), filled only when
    its quote is in the message word for word (case and spacing aside) and its value fits the
    fact: an option of a choice, a date (or a no-date option) of a date fact. A date fact takes
    its date from the quote when the quote holds exactly one (task 26e: the model's own value may
    be the date misread, day and month swapped); two dates in the quote are not guessed between.
    The facts are then built again by `build_facts`, whose date rules hold unchanged: a date not
    written in the message, a future date, or an event date that is a start date stays unknown.
    `facts`: the facts built from `extracted` and `previous`, returned as they are when nothing
    is filled. The trace has no date: a refused date's form only (`value_shape`)."""
    text = _norm(question)
    candidates: list[tuple[IntakeFact, str, str, str]] = []
    rejected = []
    for answer in answers:
        if answer.status != "stated":
            continue
        tf = topic.fact(answer.key)
        value = (answer.value or "").strip()
        quote = _norm(answer.quote or "")
        is_date = tf is not None and tf.question is not None and tf.question.kind == "date"
        source, reason = "model", ""
        if answer.key not in asked or tf is None or tf.question is None:
            reason = "not_asked"
        elif not value and not (is_date and quote):
            reason = "no_value"
        elif not quote:
            reason = "no_quote"
        elif quote not in text:
            reason = "quote_not_in_message"
        elif is_date and (not value or _matching_option(tf, value) is None):
            # A date fact with no value of the model's may still have its date in the quote.
            quoted = dates_in(quote)
            if len(quoted) > 1:
                reason = "ambiguous_quote_date"
            elif quoted:
                source = "quote"
            elif not value:
                reason = "no_value"
        shape = {"value_shape": value_shape(value)} if is_date and value else {}
        if reason:
            rejected.append({"key": answer.key, "reason": reason, **shape})
            continue
        assert tf is not None
        quoted_value = dates_in(quote)[0].isoformat() if source == "quote" else value
        fact, reason = _guard_fact(tf, quoted_value)
        if fact is None:
            rejected.append({"key": answer.key, "reason": reason, **shape})
            continue
        candidates.append((fact, answer.quote or "", source, shape.get("value_shape", "")))
    if not candidates:
        return GuardResult(extracted, facts, [], rejected)
    guarded = with_facts(extracted, [f for f, *_ in candidates])
    facts = build_facts(topic, guarded, previous, question=question, today=today)
    by_key = {f.key: f for f in facts.facts}
    filled = []
    for fact, quote, source, shape_of in candidates:
        if by_key[fact.key].status == "unknown":
            shape = {"value_shape": shape_of} if shape_of else {}
            rejected.append({"key": fact.key, "reason": "date_rule", "from": source, **shape})
        else:
            filled.append(
                {
                    "key": fact.key,
                    "value": by_key[fact.key].value or "",
                    "quote": quote,
                    "from": source,
                }
            )
    return GuardResult(guarded, facts, filled, rejected)


def today_tr(now: datetime | None = None) -> date:
    """The calendar day in Türkiye (Europe/Istanbul), not the server's: between 00:00 and 03:00
    local time a UTC server is still on the day before. Behaviour change: the event-date check
    and the date input's bound now follow the Turkish day."""
    return (now or datetime.now(UTC)).astimezone(ISTANBUL).date()


def clarification_for(
    topic: Topic,
    facts: CaseFacts,
    sources: dict[str, CitationRef],
    *,
    today: date | None = None,
    needed: Collection[str] | None = None,
) -> Clarification | None:
    """One question per unknown critical fact (of `needed`, see `critical_unknown`), from the
    template; None when nothing is missing. `sources` maps the künye of a basis to the citation
    the knowledge base resolved; a basis it could not resolve is left out, never made up."""
    return _questions(topic, critical_unknown(topic, facts, needed), sources, today or today_tr())


def follow_up(
    topic: Topic,
    asked: Clarification,
    facts: CaseFacts,
    sources: dict[str, CitationRef],
    *,
    today: date | None = None,
    previous: CaseFacts | None = None,
    needed: Collection[str] | None = None,
) -> Clarification | None:
    """The questions of the critical facts the answers to `asked` brought into the branch: still
    unknown, not asked before and (given `previous`, the facts before the answers) not in the
    branch before. None when the answers opened no branch. Not filtered by the question
    analysis' `needed_facts` unless `needed` is given (task 29b-1: the facts of the role `ask`,
    the only ones asked); a fact the template gives a default is never asked then. A fact that
    was in the branch already and that the analysis left out stays out."""
    before = {q.fact_key for q in asked.questions}
    if previous is not None:
        before |= set(critical_unknown(topic, previous))
    keys = [k for k in critical_unknown(topic, facts, needed) if k not in before]
    if needed is not None:
        keys = [k for k in keys if (tf := topic.fact(k)) is not None and tf.default is None]
    return _questions(topic, keys, sources, today or today_tr())


def _questions(
    topic: Topic, keys: list[str], sources: dict[str, CitationRef], today: date
) -> Clarification | None:
    questions: list[ClarificationQuestion] = []
    for key in keys:
        tf = topic.fact(key)
        assert tf is not None and tf.question is not None
        q = tf.question
        questions.append(
            ClarificationQuestion(
                id=f"q{len(questions) + 1}",
                fact_key=key,
                text=q.text,
                why=q.why,
                source_refs=[sources[b.ref] for b in q.basis if b.ref in sources],
                input=QuestionInput(
                    kind=q.kind,
                    options=[QuestionOption(value=o.value, label=o.label) for o in q.options],
                    max_date=today if q.kind == "date" and not tf.allow_future else None,
                ),
            )
        )
    if not questions:
        return None
    return Clarification(questions=questions, index=1, total=len(questions))


def _answered_fact(
    tf: TopicFact, question: ClarificationQuestion, answer: ClarificationAnswer, today: date
) -> Fact:
    """The fact after the answer; an unusable answer ("Bilmiyorum", a value that is no option or
    no date) leaves it unknown."""
    unknown = Fact(key=tf.key, label=tf.label, status="unknown")
    if answer.value is None:
        return unknown
    kind, value = question.input.kind, answer.value.strip()
    option = _matching_option(tf, value)
    if kind == "choice" or (kind == "date" and option is not None):
        if option is None:
            return unknown
        status = "assumed_never" if option.assumed_never else "known"
        return Fact(key=tf.key, label=tf.label, value=option.label, status=status)
    if kind == "date":
        day = parse_date(value)
        if day is None or (day > today and not tf.allow_future):
            return unknown
        return Fact(key=tf.key, label=tf.label, value=day.strftime("%d.%m.%Y"), status="known")
    return Fact(key=tf.key, label=tf.label, value=value, status="known") if value else unknown


def apply_answers(
    topic: Topic,
    clarification: Clarification,
    answers: list[ClarificationAnswer],
    facts: CaseFacts,
    *,
    today: date | None = None,
) -> CaseFacts:
    """`facts` with the answers filled in; a question that got no answer stays as it is."""
    by_id = {q.id: q for q in clarification.questions}
    updated = {f.key: f for f in facts.facts}
    for answer in answers:
        question = by_id.get(answer.question_id)
        tf = topic.fact(question.fact_key) if question else None
        if question is not None and tf is not None:
            updated[tf.key] = _answered_fact(tf, question, answer, today or today_tr())
    merged = [updated[f.key] for f in facts.facts]
    return with_status_history(
        topic,
        facts.model_copy(
            update={
                "facts": merged,
                "event_date": event_date_of(topic, merged)
                if topic.event_date_fact
                else facts.event_date,
            }
        ),
    )
