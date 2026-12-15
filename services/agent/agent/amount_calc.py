"""The amount of ihbar and kıdem tazminatı in a concrete case (task 29b-3; md. 29: no arithmetic
by the model). A case (`olay`) of the template `kidem_ihbar` that asks for the amount (`tutar`)
is computed by `hukuk_calc` from the facts: the termination date, the length of service and the
monthly gross wage with the regular benefits. The answer states the engine's amounts as they are;
the gate refuses any other TL amount (`case_calc.wrong_numbers`).

Whether the right arises (the reason for termination) is the answer's legal reasoning, never the
engine's: the amounts are given on the condition that it does."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import NamedTuple

from hukuk_calc.ihbar import IhbarResult, ihbar_tazminati, notice_weeks
from hukuk_calc.kidem import KidemResult, kidem_tazminati
from hukuk_calc.money import amounts_in, format_tl, parse_number
from hukuk_calc.tenure import Tenure, tenure_between
from hukuk_calc.wage import dressed_wage

from agent.case_calc import CaseCalc, tr_date
from agent.llm_schemas import IntakeFact
from agent.topics import Topic, alias_form, dated_spans
from hukuk_models.chat import Calculation, CaseFacts

TOPIC = "kidem_ihbar"
WAGE_FACT = "ucret"
TENURE_FACT = "hizmet_suresi"
CEILING_UNVERIFIED = (
    "Kıdem tazminatı tavanı tek kaynaktan (hesap tablosu) alınmıştır; resmî genelge teyidi "
    "bekliyor."
)
TITLES = {"ihbar": "İhbar tazminatı", "kidem": "Kıdem tazminatı"}

# Which amount the question asks: by its words, in `alias_form`.
_KIND_WORDS = {
    "ihbar": re.compile(r"(?<!\w)(?:ihbar|bildirim\s+(?:süre|önel|tazminat))"),
    "kidem": re.compile(r"(?<!\w)kıdem"),
}


def asked_kinds(question: str) -> list[str]:
    """The amounts the question names ("ihbar", "kıdem"), in the order the engine lists them."""
    text = alias_form(question)
    return [k for k, p in _KIND_WORDS.items() if p.search(text)]


# A bare number in an answer to the wage question ("40000", "40.000,50").
_BARE = re.compile(r"(?<![\w.,])(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:,\d{1,2})?)(?![\w.,]\d)")
_NET = re.compile(r"(?<!\w)net(?!\w)")
# The word of a wage next to its amount in a question ("brüt 40.000 TL", "aylık ücreti 40.000 TL").
_WAGE_WORD = re.compile(r"(?<!\w)(?:brüt|ücret\w*|maaş\w*)")
# Words that make a nearby amount something other than the worker's wage ("asgari ücret 33.030
# TL", "ücretimi ödemediler, 50.000 TL alacağım var"): the amount is then not read as the wage,
# the wage stays unknown and is asked (the safe direction).
_NOT_THE_WAGE = re.compile(
    r"(?<!\w)(?:asgari|prim\w*|ikramiye\w*|alacak\w*|alacağ\w*|öde(?:me|nme)\w*)"
)
# A benefit written per day, week or year, or net: not a monthly amount to add.
_NOT_MONTHLY = re.compile(r"(?<!\w)(?:günlük|haftalık|yıllık|yılda|günde|öğün\w*|net)(?!\w)")


class WageAnswer(NamedTuple):
    base: Decimal
    benefits: tuple[Decimal, ...]
    # An amount besides the wage is not written as a monthly one (or the wage is net).
    unclear_benefits: bool
    net: bool


def parse_wage(text: str) -> WageAnswer | None:
    """The monthly gross wage and the monthly benefits an answer writes: the first amount is the
    wage, the others the regular benefits ("40.000 TL, yemek 2.000 TL"). None: no amount."""
    found = [a for a, _, _ in amounts_in(text)] or [
        parse_number(m[1]) for m in _BARE.finditer(text)
    ]
    if not found or found[0] <= 0:
        return None
    folded = alias_form(text)
    others = tuple(a for a in found[1:] if a > 0)
    return WageAnswer(
        found[0],
        others,
        bool(others) and _NOT_MONTHLY.search(folded) is not None,
        _NET.search(folded) is not None,
    )


def stated_wage(question: str) -> Decimal | None:
    """The one gross monthly wage the question writes ("brüt 40.000 TL maaşla"): an amount with a
    wage word next to it, no "net" and no word that makes it another amount (`_NOT_THE_WAGE`);
    none when it writes several different amounts."""
    folded = alias_form(question)
    found = set()
    for a, start, end in amounts_in(question):
        near = folded[max(0, start - 25) : end + 25]
        if _WAGE_WORD.search(near) and not _NET.search(near) and not _NOT_THE_WAGE.search(near):
            found.add(a)
    return found.pop() if len(found) == 1 else None


def wage_pick(topic: Topic, facts: CaseFacts, question: str) -> IntakeFact | None:
    """The wage fact as an intake fact when the question writes the wage in code-readable form:
    it is then never asked (task 29b-3)."""
    fact = next((f for f in facts.facts if f.key == WAGE_FACT), None)
    if topic.id != TOPIC or fact is None or fact.status != "unknown":
        return None
    wage = stated_wage(question)
    if wage is None:
        return None
    return IntakeFact(key=WAGE_FACT, value=format_tl(wage), option=None, status="known")


_YEARS = re.compile(r"(?<![\w.,])(\d+)(?:[.,]5)?\s*yıl")
_HALF = re.compile(r"(?<![\w.,])\d+[.,]5\s*yıl")
_MONTHS = re.compile(r"(?<![\w.,])(\d+)\s*ay(?!\w*\s*(?:önce|sonra))")
_DAYS = re.compile(r"(?<![\w.,])(\d+)\s*gün")


# Words near a date in a free question that say it is the day the service began ...
_START_CUE = re.compile(
    r"(?<!\w)(?:başla|girdi|giriş|girdim|işe alın|işe alı|itibaren|beri|göreve)"
    r"|(?<!\w)\w+(?:dan|den|tan|ten) beri"
)
# ... and words that say it is another event of the case (a notice, a warning, a payment, a report,
# a leave), which a start date is not.
_OTHER_EVENT = re.compile(
    r"(?<!\w)(?:ihbar|bildirim|bildir|uyarı|ihtar|tebliğ|ödeme|ödedi|ödendi|rapor|izin)"
)
_NEXT_DATE_IN = re.compile(r"\d{1,2}\s*[./-]\s*\d{1,2}\s*[./-]\s*\d{4}|\d{4}-\d{1,2}-\d{1,2}")


def _near(folded: str, start: int, stop: int) -> str:
    """The words around a date: up to 45 characters after it (not past the next date) and 25
    before it."""
    after = folded[stop : stop + 45]
    if (nxt := _NEXT_DATE_IN.search(after)) is not None:
        after = after[: nxt.start()]
    return f"{folded[max(0, start - 25) : start]} {after}"


def _is_the_start(folded: str, spans: list[tuple[date, int, int]], start: date, end: date) -> bool:
    """A free question's second date is the start of the service only when the text says so: a
    beginning word next to it, or it is written before the termination date and no word next to
    it names another event. "çıkardım 15.09.2026, ihbarı 01.08.2026'da verdim" has a second date
    that is the notice, not the hire; reading it as the start would print a wrong length with a
    TL amount, where asking costs one question (md. 25, the safe side)."""
    own = [(a, b) for d, a, b in spans if d == start]
    for a, b in own:
        near = _near(folded, a, b)
        if _START_CUE.search(near):
            return True
    first_end = min((a for d, a, _ in spans if d == end), default=0)
    return any(a < first_end and not _OTHER_EVENT.search(_near(folded, a, b)) for a, b in own)


def _start_date(dates: set[date], end: date) -> date | None:
    """The start of the service among the dates a text writes, none when it is not certain.
    A lone date is the start. Two or more: the case's own `end` (the termination date, from the
    intake) must be one of them and exactly one other date must remain, before it (a later one is
    a contradiction, not a start). Any other shape (the latest date is not the termination date,
    three unrelated dates, a start after the termination) is ambiguous or contradictory: None, so
    the length is asked, not guessed."""
    if len(dates) == 1:
        (only,) = dates
        return only if only <= end else None
    others = dates - {end}
    if end in dates and len(others) == 1:
        (start,) = others
        return start if start < end else None
    return None


def parse_tenure(text: str, end: date, *, free_text: bool = False) -> tuple[Tenure | None, bool]:
    """The length of service `text` writes ("3 yıl", "5 yıl 3 ay", "15.03.2018'den beri") up to
    `end`, and whether it is given as a whole number of years ("3 yıl": exactly 3). A lone date is
    the start of the service; a start and the termination date together give the length between
    them (`_start_date`). `free_text`: `text` is the user's whole question, not the value of the
    service-length fact, so a second date must also read as a start (`_is_the_start`); a fact
    value is a short answer to "how long did they work", so its two dates are the span.
    None: nothing readable, or contradictory."""
    folded = alias_form(text)
    spans = dated_spans(text)
    dated = folded
    for _, start, stop in reversed(spans):
        folded = folded[:start] + " " + folded[stop:]
    years = {int(m[1]) for m in _YEARS.finditer(folded)}
    months = {int(m[1]) for m in _MONTHS.finditer(folded)}
    day_counts = {int(m[1]) for m in _DAYS.finditer(folded)}
    if not (years or months or day_counts):
        dates = {d for d, _, _ in spans}
        began = _start_date(dates, end)
        if began is not None and free_text and len(dates) > 1:
            if not _is_the_start(dated, spans, began, end):
                began = None
        return (tenure_between(began, end), False) if began is not None else (None, False)
    if spans or len(years) > 1 or len(months) > 1 or len(day_counts) > 1:
        return None, False
    half = _HALF.search(folded) is not None
    total_months = (months.pop() if months else 0) + (6 if half else 0)
    whole = not (total_months or day_counts)
    return Tenure(
        (years.pop() if years else 0) + total_months // 12,
        total_months % 12,
        day_counts.pop() if day_counts else 0,
    ), whole


@dataclass(frozen=True)
class AmountInputs:
    end: date | None
    tenure: Tenure | None
    tenure_whole_years: bool
    wage: WageAnswer | None
    wage_given: bool


def _fact(facts: CaseFacts, key: str) -> str | None:
    return next((f.value for f in facts.facts if f.key == key and f.status == "known"), None)


def amount_inputs(question: str, facts: CaseFacts) -> AmountInputs:
    """What the case gives: the facts first, the question where a fact is not recorded."""
    end = facts.event_date
    written = _fact(facts, TENURE_FACT)
    tenure, whole = (None, False)
    if end is not None:
        tenure, whole = parse_tenure(written, end) if written else (None, False)
        if tenure is None and not written:
            tenure, whole = parse_tenure(question, end, free_text=True)
    stated = _fact(facts, WAGE_FACT)
    wage = parse_wage(stated) if stated else None
    if wage is None and stated is None and (from_question := stated_wage(question)) is not None:
        wage = WageAnswer(from_question, (), False, False)
    return AmountInputs(end, tenure, whole, wage, stated is not None or wage is not None)


def asks_amount(
    *, topic: Topic, question: str, question_type: str, asked_aspects: Sequence[str]
) -> bool:
    """The question is one `amount_calculation` answers: a case of the template that asks the
    amount of ihbar or kıdem tazminatı."""
    return (
        topic.id == TOPIC
        and question_type == "olay"
        and "tutar" in asked_aspects
        and bool(asked_kinds(question))
    )


def amount_calculation(
    *,
    topic: Topic,
    question: str,
    facts: CaseFacts,
    question_type: str,
    asked_aspects: Sequence[str],
) -> CaseCalc | None:
    """The computation of an amount question; None for any other question."""
    if not asks_amount(
        topic=topic, question=question, question_type=question_type, asked_aspects=asked_aspects
    ):
        return None
    kinds = asked_kinds(question)
    inp = amount_inputs(question, facts)
    needs: list[str] = []
    if inp.wage is None or inp.wage.net:
        needs.append("Aylık brüt ücret" + (" (net verilmiş)" if inp.wage else ""))
    if inp.end is None:
        needs.append("Fesih tarihi")
    if inp.tenure is None:
        needs.append("Çalışma süresi (işe giriş tarihi veya süre)")
    inputs: list[str] = []
    if inp.end is not None:
        inputs.append(f"Fesih tarihi: {tr_date(inp.end)}")
    if inp.tenure is not None:
        inputs.append(f"Çalışma süresi: {inp.tenure.text()}")
    if needs or inp.wage is None or inp.end is None or inp.tenure is None:
        return _not_computed(kinds, inputs, needs, inp)
    wage = inp.wage
    benefits = () if wage.unclear_benefits else wage.benefits
    dressed = dressed_wage(wage.base, benefits)
    amounts: set[Decimal] = {wage.base, dressed, *benefits}
    inputs.append(f"Aylık brüt ücret: {format_tl(wage.base)}")
    if benefits:
        inputs.append(f"Düzenli aylık yardımlar: {', '.join(format_tl(b) for b in benefits)}")
    inputs.append(f"Giydirilmiş aylık brüt ücret: {format_tl(dressed)}")
    sentences: list[str] = []
    computed = False
    conditions = [
        "Tutarlar hakkın doğduğu kabulüyle hesaplanmıştır; hakkın doğup doğmadığı fesih nedenine "
        "göre ayrıca değerlendirilir."
    ]
    assumptions = [
        "Günlük ücret, aylık giydirilmiş brüt ücretin otuzda biri alınarak hesaplanmıştır.",
        f"Hesap {tr_date(inp.end)} fesih tarihindeki hükümlere göredir.",
    ]
    if inp.tenure_whole_years:
        assumptions.append(
            f"Çalışma süresi tam {inp.tenure.years} yıl olarak alınmıştır; bir gün fazlası "
            "bildirim süresini ve tutarları değiştirebilir."
        )
    if wage.unclear_benefits:
        conditions.append(
            "Ücret dışı yardımlar aylık tutar olarak anlaşılamadığından giydirilmiş ücrete "
            "eklenmemiştir; düzenli aylık yardım varsa tutarlar artar."
        )
    elif not benefits:
        assumptions.append(
            "Ücret dışı düzenli yardım bulunmadığı varsayılmıştır; varsa giydirilmiş ücrete "
            "eklenir ve tutarlar artar."
        )
    else:
        assumptions.append(
            "Verilen yardımlar aylık ve düzenli kabul edilip giydirilmiş ücrete eklenmiştir."
        )
    if "ihbar" in kinds:
        r = ihbar_tazminati(dressed, inp.tenure, inp.end)
        sentences.append(_ihbar_sentence(r, amounts))
        computed = True
        conditions += list(r.notes)
    if "kidem" in kinds:
        k = kidem_tazminati(dressed, inp.tenure, inp.end)
        sentences.append(_kidem_sentence(k, amounts))
        conditions += list(k.notes)
        if k.ceiling is not None and not k.ceiling_verified:
            assumptions.append(CEILING_UNVERIFIED)
        if k.reaches_one_year:
            computed = True
            assumptions.append(
                "Kıdem tazminatında artan ay 1/12, artan gün 1/365 oranında hesaplanmıştır."
            )
    calculation = Calculation(
        title=_title(kinds),
        inputs=inputs,
        summary=" ".join(sentences),
        assumptions=assumptions,
        conditions=list(dict.fromkeys(conditions)),
    )
    return CaseCalc(
        calculation,
        computed=computed,
        dates={inp.end},
        amounts=frozenset(amounts),
        amount_kinds=tuple(kinds),
        prompt=_prompt(calculation),
        told=calculation.summary or "",
    )


def _title(kinds: Sequence[str]) -> str:
    return ("İhbar ve kıdem tazminatı" if len(kinds) > 1 else TITLES[kinds[0]]) + " tutarı"


def _ihbar_sentence(r: IhbarResult, amounts: set[Decimal]) -> str:
    amounts |= {r.gross, r.daily_wage} | ({r.damga_vergisi} if r.damga_vergisi else set())
    text = (
        f"İhbar tazminatı (brüt): {format_tl(r.gross)} (bildirim süresi {r.weeks} hafta = "
        f"{r.notice_days} gün; günlük giydirilmiş ücret {format_tl(r.daily_wage)})"
    )
    if r.damga_vergisi is not None:
        text += f"; damga vergisi kesintisi {format_tl(r.damga_vergisi)}"
    return text + "."


def _kidem_sentence(k: KidemResult, amounts: set[Decimal]) -> str:
    if not k.reaches_one_year:
        return "Kıdem tazminatı: bir yıldan az hizmette hesaplanmaz."
    if k.gross is None or k.uncapped_gross is None:
        assert k.uncapped_gross is not None
        amounts.add(k.uncapped_gross)
        return (
            f"Kıdem tazminatı (brüt, tavan uygulanmamış üst sınır): {format_tl(k.uncapped_gross)}; "
            "tavan doğrulanamadığından tavanlı tutar hesaplanmamıştır."
        )
    amounts |= {k.gross, k.base_wage or k.gross}
    if k.ceiling is not None:
        amounts.add(k.ceiling)
    text = f"Kıdem tazminatı (brüt): {format_tl(k.gross)}"
    if k.capped and k.ceiling is not None:
        text += f" (tavan {format_tl(k.ceiling)} uygulanmıştır)"
    if k.damga_vergisi is not None and k.net is not None:
        amounts |= {k.damga_vergisi, k.net}
        text += (
            f"; damga vergisi kesintisi {format_tl(k.damga_vergisi)}, "
            f"damga vergisi sonrası net {format_tl(k.net)}"
        )
    return text + "."


def _not_computed(
    kinds: Sequence[str], inputs: list[str], needs: list[str], inp: AmountInputs
) -> CaseCalc:
    """The amounts are not computed: a fact is missing. The notice period alone is the engine's
    when the length of service is known."""
    weeks = notice_weeks(inp.tenure) if inp.tenure is not None and "ihbar" in kinds else None
    calculation = Calculation(title=_title(kinds), needs=needs, inputs=inputs)
    block = (
        "Hesap motoru: TL tutarı hesaplanmamıştır; eksik olgu: "
        + ", ".join(needs)
        + ". Cevapta TL tutarı yazma; formülü (giydirilmiş günlük ücret × bildirim süresi) ve "
        "tutarın hangi olguya bağlı olduğunu yaz."
    )
    if weeks is not None:
        block += (
            f" Bildirim süresi hesap motoruna göre {weeks} hafta ({weeks * 7} gün); aynen kullan."
        )
    return CaseCalc(
        calculation,
        computed=False,
        dates={inp.end} if inp.end else set(),
        amounts=frozenset(),
        amount_kinds=tuple(kinds),
        prompt=block,
        told="hesap yapılamamıştır, TL tutarı yazılmaz",
    )


def _prompt(c: Calculation) -> str:
    lines = [
        "Hesap motorunun sonucu (kodla hesaplanmıştır; bu tutarları aynen kullan, kendin hesap "
        "yapma, başka TL tutarı yazma; tutarı bu biçimde yaz):",
        *(f"- Girdi: {i}" for i in c.inputs),
        f"- Sonuç: {c.summary}",
        *(f"- Varsayım: {a}" for a in c.assumptions),
        *(f"- Koşul: {k}" for k in c.conditions),
        "Cevapta tutarları ve varsayımları bu değerlerle yaz; hakkın doğup doğmadığını hukuki "
        'muhakemenle belirle, doğmuyorsa tutarı "hak doğarsa" koşuluyla yaz.',
    ]
    return "\n".join(lines)
