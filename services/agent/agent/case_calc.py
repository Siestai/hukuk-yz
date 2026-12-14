"""Computation in a concrete case (task 154c; md. 29: no calculation by the model).

A case question that gives a start date and/or a day count of contribution and asks about the
entitlement or its time is computed here, against the thresholds of the verified holding rows:
for each alternative condition (e.g. N days; or X years of insurance and M days) the
missing days, the date the years condition is met, and the earliest date under a stated
assumption (uninterrupted work, 30 days of contribution a month). The numbers come from the rows'
quotes, never from the model: a threshold the quote does not write (in digits or in words, with
its unit) is dropped. Conditions code does not compute (an age, years with the same employer) are
written as conditions of the result."""

import calendar
import re
from collections import Counter
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Literal

from hukuk_calc.money import amounts_in, format_tl

from agent.llm_schemas import RowDraft, ThresholdDraft
from agent.topics import alias_form, dated_spans, parse_date
from hukuk_models.chat import (
    Calculation,
    CalculationAlternative,
    CaseFacts,
    HoldingRow,
    ThresholdKind,
)

# The unit each kind is written with in the source.
UNITS: dict[ThresholdKind, str] = {
    "prim_gunu": "gün",
    "sigortalilik_yili": "yıl",
    "yas": "yaş",
    "hizmet_yili": "yıl",
}
# The kinds code computes; the others are conditions of the result.
COMPUTED: frozenset[ThresholdKind] = frozenset({"prim_gunu", "sigortalilik_yili"})
# A month of contribution, as the assumption the answer states.
DAYS_PER_MONTH = 30
TITLE = "Eksik prim günü ve en erken tarih"

# Why a threshold drops: fixed codes, for the trace.
NOT_IN_QUOTE = "not_in_quote"
UNIT_MISMATCH = "unit_mismatch"
GROUP_SOURCES = "group_sources"
GROUP_CONFLICT = "group_conflict"
UNGROUPED = "ungrouped"


# Numbers in a quote: digits ("7000", "7.000") or Turkish number words ("onbeş", "yedi bin"),
# followed by the unit ("gün", "yıldan", "yaşını"; "tam yıl"). Read in `alias_form`.
_WORD_VALUES = {
    "bir": 1,
    "iki": 2,
    "üç": 3,
    "dört": 4,
    "beş": 5,
    "altı": 6,
    "yedi": 7,
    "sekiz": 8,
    "dokuz": 9,
    "on": 10,
    "yirmi": 20,
    "otuz": 30,
    "kırk": 40,
    "elli": 50,
    "altmış": 60,
    "yetmiş": 70,
    "seksen": 80,
    "doksan": 90,
    "yüz": 100,
    "bin": 1000,
}
# Longest first, so that "altmış" is not read as "altı".
_WORD = "|".join(sorted(_WORD_VALUES, key=len, reverse=True))
_UNIT_AFTER = r"\s*(?:tam\s+)?(gün|yıl|yaş)"
_DIGIT_NUMBER = re.compile(r"(?<![\w.,])(\d{1,3}(?:\.\d{3})+|\d+)(?![.,]?\d)" + _UNIT_AFTER)
_WORD_NUMBER = re.compile(rf"(?<!\w)((?:(?:{_WORD})\s?)+?)\s*(?:tam\s+)?(gün|yıl|yaş)")
_MORPHEME = re.compile(_WORD)


def _digits(text: str) -> int:
    return int(text.replace(".", ""))


def words_value(text: str) -> int | None:
    """A Turkish number written in words ("onbeş", "yedi bin", "üçbinaltıyüz"); None if the text
    is not one number word sequence."""
    compact = text.replace(" ", "")
    parts: list[int] = []
    pos = 0
    while pos < len(compact):
        m = _MORPHEME.match(compact, pos)
        if m is None:
            return None
        parts.append(_WORD_VALUES[m.group(0)])
        pos = m.end()
    if not parts:
        return None
    total, group = 0, 0
    for v in parts:
        if v == 1000:
            total += (group or 1) * 1000
            group = 0
        elif v == 100:
            group = (group or 1) * 100 if group < 100 else group + 100
        else:
            group += v
    return total + group


def quote_numbers(quote: str) -> set[tuple[int, str]]:
    """The (number, unit) pairs `quote` writes, in digits or in words."""
    text = alias_form(quote)
    found = {(_digits(m[1]), m[2]) for m in _DIGIT_NUMBER.finditer(text)}
    for m in _WORD_NUMBER.finditer(text):
        if (value := words_value(m[1])) is not None:
            found.add((value, m[2]))
    return found


def threshold_problem(threshold: ThresholdDraft, quote: str) -> str | None:
    """Why the threshold drops, or None: its unit is that of its kind and the quote writes its
    number with that unit."""
    unit = UNITS[threshold.kind]
    if threshold.unit != unit:
        return UNIT_MISMATCH
    if (threshold.value, unit) not in quote_numbers(quote):
        return NOT_IN_QUOTE
    return None


# An "or" written in a quote: one row that states alternatives ("N gün ... veya X yıl").
_OR_IN_QUOTE = re.compile(r"(?<!\w)(?:veya|ya\s+da)(?!\w)")


def has_or(quote: str) -> bool:
    return _OR_IN_QUOTE.search(alias_form(quote)) is not None


@dataclass(frozen=True)
class RowThreshold:
    """A threshold of a verified row: its kind and number (in the quote), the model's group id
    (scoped to the draft it came from), the row's source, and whether the row's quote writes an
    "or"."""

    kind: ThresholdKind
    value: int
    group: str | None
    source_id: str
    ref: str
    or_in_quote: bool = False

    def as_state(self, row: int) -> dict[str, Any]:
        return {
            "row": row,
            "kind": self.kind,
            "value": self.value,
            "group": self.group,
            "source_id": self.source_id,
            "ref": self.ref,
            "or_in_quote": self.or_in_quote,
        }

    @classmethod
    def from_state(cls, data: dict[str, Any]) -> "RowThreshold":
        return cls(
            data["kind"],
            data["value"],
            data["group"],
            data["source_id"],
            data["ref"],
            data.get("or_in_quote", False),
        )


def row_thresholds(
    draft: RowDraft, kept: HoldingRow, scope: int = 0
) -> tuple[list[RowThreshold], Counter[str]]:
    """The thresholds of a kept row whose number its (verified) quote writes, and the codes of
    those dropped. The model's group id is prefixed with `scope` (the index of the draft the row
    came from): ids of different drafts are never one group."""
    kept_thresholds: list[RowThreshold] = []
    dropped: Counter[str] = Counter()
    group = f"{scope}:{draft.alternative}" if draft.alternative is not None else None
    either = has_or(kept.condition_quote)
    for t in draft.thresholds:
        if problem := threshold_problem(t, kept.condition_quote):
            dropped[problem] += 1
            continue
        found = RowThreshold(
            t.kind, t.value, group, kept.citation.source_id, kept.citation.ref, either
        )
        if found not in kept_thresholds:
            kept_thresholds.append(found)
    return kept_thresholds, dropped


# Between two quotes of one source (task 154d): an "or" makes them alternatives, an "and" with
# no "or" one alternative ("ve" binds closer than "veya"). A gap longer than this, or one that
# ends a sentence, joins nothing.
JOIN_GAP_CHARS = 200
_AND_IN_GAP = re.compile(r"(?<!\w)ve(?!\w)")
# A sentence break between two quotes: ".", ";" and also ":" before a space. A list after a colon
# ("aşağıdaki şartlar: a) ... veya b) ...") is therefore never grouped from the text; its rows go
# to the holding model's one grouping correction, then fall back to "not computed" (154d review:
# accepted, the colon often closes a heading the quotes do not share).
_SENTENCE_IN_GAP = re.compile(r"[.;:]\s")
Join = Literal["or", "and"]


def joined_by(gap: str) -> Join | None:
    """How the source joins two quoted conditions, from the text between them: "or" when it
    writes "veya"/"ya da", "and" when it writes only "ve", None when neither or when the gap is
    long or crosses a sentence."""
    text = alias_form(gap)
    if len(text) > JOIN_GAP_CHARS or _SENTENCE_IN_GAP.search(f"{text} "):
        return None
    if has_or(text):
        return "or"
    return "and" if _AND_IN_GAP.search(text) else None


def grouped_by_text(
    numbered: Sequence[tuple[int, RowThreshold]], gaps: Sequence[Join | None]
) -> list[tuple[int, RowThreshold]]:
    """Group ids for rows the model left with none (task 154d), from the source's own words:
    `numbered` are the thresholds of rows that all cite one source and have no group id, and
    `gaps` how the source joins each row to the next one in the text (`joined_by`), the rows
    ordered by where their quotes stand. An "and" keeps the next row in the group, an "or" opens
    a new one. Any unknown join leaves the rows as they were (they stay ambiguous)."""
    rows = list(dict.fromkeys(n for n, _ in numbered))
    if len(gaps) != len(rows) - 1 or None in gaps:
        return list(numbered)
    group, of_row = 1, {rows[0]: 1}
    for row, join in zip(rows[1:], gaps, strict=True):
        group += join == "or"
        of_row[row] = group
    return [(n, replace(t, group=f"text:{of_row[n]}")) for n, t in numbered]


@dataclass(frozen=True)
class Alternative:
    """One alternative condition: thresholds that hold together, from one source."""

    ref: str
    thresholds: tuple[tuple[ThresholdKind, int], ...]

    @property
    def computed(self) -> bool:
        return any(kind in COMPUTED for kind, _ in self.thresholds)


def alternatives(
    numbered: Sequence[tuple[int, RowThreshold]],
) -> tuple[list[Alternative], Counter[str]]:
    """The alternatives the thresholds of the rows (with their row numbers) make. Rows sharing a
    group id are one alternative (an "and"), different ids are an "or". A group is kept only if
    all its rows cite the same source and it states each kind once. Rows with no group id are
    ambiguous (an "and" or an "or" is not known) and drop when: any other row has a group id,
    there are several of them, or the one row states thresholds of more than one kind and its
    quote writes "veya"/"ya da". Otherwise the one ungrouped row is an alternative of its own
    (its thresholds hold together). Duplicate alternatives count once."""
    dropped: Counter[str] = Counter()
    groups: dict[str, list[tuple[int, RowThreshold]]] = {}
    for number, t in numbered:
        key = f"g:{t.group}" if t.group is not None else f"r:{number}"
        groups.setdefault(key, []).append((number, t))
    ungrouped = [k for k in groups if k.startswith("r:")]
    any_grouped = len(ungrouped) < len(groups)
    found: list[Alternative] = []
    for key, members in groups.items():
        if key.startswith("r:") and (
            any_grouped
            or len(ungrouped) > 1
            or (len({t.kind for _, t in members}) > 1 and any(t.or_in_quote for _, t in members))
        ):
            dropped[UNGROUPED] += len(members)
            continue
        if len({t.source_id for _, t in members}) > 1:
            dropped[GROUP_SOURCES] += len(members)
            continue
        values: dict[ThresholdKind, int] = {}
        conflict = False
        for _, t in members:
            if values.setdefault(t.kind, t.value) != t.value:
                conflict = True
        if conflict:
            dropped[GROUP_CONFLICT] += len(members)
            continue
        ordered = tuple(sorted(values.items(), key=lambda kv: _KIND_ORDER[kv[0]]))
        alternative = Alternative(members[0][1].ref, ordered)
        if all(a.thresholds != alternative.thresholds for a in found):
            found.append(alternative)
    return found, dropped


_KIND_ORDER: dict[ThresholdKind, int] = {
    "sigortalilik_yili": 0,
    "prim_gunu": 1,
    "hizmet_yili": 2,
    "yas": 3,
}


# The case's values. The question as the user wrote it; the facts as the intake (or the user's
# correction) recorded them, which win.
_NUMBER = r"(\d{1,3}(?:\.\d{3})+|\d+)"
# A day count followed by "eksik"/"kal..." is what is missing, not what is given ("25 gün primim
# eksik mi?").
_NOT_GIVEN = r"(?!\w)(?!\s+(?:eksi|kal))"
_DAYS_IN_QUESTION = (
    re.compile(rf"(?<![\w.,]){_NUMBER}\s*gün\w*\s+(?:\w+\s+){{0,2}}?prim\w*{_NOT_GIVEN}"),
    re.compile(rf"(?<![\w.,]){_NUMBER}\s*prim\w*\s+gün\w*{_NOT_GIVEN}"),
    re.compile(rf"prim\w*\s+gün\w*\s+(?:sayı\w*\s+)?(?:\w+\s+)?{_NUMBER}(?![.,]?\d){_NOT_GIVEN}"),
)
_YEARS_IN_QUESTION = re.compile(rf"(?<![\w.,]){_NUMBER}\s*yıl\w*\s+(?:\w+\s+){{0,1}}?sigortalı\w*")
# What marks a date as the start: the beginning of work or of the insurance.
_START_WORDS = re.compile(r"(?:başla|giriş|gir|sigortalı)\w*")
_INSURANCE_WORD = re.compile(r"sigortalı\w*")
_START_FACTS = ("ilk_sigortalilik_tarihi",)
_DAY_FACTS = ("prim_gun_sayisi",)


@dataclass(frozen=True)
class CaseInputs:
    start: date | None = None
    # The start was given as the date work began, taken as the first insurance date.
    start_is_entry: bool = False
    days: int | None = None
    insured_years: int | None = None

    @property
    def given(self) -> bool:
        return self.start is not None or self.days is not None or self.insured_years is not None


def _one(values: Iterable[int]) -> int | None:
    distinct = set(values)
    return distinct.pop() if len(distinct) == 1 else None


def _start_words(text: str, start: int, end: int) -> list[str]:
    """The words that make the date at `start`..`end` a start: the three after it ("'da işe
    başladım", "tarihinde sigortalı oldum") if one of them is a start word, else the three before
    it if they end in "tarih..." ("işe giriş tarihim 1.2.2006")."""
    after = re.findall(r"\w+", text[end:])[:3]
    if any(_START_WORDS.fullmatch(w) for w in after):
        return after
    before = re.findall(r"\w+", text[:start])[-3:]
    if before and before[-1].startswith("tarih") and any(_START_WORDS.fullmatch(w) for w in before):
        return before
    return []


def _question_start(question: str, today: date) -> tuple[date | None, bool]:
    """The one start date the question gives (a date not after today, with the beginning of work
    or of the insurance next to it), and whether it is the date work began."""
    text = alias_form(question)
    starts: dict[date, bool] = {}
    for day, start, end in dated_spans(question):
        if day > today or not (words := _start_words(text, start, end)):
            continue
        entry = not any(_INSURANCE_WORD.fullmatch(w) for w in words)
        starts[day] = starts.get(day, True) and entry
    if len(starts) != 1:
        return None, False
    ((day, entry),) = starts.items()
    return day, entry


def _fact_value(facts: CaseFacts, keys: Sequence[str]) -> str | None:
    for f in facts.facts:
        if f.key in keys and f.status == "known" and f.value:
            return f.value
    return None


def case_inputs(question: str, facts: CaseFacts, today: date) -> CaseInputs:
    """The start date, the day count of contribution and the years of insurance the case gives:
    from the facts where recorded, else from the question; a value the question gives twice
    differently is none."""
    text = alias_form(question)
    start, entry = _question_start(question, today)
    if (written := _fact_value(facts, _START_FACTS)) and (day := parse_date(written)):
        entry = entry and day == start
        start = day
    days = _one(_digits(m[1]) for p in _DAYS_IN_QUESTION for m in p.finditer(text))
    if written := _fact_value(facts, _DAY_FACTS):
        days = _one(_digits(m) for m in re.findall(_NUMBER, alias_form(written))) or days
    years = _one(_digits(m[1]) for m in _YEARS_IN_QUESTION.finditer(text))
    return CaseInputs(start, entry and start is not None, days, years)


def add_months(day: date, months: int) -> date:
    """`day` `months` calendar months later; the 31st of a shorter month is its last day."""
    month = day.month - 1 + months
    year, month = day.year + month // 12, month % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def add_years(day: date, years: int) -> date:
    """`day` `years` years later; 29 February in a year with none is 28 February."""
    return add_months(day, 12 * years)


def date_after_days(today: date, days: int) -> date:
    """The date `days` of contribution after `today` at `DAYS_PER_MONTH` days a month: whole
    months as calendar months, the rest as days."""
    months, rest = divmod(days, DAYS_PER_MONTH)
    return add_months(today, months) + timedelta(days=rest)


def tr_number(value: int) -> str:
    return f"{value:,}".replace(",", ".")


def tr_date(day: date) -> str:
    return day.strftime("%d.%m.%Y")


def _threshold_text(kind: ThresholdKind, value: int) -> str:
    return {
        "prim_gunu": f"{tr_number(value)} gün prim",
        "sigortalilik_yili": f"{value} yıl sigortalılık",
        "yas": f"{value} yaş",
        "hizmet_yili": f"{value} yıl hizmet",
    }[kind]


def _label(alternative: Alternative) -> str:
    return " ve ".join(_threshold_text(k, v) for k, v in alternative.thresholds)


def _computed_alternative(
    alternative: Alternative, inputs: CaseInputs, today: date
) -> tuple[CalculationAlternative, list[str]]:
    """The result of one alternative and what it lacks to be computed."""
    missing_days: int | None = None
    years_met_on: date | None = None
    parts: list[date] = [today]
    needs: list[str] = []
    open_conditions: list[str] = []
    for kind, value in alternative.thresholds:
        if kind == "prim_gunu":
            if inputs.days is None:
                needs.append("Bugüne kadarki prim gün sayısı")
                continue
            missing_days = max(0, value - inputs.days)
            parts.append(date_after_days(today, missing_days))
        elif kind == "sigortalilik_yili":
            if inputs.start is not None:
                years_met_on = add_years(inputs.start, value)
            elif inputs.insured_years is not None:
                years_met_on = add_years(today, max(0, value - inputs.insured_years))
            else:
                needs.append("İlk sigortalılık (işe giriş) tarihi")
                continue
            parts.append(years_met_on)
        else:
            open_conditions.append(_threshold_text(kind, value))
    return (
        CalculationAlternative(
            label=_label(alternative),
            ref=alternative.ref,
            missing_days=missing_days,
            years_met_on=years_met_on,
            earliest=None if needs else max(parts),
            open_conditions=open_conditions,
        ),
        needs,
    )


# Why nothing (or not everything) was computed: fixed codes, for the trace.
NO_THRESHOLD_CODE = "no_threshold"
MISSING_FACT = "missing_fact"


@dataclass
class CaseCalc:
    """The computation of a case question: the public result, whether a number was computed,
    the numbers the answer may state (the gate's check) and the kinds of thresholds used."""

    calculation: Calculation
    computed: bool
    days: set[int] = field(default_factory=set)
    dates: set[date] = field(default_factory=set)
    kinds: frozenset[ThresholdKind] = frozenset()
    # Task 29b-3, an amount computation (`agent.amount_calc`): the TL amounts the answer may state
    # (None: not an amount computation, TL amounts are not checked), the kinds computed
    # ("ihbar", "kidem"), the draft's instruction and what the correction tells it the computation
    # gave.
    amounts: frozenset[Decimal] | None = None
    amount_kinds: tuple[str, ...] = ()
    prompt: str = ""
    told: str = ""

    def trace(self) -> dict[str, Any]:
        """What the trace keeps (KVKK md. 31): only facts of the computation that hold no value
        of the user's case. No missing days, no date, no input: they are derived from the user's
        day count and start date and stay in the answer only."""
        reason = None
        if self.amounts is not None:
            reason = MISSING_FACT if self.calculation.needs else None
            return {
                "computed": self.computed,
                "amount_kinds": list(self.amount_kinds),
                "not_computed": reason,
            }
        if not self.computed:
            reason = NO_THRESHOLD_CODE
        elif self.calculation.needs:
            reason = MISSING_FACT
        return {
            "computed": self.computed,
            "alternatives": len(self.calculation.alternatives),
            "kinds": sorted(self.kinds, key=lambda k: _KIND_ORDER[k]),
            "not_computed": reason,
        }


NO_THRESHOLD = (
    "Okunan kaynaklarda doğrulanmış sayısal eşik (prim günü veya sigortalılık süresi) "
    "bulunamamıştır; eksik gün ve en erken tarih hesaplanmamıştır"
)


def _inputs_text(inputs: CaseInputs, today: date) -> list[str]:
    lines = []
    if inputs.start is not None:
        lines.append(f"İlk sigortalılık (işe giriş) tarihi: {tr_date(inputs.start)}")
    if inputs.insured_years is not None:
        lines.append(f"Sigortalılık süresi: {inputs.insured_years} yıl")
    if inputs.days is not None:
        lines.append(f"Bugüne kadarki prim günü: {tr_number(inputs.days)}")
    lines.append(f"Hesap tarihi: {tr_date(today)}")
    return lines


def compute(found: Sequence[Alternative], inputs: CaseInputs, today: date) -> CaseCalc | None:
    """The computation against the alternatives (`alternatives`); None when nothing is to be
    computed: no alternative with a computed kind and no day count or years given."""
    computed = [a for a in found if a.computed]
    conditions = [
        f"{_label(a)} koşulu ({a.ref}) hesaplanmamıştır; ayrıca sağlanmalıdır."
        for a in found
        if not a.computed
    ]
    if not computed:
        if inputs.days is None and inputs.insured_years is None:
            return None
        return CaseCalc(
            Calculation(
                title=TITLE,
                needs=[NO_THRESHOLD],
                inputs=_inputs_text(inputs, today),
                conditions=conditions,
            ),
            computed=False,
            kinds=frozenset(k for a in found for k, _ in a.thresholds),
        )
    results = []
    needs: list[str] = []
    for alternative in computed:
        result, lacking = _computed_alternative(alternative, inputs, today)
        results.append(result)
        needs += [n for n in lacking if n not in needs]
        conditions += [
            f"{c} koşulu ({alternative.ref}) hesaplanmamıştır; ayrıca sağlanmalıdır."
            for c in result.open_conditions
        ]
    dates = [r.earliest for r in results]
    earliest = min(d for d in dates if d is not None) if None not in dates else None
    assumptions = [
        "Bugünden sonra kesintisiz çalışıldığı ve her ay 30 gün prim bildirildiği varsayılmıştır "
        "(30 gün bir ay sayılmıştır).",
        f"Hesap {tr_date(today)} tarihine göre yapılmıştır.",
    ]
    if inputs.days is not None:
        assumptions.append("Verilen prim günü bugüne kadarki toplam prim günü kabul edilmiştir.")
    if inputs.start_is_entry:
        assumptions.append("Verilen işe giriş tarihi ilk sigortalılık başlangıcı kabul edilmiştir.")
    if inputs.start is None and inputs.insured_years is not None:
        assumptions.append(
            "Verilen sigortalılık süresi hesap tarihinde tamamlanmış tam yıl kabul edilmiş; "
            "eksik yıllar hesap tarihinden itibaren tam yıl olarak sayılmıştır."
        )
    summary = None
    if earliest is not None:
        which = [r.label for r in results if r.earliest == earliest]
        summary = (
            "Koşullar hesap tarihinde sağlanmaktadır"
            if earliest == today
            else f"Koşulların en erken sağlandığı tarih {tr_date(earliest)}"
        ) + f" ({' / '.join(which)} koşuluyla)."
    calculation = Calculation(
        title=TITLE,
        needs=needs,
        inputs=_inputs_text(inputs, today),
        alternatives=results,
        earliest=earliest,
        summary=summary,
        assumptions=assumptions,
        conditions=conditions,
    )
    days = {r.missing_days for r in results if r.missing_days is not None}
    dates_ok = {d for r in results for d in (r.years_met_on, r.earliest) if d is not None}
    return CaseCalc(
        calculation,
        computed=True,
        days=days,
        dates={*dates_ok, today},
        kinds=frozenset(k for a in found for k, _ in a.thresholds),
    )


def case_calculation(
    *,
    question: str,
    facts: CaseFacts,
    thresholds: Sequence[tuple[int, RowThreshold]],
    question_type: str,
    asked_aspects: Sequence[str],
    today: date,
) -> tuple[CaseCalc | None, Counter[str]]:
    """The computation of a case question (`olay`) that asks about the entitlement or its time
    (`kosul` or `sure`) and gives a start date, a day count or years; None for any other
    question. Also the codes of the thresholds the grouping dropped."""
    if not computes(
        question=question,
        facts=facts,
        question_type=question_type,
        asked_aspects=asked_aspects,
        today=today,
    ):
        return None, Counter()
    found, dropped = alternatives(thresholds)
    return compute(found, case_inputs(question, facts, today), today), dropped


def computes(
    *,
    question: str,
    facts: CaseFacts,
    question_type: str,
    asked_aspects: Sequence[str],
    today: date,
) -> bool:
    """The question is one `case_calculation` computes: a case (`olay`) that asks about the
    entitlement or its time and gives a start date, a day count or years."""
    return (
        question_type == "olay"
        and bool({"kosul", "sure"} & set(asked_aspects))
        and case_inputs(question, facts, today).given
    )


def ungrouped_rows(thresholds: Sequence[tuple[int, RowThreshold]]) -> list[int]:
    """The numbers of the rows whose thresholds the grouping drops as ambiguous (`UNGROUPED`):
    those with no group id, when `alternatives` drops any such threshold (task 154d)."""
    _, dropped = alternatives(thresholds)
    if not dropped[UNGROUPED]:
        return []
    return list(dict.fromkeys(n for n, t in thresholds if t.group is None))


def prompt_block(calc: CaseCalc) -> str:
    """What the draft is told of the computation: the fixed numbers, never to be recomputed."""
    if calc.amounts is not None:
        return calc.prompt
    c = calc.calculation
    if not calc.computed:
        return (
            "Hesap motoru: "
            + "; ".join(c.needs)
            + ". Eksik gün veya en erken tarih için sayı yazma; cevapta hangi olgunun veya "
            "kaynağın eksik olduğunu söyle."
        )
    lines = [
        "Hesap motorunun sonucu (doğrulanmış eşiklerle kodla hesaplanmıştır; bu sayıları aynen "
        "kullan, kendin hesap yapma, başka eksik gün veya tarih yazma):",
        *(f"- Girdi: {i}" for i in c.inputs),
    ]
    for a in c.alternatives:
        parts = [f"- Seçenek «{a.label}» ({a.ref}):"]
        if a.missing_days is not None:
            parts.append(f"eksik prim günü {tr_number(a.missing_days)}")
        if a.years_met_on is not None:
            parts.append(f"sigortalılık süresinin dolduğu tarih {tr_date(a.years_met_on)}")
        parts.append(
            f"en erken tarih {tr_date(a.earliest)}"
            if a.earliest
            else "en erken tarih hesaplanamadı"
        )
        lines.append(" ".join(parts[:1]) + " " + "; ".join(parts[1:]) + ".")
    if c.earliest is not None:
        lines.append(f"- Genel en erken tarih: {tr_date(c.earliest)}.")
    if c.needs:
        lines.append(f"- Hesap için eksik olgu: {', '.join(c.needs)}.")
    lines += [f"- Varsayım: {a}" for a in c.assumptions]
    lines += [f"- Hesaplanmayan koşul: {k}" for k in c.conditions]
    lines.append(
        "Cevapta eksik gün sayısını ve en erken tarihi bu değerlerle ve varsayımı belirterek "
        "yaz; hesaplanmayan koşulları sonucun koşulu olarak yaz."
    )
    return "\n".join(lines)


# What the answer states as missing days: "1.200 gün daha", "1200 gün prim eksiği",
# "eksik prim gün sayısı 1.200". In `alias_form`.
# "Eksiksiz" (in full) is no missing count; a number after "eksik"/"kalan" is a day count only
# if "gün" follows it or the label before it is one of days ("eksik prim günü 1.200"), and then
# not if another unit follows ("kalan 40 ay", "kalanı 2031 yılında").
_MISSING = r"(?:eksik(?!siz)|kalan)\w*"
_LINK = r"\s*(?::|olarak|ise)?\s*"
_STATED_DAYS = (
    re.compile(rf"(?<![\w.,]){_NUMBER}\s*gün\w*\s+(?:prim\w*\s+)?(?:daha|eksi(?!ksiz)\w*|kal\w*)"),
    re.compile(
        rf"(?<!\w){_MISSING}(?:\s+(?:prim|sayı|süre|ödeme)\w*)*{_LINK}{_NUMBER}(?![.,]?\d)"
        r"\s*gün"
    ),
    re.compile(
        rf"(?<!\w){_MISSING}(?:\s+(?:prim|ödeme)\w*)*\s+gün\w*(?:\s+sayı\w*)?{_LINK}"
        rf"{_NUMBER}(?![.,]?\d)(?!\s*(?:ay|yıl|yaş|hafta|tarih)\w*)"
    ),
)


def stated_days(text: str) -> set[int]:
    """The day counts `text` states as missing."""
    folded = alias_form(text)
    return {_digits(m[1]) for p in _STATED_DAYS for m in p.finditer(folded)}


def wrong_numbers(
    text: str,
    calc: CaseCalc,
    known: set[date],
    today: date,
    known_amounts: Collection[Decimal] = (),
) -> list[str]:
    """The missing-day counts, future dates and (for an amount computation, task 29b-3) TL amounts
    `text` states that the computation does not have (`known`, `known_amounts`: the dates and
    amounts of the question, facts and sources, which may be repeated)."""
    wrong = [f"{tr_number(d)} gün" for d in sorted(stated_days(text) - calc.days)]
    wrong += [
        tr_date(d)
        for d, _, _ in dated_spans(text)
        if d > today and d not in calc.dates and d not in known
    ]
    if calc.amounts is not None:
        wrong += [
            format_tl(a)
            for a, _, _ in amounts_in(text)
            if a not in calc.amounts and a not in known_amounts
        ]
    return list(dict.fromkeys(wrong))


def mismatch_feedback(wrong: Sequence[str], calc: CaseCalc) -> str:
    if calc.amounts is not None:
        return (
            f"cevapta hesap motorununkinden farklı TL tutarı yazılmıştır: {', '.join(wrong)}. "
            f"Hesap motorunun sonucu: {calc.told}. Bu tutarları aynen kullan, kendin hesap "
            "yapma."
        )
    computed = []
    for a in calc.calculation.alternatives:
        if a.missing_days is not None:
            computed.append(f"«{a.label}» için eksik prim günü {tr_number(a.missing_days)}")
        if a.earliest is not None:
            computed.append(f"«{a.label}» için en erken tarih {tr_date(a.earliest)}")
    told = "; ".join(computed) if computed else "hesap yapılamamıştır, sayı yazılmaz"
    return (
        f"cevapta hesap motorununkinden farklı eksik gün veya tarih yazılmıştır: "
        f"{', '.join(wrong)}. Hesap motorunun sonucu: {told}. Bu değerleri aynen kullan, "
        "kendin hesap yapma."
    )
