"""The computation in a concrete case (task 154c): thresholds from verified quotes, alternatives,
missing days and the earliest date, in pure code (md. 29)."""

from datetime import date

import pytest

from agent.case_calc import (
    GROUP_CONFLICT,
    GROUP_SOURCES,
    NO_THRESHOLD,
    NOT_IN_QUOTE,
    UNGROUPED,
    UNIT_MISMATCH,
    Alternative,
    CaseInputs,
    RowThreshold,
    add_years,
    alternatives,
    case_calculation,
    case_inputs,
    compute,
    date_after_days,
    prompt_block,
    quote_numbers,
    stated_days,
    threshold_problem,
    words_value,
    wrong_numbers,
)
from agent.llm_schemas import RowDraft, ThresholdDraft
from hukuk_models.chat import CaseFacts, Fact

TODAY = date(2026, 10, 28)
QF_005 = (
    "1.2.2006'da işe başladım, bugüne kadar 5800 gün primim var. Emeklilik nedeniyle kıdem "
    "tazminatı alarak en erken ne zaman ayrılabilirim?"
)
SEVEN_THOUSAND = Alternative("5510 m.Geçici 9", (("prim_gunu", 7000),))
TWENTY_FIVE = Alternative("5510 m.Geçici 9", (("sigortalilik_yili", 25), ("prim_gunu", 4500)))
NO_FACTS = CaseFacts(title="t", facts=[])


def t(kind: str, value: int, group: str | None = None, source: str = "s1") -> RowThreshold:
    return RowThreshold(kind, value, group, source, "5510 m.Geçici 9")  # type: ignore[arg-type]


# Numbers in the quote


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("onbeş", 15),
        ("on beş", 15),
        ("yedi bin", 7000),
        ("yedibin", 7000),
        ("üçbinaltıyüz", 3600),
        ("dört bin beş yüz", 4500),
        ("altmış", 60),
        ("bir", 1),
        ("yüz", 100),
    ],
)
def test_number_words_are_read(text: str, value: int) -> None:
    assert words_value(text) == value


def test_a_word_that_is_no_number_is_none() -> None:
    assert words_value("birinci") is None


def test_the_numbers_of_a_quote_come_with_their_unit() -> None:
    quote = (
        "kadın ise 58, erkek ise 60 yaşını doldurmak ve 25 yıldan beri sigortalı bulunmak ve en "
        "az 4500 gün malullük, yaşlılık ve ölüm sigortaları primi; onbeş yıldan beri; 7.000 gün"
    )

    assert quote_numbers(quote) == {
        (60, "yaş"),
        (25, "yıl"),
        (4500, "gün"),
        (15, "yıl"),
        (7000, "gün"),
    }


def test_a_date_or_an_article_number_is_no_threshold() -> None:
    assert quote_numbers("8/9/1999 tarihinden 30/4/2008 tarihine kadar, 14 üncü madde") == set()


def test_a_threshold_stays_only_if_the_quote_writes_it_with_its_unit() -> None:
    quote = "7000 gün malullük, yaşlılık ve ölüm sigortaları primi ödemiş olmak"

    ok = ThresholdDraft(kind="prim_gunu", value=7000, unit="gün")
    other = ThresholdDraft(kind="prim_gunu", value=7200, unit="gün")
    wrong_unit = ThresholdDraft(kind="sigortalilik_yili", value=7000, unit="gün")
    as_years = ThresholdDraft(kind="sigortalilik_yili", value=7000, unit="yıl")

    assert threshold_problem(ok, quote) is None
    assert threshold_problem(other, quote) == NOT_IN_QUOTE
    assert threshold_problem(wrong_unit, quote) == UNIT_MISMATCH
    assert threshold_problem(as_years, quote) == NOT_IN_QUOTE


def test_a_threshold_in_words_is_kept() -> None:
    quote = "onbeş yıldan beri sigortalı olup 3600 gün malullük, yaşlılık ve ölüm sigortaları"

    assert (
        threshold_problem(ThresholdDraft(kind="sigortalilik_yili", value=15, unit="yıl"), quote)
        is None
    )


def test_a_row_draft_drops_a_malformed_threshold_without_failing() -> None:
    drafted = RowDraft.model_validate(
        {
            "source_id": "s1",
            "condition": "c",
            "condition_quote": "q q q",
            "result": "unknown",
            "thresholds": [
                {"kind": "prim_gunu", "value": 7000, "unit": "gün"},
                {"kind": "maas", "value": 1, "unit": "gün"},
                {"kind": "prim_gunu", "value": "7000", "unit": "gün"},
                "7000",
            ],
            "alternative": 1,
        }
    )

    assert [(x.kind, x.value) for x in drafted.thresholds] == [("prim_gunu", 7000)]
    assert drafted.alternative == "1"


# Alternatives


def test_groups_are_alternatives_and_rows_of_a_group_hold_together() -> None:
    found, dropped = alternatives(
        [
            (1, t("prim_gunu", 7000, "A")),
            (2, t("sigortalilik_yili", 25, "B")),
            (3, t("prim_gunu", 4500, "B")),
        ]
    )

    assert found == [SEVEN_THOUSAND, TWENTY_FIVE]
    assert dropped == {}


def test_one_row_with_no_group_is_its_own_alternative() -> None:
    found, _ = alternatives([(1, t("sigortalilik_yili", 25)), (1, t("prim_gunu", 4500))])

    assert found == [TWENTY_FIVE]


def test_several_rows_with_no_group_are_ambiguous_and_drop() -> None:
    found, dropped = alternatives([(1, t("prim_gunu", 7000)), (2, t("prim_gunu", 4500))])

    assert found == []
    assert dropped == {UNGROUPED: 2}


def test_a_group_across_two_sources_drops() -> None:
    found, dropped = alternatives(
        [(1, t("sigortalilik_yili", 25, "B")), (2, t("prim_gunu", 4500, "B", source="s2"))]
    )

    assert found == []
    assert dropped == {GROUP_SOURCES: 2}


def test_a_group_with_two_values_of_one_kind_drops() -> None:
    found, dropped = alternatives([(1, t("prim_gunu", 7000, "A")), (2, t("prim_gunu", 4500, "A"))])

    assert found == []
    assert dropped == {GROUP_CONFLICT: 2}


def test_the_same_alternative_twice_counts_once() -> None:
    found, _ = alternatives([(1, t("prim_gunu", 7000, "A")), (2, t("prim_gunu", 7000, "C"))])

    assert found == [SEVEN_THOUSAND]


# Dates


def test_days_are_months_of_thirty_days() -> None:
    assert date_after_days(TODAY, 0) == TODAY
    assert date_after_days(TODAY, 30) == date(2026, 11, 28)
    assert date_after_days(TODAY, 1200) == date(2030, 2, 28)
    # One month and 15 days.
    assert date_after_days(TODAY, 45) == date(2026, 12, 13)


def test_a_month_end_stays_in_its_month() -> None:
    assert date_after_days(date(2027, 1, 31), 30) == date(2027, 2, 28)
    assert date_after_days(date(2028, 1, 31), 30) == date(2028, 2, 29)


def test_years_from_a_leap_day() -> None:
    assert add_years(date(2004, 2, 29), 25) == date(2029, 2, 28)
    assert add_years(date(2004, 2, 29), 24) == date(2028, 2, 29)
    assert add_years(date(2006, 2, 1), 25) == date(2031, 2, 1)


# The computation


def test_qf_005_missing_days_and_the_earliest_date() -> None:
    calc = compute(
        [SEVEN_THOUSAND, TWENTY_FIVE],
        CaseInputs(start=date(2006, 2, 1), start_is_entry=True, days=5800),
        TODAY,
    )

    assert calc is not None and calc.computed
    seven, twenty_five = calc.calculation.alternatives
    assert (seven.missing_days, seven.years_met_on, seven.earliest) == (
        1200,
        None,
        date(2030, 2, 28),
    )
    assert (twenty_five.missing_days, twenty_five.years_met_on, twenty_five.earliest) == (
        0,
        date(2031, 2, 1),
        date(2031, 2, 1),
    )
    assert calc.calculation.earliest == date(2030, 2, 28)
    assert seven.label == "7.000 gün prim"
    assert twenty_five.label == "25 yıl sigortalılık ve 4.500 gün prim"
    assert calc.calculation.summary == (
        "Koşulların en erken sağlandığı tarih 28.02.2030 (7.000 gün prim koşuluyla)."
    )
    assert any("30 gün prim" in a for a in calc.calculation.assumptions)
    assert any("işe giriş tarihi ilk sigortalılık" in a for a in calc.calculation.assumptions)
    assert "Bugüne kadarki prim günü: 5.800" in calc.calculation.inputs
    assert calc.days == {1200, 0}
    assert date(2030, 2, 28) in calc.dates and date(2031, 2, 1) in calc.dates


def test_a_condition_already_met_is_zero_and_today() -> None:
    calc = compute([SEVEN_THOUSAND], CaseInputs(days=7400), TODAY)

    assert calc is not None
    (alternative,) = calc.calculation.alternatives
    assert alternative.missing_days == 0
    assert alternative.earliest == TODAY
    assert calc.calculation.summary is not None
    assert calc.calculation.summary.startswith("Koşullar hesap tarihinde sağlanmaktadır")


def test_a_years_condition_met_in_the_past_counts_from_today() -> None:
    calc = compute([TWENTY_FIVE], CaseInputs(start=date(1995, 1, 1), days=4000), TODAY)

    assert calc is not None
    (alternative,) = calc.calculation.alternatives
    assert alternative.years_met_on == date(2020, 1, 1)
    assert alternative.missing_days == 500
    assert alternative.earliest == date_after_days(TODAY, 500)


def test_years_of_insurance_given_instead_of_a_start_date() -> None:
    calc = compute([TWENTY_FIVE], CaseInputs(days=5000, insured_years=20), TODAY)

    assert calc is not None
    assert calc.calculation.alternatives[0].years_met_on == date(2031, 10, 28)


def test_without_a_start_date_the_years_alternative_is_not_computed() -> None:
    calc = compute([SEVEN_THOUSAND, TWENTY_FIVE], CaseInputs(days=5800), TODAY)

    assert calc is not None
    seven, twenty_five = calc.calculation.alternatives
    assert seven.earliest == date(2030, 2, 28)
    assert twenty_five.missing_days == 0 and twenty_five.earliest is None
    # The other alternative might be earlier: no earliest date overall.
    assert calc.calculation.earliest is None
    assert calc.calculation.needs == ["İlk sigortalılık (işe giriş) tarihi"]


def test_an_age_or_a_service_year_is_a_condition_of_the_result() -> None:
    with_age = Alternative("5510 m.Geçici 9", (("prim_gunu", 7000), ("yas", 60)))
    service = Alternative("1475 m.14", (("hizmet_yili", 1),))

    calc = compute([with_age, service], CaseInputs(days=6000), TODAY)

    assert calc is not None
    (alternative,) = calc.calculation.alternatives
    assert alternative.open_conditions == ["60 yaş"]
    assert alternative.earliest == date_after_days(TODAY, 1000)
    assert calc.calculation.conditions == [
        "1 yıl hizmet koşulu (1475 m.14) hesaplanmamıştır; ayrıca sağlanmalıdır.",
        "60 yaş koşulu (5510 m.Geçici 9) hesaplanmamıştır; ayrıca sağlanmalıdır.",
    ]


def test_no_verified_threshold_computes_nothing_and_says_so() -> None:
    calc = compute([], CaseInputs(days=5800), TODAY)

    assert calc is not None and not calc.computed
    assert calc.calculation.needs == [NO_THRESHOLD]
    assert calc.calculation.alternatives == [] and calc.calculation.earliest is None
    assert calc.days == set()
    assert "sayı yazma" in prompt_block(calc)


def test_a_start_date_alone_and_no_threshold_is_no_calculation() -> None:
    assert compute([], CaseInputs(start=date(2020, 1, 1)), TODAY) is None


# The case's values


def test_the_question_gives_the_start_and_the_days() -> None:
    assert case_inputs(QF_005, NO_FACTS, TODAY) == CaseInputs(
        start=date(2006, 2, 1), start_is_entry=True, days=5800
    )


def test_the_recorded_facts_win() -> None:
    facts = CaseFacts(
        title="t",
        facts=[
            Fact(key="ilk_sigortalilik_tarihi", label="l", value="01.03.2006", status="known"),
            Fact(key="prim_gun_sayisi", label="l", value="5.900 gün", status="known"),
        ],
    )

    found = case_inputs(QF_005, facts, TODAY)

    assert (found.start, found.days, found.start_is_entry) == (date(2006, 3, 1), 5900, False)


@pytest.mark.parametrize(
    ("question", "start", "entry"),
    [
        ("İlk sigortalılık tarihim 3.4.2006, 6000 gün primim var.", date(2006, 4, 3), False),
        ("3.4.2006 tarihinde sigortalı oldum, 6000 gün primim var.", date(2006, 4, 3), False),
        ("İşe giriş tarihim 3.4.2006, prim günüm 6000.", date(2006, 4, 3), True),
        # Two starts: none.
        ("1.1.2005'te işe girdim, 3.4.2006'da yeniden başladım.", None, False),
        # A date that is no start, or in the future, is none.
        ("15.1.2027'de ayrılmak istiyorum.", None, False),
    ],
)
def test_the_start_date_of_a_question(question: str, start: date | None, entry: bool) -> None:
    found = case_inputs(question, NO_FACTS, TODAY)

    assert (found.start, found.start_is_entry) == (start, entry)


def test_the_years_of_insurance_of_a_question() -> None:
    assert case_inputs("20 yıldır sigortalıyım, 5000 gün primim var.", NO_FACTS, TODAY) == (
        CaseInputs(days=5000, insured_years=20)
    )


def test_two_day_counts_are_none() -> None:
    found = case_inputs("5800 gün primim var, eşimin 3000 gün primi var.", NO_FACTS, TODAY)

    assert found.days is None


def test_only_a_case_question_about_the_entitlement_or_its_time_is_computed() -> None:
    numbered = [(1, t("prim_gunu", 7000, "A"))]
    kwargs = {"question": QF_005, "facts": NO_FACTS, "thresholds": numbered, "today": TODAY}

    computed, _ = case_calculation(question_type="olay", asked_aspects=["sure"], **kwargs)  # type: ignore[arg-type]
    general, _ = case_calculation(question_type="bilgi", asked_aspects=["kosul"], **kwargs)  # type: ignore[arg-type]
    amount, _ = case_calculation(question_type="olay", asked_aspects=["tutar"], **kwargs)  # type: ignore[arg-type]

    assert computed is not None and computed.calculation.alternatives[0].missing_days == 1200
    assert general is None and amount is None


# What the answer may state


def test_stated_missing_days() -> None:
    assert stated_days("Eksik prim gün sayısı 1.200 gündür.") == {1200}
    assert stated_days("1200 gün daha prim ödenmelidir.") == {1200}
    assert stated_days("Kalan gün: 900.") == {900}
    assert stated_days("1.300 gün prim eksiği bulunmaktadır.") == {1300}
    # A threshold is no missing count.
    assert stated_days("7000 gün prim ödemiş olmak gerekir.") == set()
    assert stated_days("7000 gün koşulu için eksik prim günü 1.200 gündür.") == {1200}


def test_a_different_number_or_date_is_wrong() -> None:
    calc = compute(
        [SEVEN_THOUSAND, TWENTY_FIVE],
        CaseInputs(start=date(2006, 2, 1), days=5800),
        TODAY,
    )
    assert calc is not None
    known = {date(2006, 2, 1), date(2008, 4, 30)}

    assert (
        wrong_numbers("Eksik prim günü 1.200 gündür; en erken 28.02.2030.", calc, known, TODAY)
        == []
    )
    assert wrong_numbers("Eksik prim günü 1.300 gündür.", calc, known, TODAY) == ["1.300 gün"]
    assert wrong_numbers("En erken 01.03.2030 tarihinde ayrılabilir.", calc, known, TODAY) == [
        "01.03.2030"
    ]
    # Dates of the past (the law's, the question's) are no computed result.
    assert wrong_numbers("8.9.1999 ile 30.4.2008 arasında", calc, known, TODAY) == []
