"""The case facts and the clarification, in pure code (no model, no KB).

The model only fills in what the question says; which questions are asked, in which order, with
which options and "neden soruyorum" text, comes from the topic template. An answer fills the fact
its question completes.
"""

import re
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from agent.llm_schemas import IntakeFact, IntakeOutput
from agent.topics import UNKNOWN, Option, Topic, TopicFact, parse_date
from hukuk_models.chat import (
    CaseFacts,
    CitationRef,
    Clarification,
    ClarificationAnswer,
    ClarificationQuestion,
    Fact,
    QuestionInput,
    QuestionOption,
    clamp_title,
)


def _norm(text: str) -> str:
    return " ".join(text.replace("İ", "i").replace("I", "ı").lower().split())


def _matching_option(fact: TopicFact, value: str) -> Option | None:
    return next(
        (o for o in fact.choices if _norm(value) in (_norm(o.value), _norm(o.label))),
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


_MONTHS = "ocak şubat mart nisan mayıs haziran temmuz ağustos eylül ekim kasım aralık".split()


def stated_in(day: date, question: str) -> bool:
    """The question names `day`: "3.10.2026", "03/10/2026", "2026-10-03" or "3 Ekim 2026"."""
    text = _norm(question)
    day_no, year = rf"0?{day.day}", day.year
    month_no = rf"0?{day.month}"
    patterns = (
        rf"(?<!\d){day_no}\s*[./-]\s*{month_no}\s*[./-]\s*{year}(?!\d)",
        rf"(?<!\d){year}-{month_no}-{day_no}(?!\d)",
        rf"(?<!\d){day_no}\s+{_MONTHS[day.month - 1]}\s+{year}(?!\d)",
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
        rf"(?<!\d){day_no}\s+{_MONTHS[day.month - 1]}\s+{day.year}(?!\d)",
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


# A rule question asks what the rule, the penalty or its basis is, and gives no fact of a case:
# the answer is the rule, with the fact-dependent branches written conditionally, and nothing is
# asked (İbrahim, IB-002). The pattern decides; the intake model's `asks_rule` is a second signal
# that only counts when the question gives no fact either.
_RULE_ASK = re.compile(r"\bnedir\b|\bne kadar\b|\bnekadar\b|\bkaç\s+(?:gün|ay|yıl|lira|tl)\b")
# What makes "nedir" / "ne kadar" a question for the rule itself: a penalty, a statute or a basis
# is named. "Kıdem tazminatı hesabım ne kadar" has none: it is a case, and its facts are asked.
_RULE_CUE = re.compile(r"ceza|yaptırım|dayanak|\bmadde|kanun|mevzuat|yönetmelik|tebliğ")
_RULE_BASIS = re.compile(r"dayanağı|dayanak\s+madde|\bhangi\s+madde|\bhangi\s+kanun")


def is_rule_question(question: str, facts: CaseFacts, extracted: IntakeOutput) -> bool:
    """True when no fact of a case is known (this turn or before) and the question asks for the
    rule itself: it asks for a basis, or asks "nedir" / "ne kadar" about a penalty or a statute, or
    the model's `asks_rule` says so."""
    if any(f.status != "unknown" for f in facts.facts) or facts.event_date is not None:
        return False
    return extracted.asks_rule or asks_rule_by_pattern(question)


def asks_rule_by_pattern(question: str) -> bool:
    """The pattern part of `is_rule_question`: the question asks for a basis, or asks "nedir" /
    "ne kadar" about a penalty or a statute. The baseline of the question type eval (task 26a)."""
    text = _norm(question)
    return _RULE_BASIS.search(text) is not None or (
        _RULE_ASK.search(text) is not None and _RULE_CUE.search(text) is not None
    )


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
            if fact and tf.choices and _matching_option(tf, fact.value or "") is None:
                fact = None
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
    return CaseFacts(
        title=clamp_title(extracted.title) or clamp_title(topic.title),
        facts=facts,
        event_date=event_date,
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


def critical_unknown(topic: Topic, facts: CaseFacts) -> list[str]:
    """The keys of the critical facts that are still unknown, in the branch the facts are in."""
    by_key = {f.key: f for f in facts.facts}
    return [
        tf.key
        for tf in topic.facts
        if tf.critical
        and (fact := by_key.get(tf.key)) is not None
        and fact.status == "unknown"
        and holds(topic, facts, tf.asked_when)
    ]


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
) -> Clarification | None:
    """One question per unknown critical fact, from the template; None when nothing is missing.
    `sources` maps the künye of a basis to the citation the knowledge base resolved; a basis it
    could not resolve is left out, never made up."""
    return _questions(topic, critical_unknown(topic, facts), sources, today or today_tr())


def follow_up(
    topic: Topic,
    asked: Clarification,
    facts: CaseFacts,
    sources: dict[str, CitationRef],
    *,
    today: date | None = None,
) -> Clarification | None:
    """The questions of the critical facts the answers to `asked` brought into the branch: still
    unknown and not asked before. None when the answers opened no branch."""
    before = {q.fact_key for q in asked.questions}
    keys = [k for k in critical_unknown(topic, facts) if k not in before]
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
    return facts.model_copy(
        update={
            "facts": merged,
            "event_date": event_date_of(topic, merged)
            if topic.event_date_fact
            else facts.event_date,
        }
    )
