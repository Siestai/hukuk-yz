"""The amount of ihbar and kıdem tazminatı in a case (task 29b-3): from the facts and the question,
by `hukuk_calc` (md. 29), never the model's arithmetic."""

from datetime import date
from decimal import Decimal

import pytest
from hukuk_calc.tenure import Tenure

from agent.amount_calc import (
    CEILING_UNVERIFIED,
    amount_calculation,
    amount_inputs,
    asked_kinds,
    parse_tenure,
    parse_wage,
    stated_wage,
    wage_pick,
)
from agent.case_calc import prompt_block
from agent.facts import build_facts
from agent.llm_schemas import IntakeOutput
from agent.topics import get_topic
from hukuk_models.chat import CaseFacts, Fact

TOPIC = get_topic("kidem_ihbar")
# IB-007: the case question; the wage is the one thing it does not say.
QUESTION = "3 yıl çalışan işçiyi 10.10.2026'da bildirimsiz çıkardım, ihbar tazminatı ne kadar"


def _facts(*given: tuple[str, str], event: date | None = date(2026, 10, 10)) -> CaseFacts:
    known = {key: value for key, value in given}
    facts = [
        Fact(key=f.key, label=f.label, value=known[f.key], status="known")
        if f.key in known
        else Fact(key=f.key, label=f.label, status="unknown")
        for f in TOPIC.facts
    ]
    return CaseFacts(title="t", facts=facts, event_date=event)


IB_007 = (("fesih_tarihi", "10.10.2026"), ("hizmet_suresi", "3 yıl"))


def _calc(question: str, facts: CaseFacts, aspects: tuple[str, ...] = ("tutar",)):  # type: ignore[no-untyped-def]
    return amount_calculation(
        topic=TOPIC,
        question=question,
        facts=facts,
        question_type="olay",
        asked_aspects=aspects,
    )


def test_ib_007_with_the_wage_gives_the_engines_amounts() -> None:
    # 40.000 / 30 x 42 days = 56.000,00; damga 56.000 x 0,00759 = 425,04.
    calc = _calc(QUESTION, _facts(*IB_007, ("ucret", "40.000 TL")))

    assert calc is not None and calc.computed
    c = calc.calculation
    assert c.title == "İhbar tazminatı tutarı"
    assert c.summary is not None
    assert "56.000,00 TL" in c.summary and "6 hafta" in c.summary and "425,04 TL" in c.summary
    assert "Çalışma süresi: 3 yıl" in c.inputs
    assert any("tam 3 yıl" in a for a in c.assumptions)
    assert any("kümülatif" in k for k in c.conditions)
    assert Decimal("56000.00") in (calc.amounts or set())
    assert calc.trace() == {"computed": True, "amount_kinds": ["ihbar"], "not_computed": None}


def test_the_wage_asked_with_benefits_is_dressed_before_the_computation() -> None:
    calc = _calc(QUESTION, _facts(*IB_007, ("ucret", "40.000 TL, yemek 2.000 TL")))

    assert calc is not None
    assert "Giydirilmiş aylık brüt ücret: 42.000,00 TL" in calc.calculation.inputs
    assert "58.800,00 TL" in (calc.calculation.summary or "")  # 42.000 / 30 x 42


def test_without_the_wage_no_amount_is_computed_but_the_notice_period_is_the_engines() -> None:
    calc = _calc(QUESTION, _facts(*IB_007))

    assert calc is not None and not calc.computed
    assert calc.calculation.needs == ["Aylık brüt ücret"]
    assert calc.amounts == frozenset()
    block = prompt_block(calc)
    assert "TL tutarı yazma" in block and "6 hafta" in block
    assert calc.trace()["not_computed"] == "missing_fact"


def test_the_wage_in_the_question_is_read_by_code() -> None:
    question = QUESTION.replace("bildirimsiz", "brüt 40.000 TL maaşla bildirimsiz")
    calc = _calc(question, _facts(*IB_007))

    assert calc is not None and calc.computed
    assert "56.000,00 TL" in (calc.calculation.summary or "")


def test_a_rule_question_about_the_conditions_is_not_computed() -> None:
    # SB-029 type: "kıdem alır mı" asks the conditions, not the amount; the wage is not asked.
    assert _calc("5 yıl çalışan işçi kıdem tazminatı alır mı", _facts(), ("kosul",)) is None
    assert _calc(QUESTION, _facts(*IB_007), ()) is None


def test_other_templates_and_bilgi_questions_are_not_computed() -> None:
    assert (
        amount_calculation(
            topic=get_topic("genel"),
            question=QUESTION,
            facts=_facts(),
            question_type="olay",
            asked_aspects=["tutar"],
        )
        is None
    )
    assert (
        amount_calculation(
            topic=TOPIC,
            question=QUESTION,
            facts=_facts(),
            question_type="bilgi",
            asked_aspects=["tutar"],
        )
        is None
    )


def test_kidem_above_the_ceiling_of_the_termination_date() -> None:
    question = (
        "5 yıl çalışan işçinin 1.3.2026'da işverence çıkarılması halinde kıdem tazminatı ne kadar"
    )
    facts = _facts(
        ("fesih_tarihi", "01.03.2026"),
        ("hizmet_suresi", "5 yıl"),
        ("ucret", "100.000 TL"),
        event=date(2026, 3, 1),
    )
    calc = _calc(question, facts)

    assert calc is not None and calc.computed
    summary = calc.calculation.summary or ""
    assert "324.743,85 TL" in summary  # 64.948,77 x 5
    assert "tavan 64.948,77 TL uygulanmıştır" in summary
    assert "damga vergisi kesintisi 2.464,81 TL" in summary  # 2.464,8058
    assert Decimal("100000.00") in (calc.amounts or set())


def test_kidem_with_an_unverified_ceiling_period_gives_no_capped_amount() -> None:
    question = "3 yıl çalışan işçiyi 10.10.2026'da çıkardım, kıdem tazminatı ne kadar"
    calc = _calc(question, _facts(*IB_007, ("ucret", "40.000 TL")))

    assert calc is not None
    summary = calc.calculation.summary or ""
    assert "tavan uygulanmamış üst sınır): 120.000,00 TL" in summary
    assert "tavanlı tutar hesaplanmamıştır" in summary
    assert any(
        "tavanı doğrulanmış kaynaklarda bulunamadığından" in k for k in calc.calculation.conditions
    )
    assert Decimal("120000.00") in (calc.amounts or set())


def test_both_amounts_when_the_question_names_both() -> None:
    question = "3 yıl çalışan işçiyi 1.3.2026'da çıkardım, ihbar ve kıdem tazminatı ne kadar"
    facts = _facts(
        ("fesih_tarihi", "01.03.2026"),
        ("hizmet_suresi", "3 yıl"),
        ("ucret", "40.000 TL"),
        event=date(2026, 3, 1),
    )
    calc = _calc(question, facts)

    assert calc is not None
    assert calc.calculation.title == "İhbar ve kıdem tazminatı tutarı"
    assert calc.amount_kinds == ("ihbar", "kidem")
    summary = calc.calculation.summary or ""
    assert "İhbar tazminatı (brüt): 56.000,00 TL" in summary
    assert "Kıdem tazminatı (brüt): 120.000,00 TL" in summary


def test_under_one_year_kidem_is_not_computed_but_the_notice_pay_is() -> None:
    question = "8 aylık işçiyi 1.3.2026'da çıkardım, ihbar ve kıdem tazminatı ne kadar"
    facts = _facts(
        ("fesih_tarihi", "01.03.2026"),
        ("hizmet_suresi", "8 ay"),
        ("ucret", "30.000 TL"),
        event=date(2026, 3, 1),
    )
    calc = _calc(question, facts)

    assert calc is not None and calc.computed
    summary = calc.calculation.summary or ""
    assert "bir yıldan az hizmette hesaplanmaz" in summary
    assert "4 hafta" in summary  # 6 months to 1.5 years


def test_a_net_wage_is_not_computed_as_gross() -> None:
    calc = _calc(QUESTION, _facts(*IB_007, ("ucret", "net 30.000 TL")))

    assert calc is not None and not calc.computed
    assert calc.calculation.needs == ["Aylık brüt ücret (net verilmiş)"]


def test_benefits_not_written_monthly_are_left_out_and_said() -> None:
    calc = _calc(QUESTION, _facts(*IB_007, ("ucret", "40.000 TL, günlük yemek 150 TL")))

    assert calc is not None and calc.computed
    assert "Giydirilmiş aylık brüt ücret: 40.000,00 TL" in calc.calculation.inputs
    assert any("aylık tutar olarak anlaşılamadığından" in k for k in calc.calculation.conditions)


def test_a_missing_termination_date_or_length_is_asked_for_not_guessed() -> None:
    calc = _calc(
        "işçiyi çıkardım ihbar tazminatı ne kadar", _facts(("ucret", "40.000 TL"), event=None)
    )

    assert calc is not None and not calc.computed
    assert calc.calculation.needs == ["Fesih tarihi", "Çalışma süresi (işe giriş tarihi veya süre)"]


def test_the_trace_holds_no_value_of_the_case() -> None:
    calc = _calc(QUESTION, _facts(*IB_007, ("ucret", "40.000 TL")))

    assert calc is not None
    assert "56" not in str(calc.trace()) and "40" not in str(calc.trace())


@pytest.mark.parametrize(
    ("text", "kinds"),
    [
        ("ihbar tazminatı ne kadar", ["ihbar"]),
        ("bildirim süresi ve tazminatı", ["ihbar"]),
        ("bildirimsiz çıkarılan işçinin kıdem tazminatı", ["kidem"]),
        ("Kıdem tazminatı tutarı", ["kidem"]),
        ("kıdem ve ihbar tazminatı", ["ihbar", "kidem"]),
        ("yıllık izin ücreti ne kadar", []),
    ],
)
def test_asked_kinds(text: str, kinds: list[str]) -> None:
    assert asked_kinds(text) == kinds


def test_parse_wage() -> None:
    wage = parse_wage("40.000 TL, yemek 2.000 TL, yol 1.500 TL")
    assert wage is not None
    assert (wage.base, wage.benefits) == (Decimal(40000), (Decimal(2000), Decimal(1500)))
    assert not wage.unclear_benefits and not wage.net
    bare = parse_wage("40000")
    assert bare is not None and bare.base == Decimal(40000) and bare.benefits == ()
    assert parse_wage("bilmiyorum") is None


def test_stated_wage_needs_a_wage_word_and_one_amount() -> None:
    assert stated_wage("brüt 40.000 TL maaşla çalışan") == Decimal(40000)
    assert stated_wage("aylık ücreti 40.000 TL olan işçi") == Decimal(40000)
    assert stated_wage("net 30.000 TL maaşlı işçi") is None
    assert stated_wage("40.000 TL tazminat ödedim") is None
    assert stated_wage("brüt 40.000 TL, sonra brüt 50.000 TL maaşla") is None
    assert stated_wage("brüt maaşım 40.000 TL") == Decimal(40000)


@pytest.mark.parametrize(
    "question",
    [
        "asgari ücret 33.030 TL iken çıkarıldım, ihbar tazminatı ne kadar",
        "ücretimi ödemediler, 50.000 TL alacağım var",
        "maaşımdan 5.000 TL prim kesildi",
        "ücret dışında 10.000 TL ikramiye aldım",
        "ücret alacağım 20.000 TL",
    ],
)
def test_an_amount_that_is_not_the_workers_wage_is_not_read_as_it(question: str) -> None:
    assert stated_wage(question) is None
    question += " 3 yıl çalıştım, ihbar tazminatı ne kadar"
    # The wage stays unknown: the engine computes nothing and the wage is asked.
    calc = _calc(question, _facts(*IB_007))
    assert calc is not None and not calc.computed
    assert calc.calculation.needs == ["Aylık brüt ücret"]
    fact = next(f for f in _facts(*IB_007).facts if f.key == "ucret")
    assert wage_pick(TOPIC, CaseFacts(title="t", facts=[fact]), question) is None


def test_wage_pick_only_for_an_unknown_wage_of_the_template() -> None:
    pick = wage_pick(TOPIC, _facts(), "brüt 40.000 TL maaşla çalışan işçi")
    assert pick is not None and pick.key == "ucret" and pick.value == "40.000,00 TL"
    assert wage_pick(TOPIC, _facts(("ucret", "30.000 TL")), "brüt 40.000 TL maaşla") is None
    assert wage_pick(get_topic("genel"), _facts(), "brüt 40.000 TL maaşla") is None


@pytest.mark.parametrize(
    ("text", "tenure", "whole"),
    [
        ("3 yıl", Tenure(3), True),
        ("5 yıl 3 ay", Tenure(5, 3), False),
        ("2 yıl 4 ay 10 gün", Tenure(2, 4, 10), False),
        ("1,5 yıl", Tenure(1, 6), False),
        ("8 ay", Tenure(0, 8), False),
        ("15.03.2018 tarihinden beri", Tenure(8, 6, 25), False),
        ("3 yıl ve 5 yıl", None, False),
        ("biraz", None, False),
    ],
)
def test_parse_tenure(text: str, tenure: Tenure | None, whole: bool) -> None:
    assert parse_tenure(text, date(2026, 10, 10)) == (tenure, whole)


def test_an_unverified_ceiling_is_named_in_the_assumptions_of_a_kidem_amount() -> None:
    question = "5 yıl çalıştım, 10.10.2026'da çıkarıldım, brüt 40.000 TL, kıdem tazminatı ne kadar"
    # The termination date is in 2026/1: a ceiling the table has, still unverified.
    calc = _calc(
        question,
        _facts(("fesih_tarihi", "01.03.2026"), ("hizmet_suresi", "5 yıl"), event=date(2026, 3, 1)),
    )

    assert calc is not None and calc.computed
    assert CEILING_UNVERIFIED in calc.calculation.assumptions
    # An ihbar-only amount rests on no ceiling.
    ihbar = _calc(QUESTION, _facts(*IB_007, ("ucret", "40.000 TL")))
    assert ihbar is not None and CEILING_UNVERIFIED not in ihbar.calculation.assumptions
    # No ceiling for the date: no ceiling is stated, so nothing to flag.
    unknown = _calc(
        question,
        _facts(("fesih_tarihi", "10.10.2026"), ("hizmet_suresi", "5 yıl")),
    )
    assert unknown is not None and CEILING_UNVERIFIED not in unknown.calculation.assumptions


FOUND_Q = (
    "01.03.2020 tarihinde işe başlayan, 15.09.2026'da işten çıkardığım işçinin kıdem tazminatı "
    "ne kadar?"
)
END = date(2026, 9, 15)


def test_start_and_termination_dates_in_the_question_give_the_length_and_the_amount() -> None:
    facts = _facts(("ucret", "40000"), event=END)
    inp = amount_inputs(FOUND_Q, facts)
    assert inp.end == END and inp.tenure == Tenure(6, 6, 14) and not inp.tenure_whole_years

    calc = _calc(FOUND_Q, facts)

    assert calc is not None and calc.computed
    assert calc.calculation.summary is not None and "TL" in calc.calculation.summary
    assert "Çalışma süresi: 6 yıl 6 ay 14 gün" in calc.calculation.inputs
    assert not calc.calculation.needs


def test_the_ihbar_question_with_the_same_two_dates_is_computed_too() -> None:
    q = FOUND_Q.replace("kıdem", "ihbar")
    calc = _calc(q, _facts(("ucret", "40000"), event=END))

    assert calc is not None and calc.computed
    assert calc.calculation.summary is not None and "8 hafta" in calc.calculation.summary


@pytest.mark.parametrize(
    "text",
    [
        "2020-03-01'de girdi, 2026-09-15'te çıktı",
        "1 Mart 2020 ile 15 Eylül 2026 arasında çalıştı",
        "01/03/2020 başlangıç, 15/09/2026 fesih",
        "01.03.2020 - 15.09.2026",
        "01.03.2020'den 15.09.2026'ya kadar",
        "15.09.2026 tarihinde ayrıldı, işe girişi 01.03.2020",
    ],
)
def test_two_dates_in_any_written_form_are_start_and_end(text: str) -> None:
    assert parse_tenure(text, END) == (Tenure(6, 6, 14), False)
    facts = _facts(("hizmet_suresi", text), ("ucret", "40000"), event=END)
    assert amount_inputs("kıdem tazminatı ne kadar", facts).tenure == Tenure(6, 6, 14)


@pytest.mark.parametrize(
    "text",
    [
        "15.09.2026 - 01.03.2020 ve 01.03.2027",  # three dates: which is the start?
        "01.03.2027 - 15.09.2026",  # start after the termination
        "15.09.2026 - 01.03.2027",  # start after the termination, the other order
        "01.03.2020 - 15.08.2026",  # the latest date is not the termination date
        "01.03.2020, 05.06.2023, 15.09.2026",  # three dates: which is the start?
        "3 yıl, 01.03.2020 - 15.09.2026",  # a length word and dates: contradiction is not guessed
    ],
)
def test_ambiguous_or_contradictory_dates_give_no_length(text: str) -> None:
    assert parse_tenure(text, END) == (None, False)


def test_unreadable_length_is_asked_not_computed() -> None:
    q = "01.03.2027 tarihinde başlayan işçiyi 15.09.2026'da çıkardım, kıdem tazminatı ne kadar?"
    calc = _calc(q, _facts(("ucret", "40000"), event=END))

    assert calc is not None and not calc.computed
    assert any("Çalışma süresi" in n for n in calc.calculation.needs)


def test_the_found_question_gives_the_termination_date_and_the_amount_end_to_end() -> None:
    out = IntakeOutput(topic="kidem_ihbar", title="Kıdem", event_date=END, facts=[])
    built = build_facts(TOPIC, out, None, question=FOUND_Q, today=date(2026, 10, 28))
    assert built.event_date == END
    facts = built.model_copy(
        update={
            "facts": [
                Fact(key=f.key, label=f.label, value="40000", status="known")
                if f.key == "ucret"
                else f
                for f in built.facts
            ]
        }
    )

    inp = amount_inputs(FOUND_Q, facts)
    calc = _calc(FOUND_Q, facts)

    assert inp.end == END and inp.tenure == Tenure(6, 6, 14)
    assert calc is not None and calc.computed
    assert calc.calculation.summary is not None and "TL" in calc.calculation.summary


@pytest.mark.parametrize(
    "question",
    [
        "15.09.2026'da çıkardım, ihbarı 01.08.2026'da verdim, kıdem ne kadar?",
        "01.08.2026'da ihbar bildirimi yaptım, 15.09.2026'da çıkardım, kıdemi?",
        "15.09.2026'da çıkardım, uyarıyı 01.03.2020'de yaptım, kıdem ne kadar?",
    ],
)
def test_an_unrelated_second_date_in_the_question_is_not_the_start(question: str) -> None:
    assert parse_tenure(question, END, free_text=True) == (None, False)
    calc = _calc(question, _facts(("ucret", "40000"), event=END))
    assert calc is not None and not calc.computed
    assert any("Çalışma süresi" in n for n in calc.calculation.needs)


@pytest.mark.parametrize(
    "question",
    [
        "2019-05-10'dan beri çalışan işçiyi 2026-09-15'te çıkardım",
        "01/03/2020'de işe girdi, 15/09/2026'da çıkarıldı",
        "15.09.2026'da çıkardım, işçi 01.03.2020'den itibaren çalışıyordu",
        "01.03.2020 - 15.09.2026 arası çalıştı",  # no cue, written before the end, no other event
    ],
)
def test_a_start_with_a_cue_or_before_the_end_is_the_start(question: str) -> None:
    tenure, whole = parse_tenure(question, END, free_text=True)
    assert tenure is not None and not whole and tenure.years >= 6


@pytest.mark.parametrize(
    "text",
    [
        "01.03.2020 tarihinde işe başladı, 15.08.2026'da çıkarıldı",
        "01.03.2020 - 15.08.2026",
    ],
)
def test_two_dates_without_the_termination_date_among_them_give_no_length(text: str) -> None:
    # `end` is the intake's termination date: a text whose dates do not include it contradicts it.
    assert parse_tenure(text, END) == (None, False)
    assert parse_tenure(text, END, free_text=True) == (None, False)
