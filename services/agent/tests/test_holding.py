"""The holding map is checked by code: a row stays only on a read, valid source and a verbatim
quote."""

import hashlib
from datetime import date
from typing import Any

import pytest
from agent_fakes import M18_1, M18_4, hit, row
from pydantic import ValidationError

from agent.case_calc import alternatives
from agent.holding import (
    CHARS_PER_TOKEN,
    MAX_FEEDBACK_QUOTE_CHARS,
    RULE_MAP_THIN,
    Verified,
    grouping_feedback,
    is_thin,
    thin_feedback,
    thresholds_of,
    union_verified,
    verify_rows,
)
from agent.llm_schemas import HoldingDraft, RuleMapDraft
from agent.sources import ReadSource, as_read_source, citation
from hukuk_models.chat import HoldingResult, HoldingRow

READ = [
    s
    for s in [
        as_read_source(
            hit(
                "statute:4857:m18",
                "4857 m.18",
                "4857 sayılı İş Kanunu m.18",
                f"(1) {M18_1}",
                f"(4) {M18_4}",
            )
        ),
        as_read_source(
            hit(
                "statute:old",
                "4857 m.99",
                "Eski madde",
                "Bu hüküm artık yürürlükte değildir",
                valid_to=date(2020, 1, 1),
            )
        ),
    ]
    if s is not None
]
DAY = date(2026, 10, 3)


def verify(*rows: dict) -> Verified:  # type: ignore[type-arg]
    return verify_rows(HoldingDraft.model_validate({"rows": list(rows)}), READ, DAY)


def test_a_row_with_a_verbatim_quote_of_a_read_source_stays() -> None:
    rows, dropped, subs, _ = verify(row("statute:4857:m18", M18_4, sub="4"))

    assert (dropped, subs) == ({}, 0)
    assert rows[0].citation.ref == "4857 m.18/4"
    assert rows[0].citation.quote == M18_4
    assert rows[0].citation.char_start is not None


def test_a_row_with_a_fabricated_quote_drops() -> None:
    rows, dropped, _, _ = verify(row("statute:4857:m18", "Bu ifade kanunda hiç geçmemektedir"))

    assert (rows, dropped) == ([], {"quote_not_found": 1})


def test_a_row_on_a_source_that_was_not_read_drops() -> None:
    assert verify(row("statute:4857:m19", M18_4))[:2] == ([], {"unread_source": 1})


def test_a_row_naming_its_read_source_by_kunye_stands_on_that_source() -> None:
    rows, dropped, _, _ = verify(row("4857 m.18", M18_4, sub="4"), row("4857 m.18/4", M18_4))

    assert dropped == {}
    assert [r.citation.source_id for r in rows] == ["statute:4857:m18"] * 2
    # With no sub, the paragraph of the künye is the one cited, still checked against the text.
    assert [r.citation.ref for r in rows] == ["4857 m.18/4"] * 2


def test_a_typographic_apostrophe_written_plain_is_the_same_quote() -> None:
    text = "Kurumca re\u2019sen düzenlenen belge"
    read = READ[0].model_copy(
        update={"passages": [READ[0].passages[0].model_copy(update={"text": text})]}
    )
    draft = HoldingDraft.model_validate(
        {"rows": [row("statute:4857:m18", "Kurumca re'sen düzenlenen")]}
    )
    rows, dropped, _, _ = verify_rows(draft, [read], DAY)

    assert dropped == {}
    assert rows[0].condition_quote == rows[0].citation.quote == "Kurumca re\u2019sen düzenlenen"


def test_a_row_on_a_text_not_in_force_on_the_date_drops() -> None:
    assert verify(row("statute:old", "Bu hüküm artık yürürlükte değildir"))[:2] == (
        [],
        {"not_in_force": 1},
    )


def test_a_quote_too_short_to_prove_anything_drops() -> None:
    assert verify(row("statute:4857:m18", "işçinin"))[:2] == ([], {"short_quote": 1})


def test_the_good_rows_stay_when_others_drop() -> None:
    rows, dropped, _, _ = verify(
        row("statute:4857:m18", M18_4, "unknown"), row("statute:4857:m18", "uydurma bir alıntı yok")
    )

    assert len(rows) == 1 and dropped == {"quote_not_found": 1}
    assert rows[0].result == "unknown"


@pytest.mark.parametrize(
    ("sub", "ref"), [("4", "4857 m.18/4"), ("4-a", "4857 m.18"), (None, "4857 m.18")]
)
def test_a_quote_from_the_cited_paragraph_or_with_no_paragraph_claimed_stays(
    sub: str | None, ref: str
) -> None:
    rows, dropped, subs, _ = verify(row("statute:4857:m18", M18_4, sub=sub))

    assert dropped == {}
    assert rows[0].citation.ref == ref
    # A lettered clause is cited at article level: the paragraph the model gave is counted.
    assert subs == (sub == "4-a")


@pytest.mark.parametrize("sub", ["1", "99", "1-a"])
def test_a_quote_from_another_paragraph_than_the_cited_one_drops(sub: str) -> None:
    # The words are in the article, but in its paragraph (4): they do not support paragraph `sub`.
    assert verify(row("statute:4857:m18", M18_4, sub=sub))[:2] == ([], {"other_paragraph": 1})


def test_a_quote_that_is_also_in_the_cited_paragraph_stays() -> None:
    twice = as_read_source(
        hit("statute:4857:m18", "4857 m.18", "4857 m.18", f"(1) {M18_4}", f"(4) {M18_4}")
    )
    assert twice is not None
    draft = HoldingDraft.model_validate({"rows": [row("statute:4857:m18", M18_4, sub="4")]})

    rows, dropped, _, _ = verify_rows(draft, [twice], DAY)

    assert dropped == {}
    assert rows[0].citation.ref == "4857 m.18/4"


def test_an_empty_fact_value_is_no_unknown_fact() -> None:
    rows, dropped, _, _ = verify({**row("statute:4857:m18", M18_4, "met"), "fact_value": ""})

    assert dropped == {}
    assert (rows[0].fact_value, rows[0].result) == (None, "met")


def test_a_cited_paragraph_is_kept_at_article_level_when_the_text_read_has_no_markers() -> None:
    plain = READ[0].model_copy(
        update={"passages": [p.model_copy(update={"text": p.text[4:]}) for p in READ[0].passages]}
    )
    draft = HoldingDraft.model_validate({"rows": [row("statute:4857:m18", M18_4, sub="1")]})

    rows, dropped, subs, _ = verify_rows(draft, [plain], DAY)

    assert (dropped, subs) == ({}, 1)
    assert rows[0].citation.ref == "4857 m.18"


def test_informal_holding_text_is_dropped_before_it_can_reach_the_fallback() -> None:
    candidate = row("statute:4857:m18", M18_4)
    for field in ("condition", "fact_value"):
        assert verify({**candidate, field: "İşçi çalışıyordu"})[:2] == ([], {"progressive": 1})
    assert verify({**candidate, "condition": "Kıdem bilinmiyor"})[:2] == ([], {"progressive": 1})
    assert verify({**candidate, "fact_value": "Bilinmiyor; işçi çalışıyor"})[:2] == (
        [],
        {"progressive": 1},
    )


@pytest.mark.parametrize("result", ["met", "not_met", "unknown", "not_applicable"])
@pytest.mark.parametrize(
    ("value", "formal"),
    [
        ("bilinmiyor", "bilinmemektedir"),
        ("Bilinmiyor", "Bilinmemektedir"),
        ("Kıdem: 5 ay; işçi sayısı: bilinmiyor", "Kıdem: 5 ay; işçi sayısı: bilinmemektedir"),
    ],
)
def test_an_unknown_fact_value_keeps_the_row_as_a_conditional_branch(
    value: str, formal: str, result: str
) -> None:
    rows, dropped, _, _ = verify({**row("statute:4857:m18", M18_4, result), "fact_value": value})

    assert dropped == {}
    assert rows[0].fact_value == formal
    assert rows[0].result == ("unknown" if result in ("met", "not_met") else result)
    assert rows[0].condition_quote == M18_4


def test_the_expiry_day_is_not_a_valid_holding_source_date() -> None:
    draft = HoldingDraft.model_validate({"rows": [row("statute:4857:m18", M18_1)]})
    expired = READ[0].model_copy(update={"valid_to": DAY})
    assert verify_rows(draft, [expired], DAY)[:2] == ([], {"not_in_force": 1})


def test_declared_dependencies_preserve_unknown_without_erasing_known_results() -> None:
    from agent.facts import build_facts
    from agent.llm_schemas import IntakeOutput
    from agent.topics import get_topic

    facts = build_facts(
        get_topic("ise_iade"),
        IntakeOutput.model_validate(
            {
                "topic": "ise_iade",
                "title": "Kıdem",
                "facts": [
                    {"key": "kidem", "value": "5 ay", "status": "known"},
                ],
            }
        ),
        None,
        question="5 ay",
        today=DAY,
    )
    for result in ("met", "not_met", "unknown", "not_applicable"):
        for dependencies, expected in (
            (["kidem"], result),
            (["kidem", "onceki_donem"], "unknown" if result in ("met", "not_met") else result),
        ):
            candidate = {**row("statute:4857:m18", M18_1, result), "depends_on_facts": dependencies}
            verified, dropped, _, _ = verify_rows(
                HoldingDraft.model_validate({"rows": [candidate]}), READ, DAY, facts=facts
            )
            assert dropped == {}
            assert verified[0].result == expected
            assert verified[0].condition_quote == M18_1


def test_a_dependency_key_the_template_does_not_have_is_found_and_its_row_drops() -> None:
    from agent.facts import build_facts
    from agent.holding import invented_keys
    from agent.llm_schemas import IntakeOutput
    from agent.topics import get_topic

    facts = build_facts(
        get_topic("ise_iade"),
        IntakeOutput.model_validate({"topic": "ise_iade", "title": "Kıdem", "facts": []}),
        None,
        question="",
        today=DAY,
    )
    good = {**row("statute:4857:m18", M18_1, "unknown"), "depends_on_facts": ["bildirim_tarihi"]}
    bad = {**good, "depends_on_facts": ["kidem", "fesih_bildirim_tarihi", "kisaltma", "x"]}
    draft = HoldingDraft.model_validate({"rows": [good, bad]})

    assert invented_keys(draft, facts) == ["fesih_bildirim_tarihi", "x"]
    assert invented_keys(HoldingDraft.model_validate({"rows": [good]}), facts) == []
    rows, dropped, _, _ = verify_rows(draft, READ, DAY, facts=facts)
    assert dropped == {"unknown_key": 1} and len(rows) == 1


# Sanitized typed outputs and the literal shown passage from the finished recorded run.
# No provider envelopes, identifiers, usage, credentials or private-file dependency.
def recorded_holding() -> dict[str, Any]:
    import json
    from pathlib import Path

    recording: dict[str, Any] = json.loads(
        (Path(__file__).parent / "fixtures/holding_register.json").read_text()
    )
    return recording


def test_recorded_unknown_rows_require_formal_generated_values_without_losing_data() -> None:
    from agent_fakes import draft

    from agent.gate import progressive_in
    from agent.llm_schemas import DraftOutput

    recording = recorded_holding()
    source = as_read_source(
        hit("statute:4857:m18", "4857 m.18", "4857 m.18", recording["source_text"])
    )
    assert source is not None
    original = HoldingDraft.model_validate(recording["holding"])
    assert len(original.rows) == 3
    # The recorded "bilinmiyor" is the unknown value of the fact, not a register error.
    recorded, dropped, _, _ = verify_rows(original, [source], DAY)
    assert dropped == {}
    assert [r.fact_value for r in recorded] == [
        (r.fact_value or "").replace("bilinmiyor", "bilinmemektedir") for r in original.rows
    ]
    assert [r.result for r in recorded] == ["unknown"] * 3
    for value in ("bilinmemektedir", "belirsiz"):
        formal = original.model_copy(deep=True)
        for candidate in formal.rows:
            assert candidate.fact_value is not None
            candidate.fact_value = candidate.fact_value.replace("bilinmiyor", value)
        rows, dropped, _, _ = verify_rows(formal, [source], DAY)
        assert dropped == {} and len(rows) == 3
        for before, after, verified in zip(original.rows, formal.rows, rows, strict=True):
            assert after.depends_on_facts == before.depends_on_facts
            assert after.condition_quote == before.condition_quote == verified.condition_quote
            assert after.condition == before.condition == verified.condition
            assert after.result == before.result == verified.result == "unknown"
            assert verified.fact_value is not None
            assert verified.fact_value == after.fact_value
            assert verified.fact_value.replace(value, "bilinmiyor") == before.fact_value
            assert verified.citation.quote == before.condition_quote
            # The excerpt has no paragraph marker: the recorded sub="1" is not verified.
            assert verified.citation.ref == "4857 m.18"
        assert progressive_in(DraftOutput.model_validate(draft()), rows) == []
        invalid = formal.model_copy(deep=True)
        for candidate in invalid.rows:
            candidate.condition = "Olgu bilinmiyor"
        assert verify_rows(invalid, [source], DAY)[:2] == ([], {"progressive": 3})


def test_a_row_is_dropped_under_the_first_reason_found() -> None:
    old = row("statute:old", "çalışıyor")
    rows, dropped, _, _ = verify(
        old, row("statute:4857:m18", "işçinin"), row("statute:4857:m18", M18_4)
    )

    assert len(rows) == 1
    assert dropped == {"not_in_force": 1, "short_quote": 1}


def test_the_correction_names_every_row_a_model_can_mend_and_no_other() -> None:
    from agent.holding import holding_feedback
    from hukuk_models.chat import CaseFacts, Fact

    facts = CaseFacts(title="Kıdem", facts=[Fact(key="kidem", label="Kıdem", status="unknown")])
    good = row("statute:4857:m18", M18_4, sub="4")
    draft = HoldingDraft.model_validate(
        {
            "rows": [
                good,
                {
                    **row("statute:4857:m18", "uydurma bir alıntı yok"),
                    "condition": "İşçi çalışıyor",
                },
                row("statute:4857:m18", M18_4, sub="1"),
                {**good, "depends_on_facts": ["isci_sayisi_x"]},
                row("statute:old", "Bu hüküm artık yürürlükte değildir"),
                row("statute:4857:m19", M18_4),
            ]
        }
    )

    feedback = holding_feedback(draft, READ, DAY, facts)

    assert feedback[0].startswith("depends_on_facts içinde olgu listesinde olmayan anahtar: isci_")
    assert len(feedback) == 4
    assert feedback[1].startswith("2. satır (statute:4857:m18, «uydurma bir alıntı yok»)")
    assert "birebir geçmemektedir" in feedback[1] and "(çalışıyor)" in feedback[1]
    assert '"[...]" veya "…" ile parça birleştirme' in feedback[1]
    assert feedback[2].startswith("3. satır") and "başka bir fıkradadır" in feedback[2]
    # A source_id that names no source read is mended by copying one; a text not in force is not.
    assert feedback[3].startswith("6. satır (statute:4857:m19,")
    assert "okunan kaynak listesinde yoktur" in feedback[3]
    assert holding_feedback(HoldingDraft.model_validate({"rows": [good]}), READ, DAY, facts) == []


def test_a_dropped_row_is_traced_with_its_reason_source_and_truncated_quote() -> None:
    long_quote = "kanunda hiç yazmayan bir ifade " * 20
    verified = verify(
        row("statute:4857:m18", M18_4),
        row("statute:4857:m18", long_quote),
        row("statute:nowhere", M18_4),
    )

    assert len(verified.rows) == 1
    assert [(d.reason, d.source_id) for d in verified.dropped_rows] == [
        ("quote_not_found", "statute:4857:m18"),
        ("unread_source", "statute:nowhere"),
    ]
    assert verified.dropped_rows[0].condition_quote == long_quote.strip()[:300]
    assert len(verified.dropped_rows[0].condition_quote) == 300
    assert verified.dropped_rows[1].condition_quote == M18_4.strip()[:300]


def test_the_trace_record_of_a_dropped_row_has_no_quote_the_source_does_not_hold() -> None:
    sentinel = "PRIVATE_SENTINEL_calisiyor bu soru kanunda yoktur"
    verified = verify(
        row("statute:4857:m18", sentinel),
        row("statute:4857:m18", M18_4, sub="1"),
        row("statute:nowhere", sentinel),
    )

    lost, other, unread = (d.trace for d in verified.dropped_rows)
    assert lost == {
        "reason": "quote_not_found",
        "source_id": "statute:4857:m18",
        "quote": None,
        "quote_len": len(sentinel),
        "quote_sha8": hashlib.sha256(sentinel.encode()).hexdigest()[:8],
    }
    assert unread["source_id"] == "unresolved" and unread["quote"] is None
    assert "PRIVATE_SENTINEL" not in repr([lost, unread])
    # Dropped for another reason, the quote is statute text: it stays.
    assert other["reason"] == "other_paragraph" and other["quote"] == M18_4.strip()[:300]


SB_042_VALUE = (
    "2008 Ocak'ta işe giren işçi (ilk sigortalılık tarihi 15.01.2008) ile 2008 Aralık'ta işe "
    "giren işçi arasında kıdem tazminatı ve yaşlılık hak şartları bakımından fark "
    "bulunmamaktadır; ancak yaşlılık aylığı bağlama için gerekli prim ödeme gün sayısı koşulu "
    "2008 yılı içindeki ilk sigortalılık tarihine göre belirlenebilmektedir."
)


def test_a_fact_value_that_states_a_conclusion_is_corrected_and_else_drops() -> None:
    from agent.holding import holding_feedback
    from hukuk_models.chat import CaseFacts, Fact

    facts = CaseFacts(title="Kıdem", facts=[Fact(key="kidem", label="Kıdem", status="unknown")])
    candidate = {**row("statute:4857:m18", M18_4, "met"), "fact_value": SB_042_VALUE}

    rows, dropped, _, _ = verify(candidate)
    assert (rows, dropped) == ([], {"conclusion": 1})
    feedback = holding_feedback(
        HoldingDraft.model_validate({"rows": [candidate]}), READ, DAY, facts
    )
    assert len(feedback) == 1 and "hukuki sonuç" in feedback[0]
    assert verify({**candidate, "fact_value": "Kural uygulanmamaktadır"})[1] == {"conclusion": 1}


@pytest.mark.parametrize(
    "value",
    [
        "bilinmemektedir",
        "Kıdem: 5 ay; işçi sayısı: bilinmemektedir",
        "İşe giriş tarihi 15.01.2008; ilk sigortalılık tarihi 15.01.2008",
        "İşçiye ulaşılamamıştır",
        "Çalışma süresi 3 yıl 2 aydır",
        "Tutanak düzenlenmemiştir",
        'İşçi "kural uygulanmaz" dedi',
        "İşçi “kural uygulanmaz” dedi",
        "İşçi 'kural uygulanmaz' dedi",
        'Dilekçede "fark bulunmamaktadır" yazılıdır',
        "Ücret farkı bulunmamaktadır",
        "Fark yoksa ödeme yapılmaz",
    ],
)
def test_a_plain_fact_value_is_no_conclusion(value: str) -> None:
    rows, dropped, _, _ = verify({**row("statute:4857:m18", M18_4), "fact_value": value})

    assert dropped == {} and len(rows) == 1


@pytest.mark.parametrize("value", ["Fark yoktur", "Fark oluşmamaktadır"])
def test_a_listed_verdict_form_is_a_conclusion(value: str) -> None:
    rows, dropped, _, _ = verify({**row("statute:4857:m18", M18_4), "fact_value": value})

    assert (rows, dropped) == ([], {"conclusion": 1})


def _holding_row(
    source_id: str, quote: str, *, condition: str = "Şart", result: HoldingResult = "met"
) -> HoldingRow:
    source = next(s for s in READ if s.source_id == source_id)
    return HoldingRow(
        condition=condition,
        condition_quote=quote,
        citation=citation(source, quote=quote),
        fact_value=None,
        result=result,
    )


def test_the_union_of_two_drafts_has_each_row_once_and_the_correction_first() -> None:
    from agent.holding import union_verified

    mended = _holding_row("statute:4857:m18", M18_1, condition="Düzeltilmiş şart")
    same = _holding_row("statute:4857:m18", M18_1.replace(" ", "  "), condition="Şart")
    other = _holding_row("statute:4857:m18", M18_4)
    first = Verified([same, other], {}, 0, [])
    second = Verified([mended], {"quote_not_found": 1}, 0, [])

    union = union_verified(first, second)

    # The same source and quote is one row (spacing aside); the correction's wording wins.
    assert [r.condition for r in union.rows] == ["Düzeltilmiş şart", "Şart"]
    assert [r.condition_quote for r in union.rows] == [M18_1, M18_4]
    assert union.dropped_by == {"quote_not_found": 1}


def test_a_correction_that_has_no_valid_row_keeps_the_rows_of_the_first_draft() -> None:
    from agent.holding import union_verified

    first = Verified([_holding_row("statute:4857:m18", M18_1)], {}, 0, [])

    union = union_verified(first, Verified([], {"quote_not_found": 2}, 0, []))

    assert len(union.rows) == 1


def _source(ref: str, category: str, chars: int, source_id: str | None = None) -> ReadSource:
    found = as_read_source(hit(source_id or ref, ref, ref, "x" * chars, category=category))
    assert found is not None
    return found


def test_the_holding_input_is_in_the_order_must_read_statute_genelge_decision() -> None:
    from agent.holding import holding_input
    from agent.topics import SourceRef

    read = [
        _source("9. HD E.2016/1 K.2017/2", "decision", 100),
        _source("2020/8 m.3.1", "admin_act", 100),
        _source("4857 m.99", "statute", 100),
        _source("4857 m.18", "statute", 100),
        _source("2020/8 m.2.1", "admin_act", 100),
    ]
    required = [SourceRef(ref="2020/8 m.2.1", category="admin_act")]

    shown = holding_input(read, required)

    assert [s.ref for s in shown.sources] == [
        "2020/8 m.2.1",
        "4857 m.99",
        "4857 m.18",
        "2020/8 m.3.1",
        "9. HD E.2016/1 K.2017/2",
    ]
    assert shown.cut == []
    assert shown.tokens == 500 // CHARS_PER_TOKEN


def test_a_source_over_its_limit_is_cut_and_the_cut_is_recorded() -> None:
    from agent.holding import HOLDING_FREE_CHARS, HOLDING_MUST_READ_CHARS, Cut, holding_input
    from agent.topics import SourceRef

    read = [
        _source("4857 m.18", "statute", HOLDING_MUST_READ_CHARS + 500),
        _source("4857 m.99", "statute", HOLDING_FREE_CHARS + 500),
    ]

    shown = holding_input(read, [SourceRef(ref="4857 m.18", category="statute")])

    assert shown.cut == [
        Cut("4857 m.18", "statute", HOLDING_MUST_READ_CHARS + 500, HOLDING_MUST_READ_CHARS),
        Cut("4857 m.99", "statute", HOLDING_FREE_CHARS + 500, HOLDING_FREE_CHARS),
    ]
    assert [sum(len(p.text) for p in s.passages) for s in shown.sources] == [
        HOLDING_MUST_READ_CHARS,
        HOLDING_FREE_CHARS,
    ]


def test_when_the_total_runs_out_the_last_in_order_are_cut_first() -> None:
    from agent.holding import (
        HOLDING_FREE_CHARS,
        HOLDING_INPUT_CHARS,
        HOLDING_INPUT_TOKENS,
        HOLDING_MUST_READ_CHARS,
        holding_input,
    )
    from agent.topics import SourceRef

    required = [
        _source(f"4857 m.{n}", "statute", HOLDING_MUST_READ_CHARS, f"req{n}") for n in range(1, 6)
    ]
    # 5 required sources use 75k of the 90k; the free ones of 4k want 28k: three fit, the fourth
    # is cut to what is left (3k), the rest go.
    free = [
        _source(f"2020/8 m.{n}", "admin_act", HOLDING_FREE_CHARS, f"adm{n}") for n in range(1, 6)
    ] + [
        _source("9. HD E.2016/1 K.2017/2", "decision", HOLDING_FREE_CHARS),
        _source("9. HD E.2016/3 K.2017/4", "decision", HOLDING_FREE_CHARS),
    ]
    must_read = [SourceRef(ref=f"4857 m.{n}", category="statute") for n in range(1, 6)]

    shown = holding_input([*free, *required], must_read)

    total = sum(sum(len(p.text) for p in s.passages) for s in shown.sources)
    assert total <= HOLDING_INPUT_CHARS
    assert shown.tokens <= HOLDING_INPUT_TOKENS
    kept = [s.ref for s in shown.sources]
    assert kept[:5] == [f"4857 m.{n}" for n in range(1, 6)]
    assert kept[5:] == ["2020/8 m.1", "2020/8 m.2", "2020/8 m.3", "2020/8 m.4"]
    assert [(c.ref, c.after) for c in shown.cut] == [
        ("2020/8 m.4", 3_000),
        ("2020/8 m.5", 0),
        ("9. HD E.2016/1 K.2017/2", 0),
        ("9. HD E.2016/3 K.2017/4", 0),
    ]
    assert shown.tokens == HOLDING_INPUT_TOKENS


def test_a_quote_that_contains_the_other_is_the_same_row_and_the_correction_wins() -> None:
    from agent.holding import union_verified

    longer = _holding_row("statute:4857:m18", M18_1, condition="Düzeltilmiş şart")
    shorter_quote = " ".join(M18_1.split()[:-1])
    shorter = _holding_row("statute:4857:m18", shorter_quote, condition="Şart")
    assert shorter.condition_quote != longer.condition_quote

    union = union_verified(Verified([shorter], {}, 0, []), Verified([longer], {}, 0, []))

    assert [r.condition for r in union.rows] == ["Düzeltilmiş şart"]


def test_required_sources_that_alone_exceed_the_total_share_it_and_the_free_ones_go() -> None:
    from agent.holding import HOLDING_INPUT_CHARS, HOLDING_MUST_READ_CHARS, holding_input
    from agent.topics import SourceRef

    required = [
        _source(f"4857 m.{n}", "statute", HOLDING_MUST_READ_CHARS, f"req{n}") for n in range(1, 15)
    ]
    free = [_source("2020/8 m.1", "admin_act", 4_000, "adm1")]
    must_read = [SourceRef(ref=f"4857 m.{n}", category="statute") for n in range(1, 15)]

    shown = holding_input([*free, *required], must_read)

    assert shown.left_out == []
    assert [s.ref for s in shown.sources] == [f"4857 m.{n}" for n in range(1, 15)]
    assert sum(sum(len(p.text) for p in s.passages) for s in shown.sources) <= HOLDING_INPUT_CHARS
    assert any(c.ref == "2020/8 m.1" and c.after == 0 for c in shown.cut)
    assert all(c.after > 0 for c in shown.cut if c.category == "statute")


def test_a_required_source_with_no_room_at_all_is_listed_as_left_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import agent.holding as holding
    from agent.topics import SourceRef

    monkeypatch.setattr(holding, "HOLDING_INPUT_CHARS", 2_500)
    required = [_source(f"4857 m.{n}", "statute", 5_000, f"req{n}") for n in range(1, 5)]
    must_read = [SourceRef(ref=f"4857 m.{n}", category="statute") for n in range(1, 5)]

    shown = holding.holding_input(required, must_read)

    assert [s.ref for s in shown.sources] == ["4857 m.1", "4857 m.2"]
    assert shown.left_out == ["4857 m.3", "4857 m.4"]


def rows_of(*results: str) -> list[HoldingRow]:
    return [HoldingRow.model_construct(result=r) for r in results]  # type: ignore[call-arg, arg-type]


@pytest.mark.parametrize(
    ("results", "thin"),
    [
        (["not_applicable"], True),
        (["met"], False),
        ([], True),
        (["met", "not_applicable", "not_applicable"], True),
        (["met", "met"], False),
        (["met", "unknown", "not_applicable"], False),
        (["met", "not_applicable"], True),
        (["met", "met", "not_applicable"], False),
    ],
)
def test_thin_means_few_applicable_with_a_not_applicable_or_none_or_over_half_not_applicable(
    results: list[str], thin: bool
) -> None:
    assert is_thin(rows_of(*results)) is thin


def test_the_thin_feedback_caps_each_quoted_condition() -> None:
    long = HoldingRow.model_construct(  # type: ignore[call-arg]
        result="not_applicable",
        condition_quote="x" * 1000,
        citation=type("C", (), {"source_id": "statute:4857:m18"})(),
    )
    text = thin_feedback([long])
    assert (
        "x" * MAX_FEEDBACK_QUOTE_CHARS in text and "x" * (MAX_FEEDBACK_QUOTE_CHARS + 1) not in text
    )


# Task 26b: the map of rules of a bilgi question.


def rule(quote: str, sub: str | None = None, source_id: str = "statute:4857:m18") -> dict[str, Any]:
    return {
        "source_id": source_id,
        "sub": sub,
        "condition": "Kıdem şartı",
        "condition_quote": quote,
    }


def verify_rules(*rules: dict[str, Any]) -> Verified:
    drafted = RuleMapDraft.model_validate({"rows": list(rules)})
    return verify_rows(drafted.as_holding(), READ, DAY)


def test_a_rule_row_is_applied_to_no_case_by_code_and_its_quote_is_verified() -> None:
    rows, dropped, _, _ = verify_rules(rule(M18_1, sub="1"), rule(M18_4, sub="4"))

    assert dropped == {}
    assert [(r.fact_value, r.result) for r in rows] == [(None, "unknown"), (None, "unknown")]
    assert [r.citation.ref for r in rows] == ["4857 m.18/1", "4857 m.18/4"]


def test_a_rule_row_cannot_carry_case_fields() -> None:
    with pytest.raises(ValidationError):
        RuleMapDraft.model_validate({"rows": [{**rule(M18_1), "result": "met"}]})


def test_a_rule_row_is_checked_like_any_row() -> None:
    _, dropped, _, _ = verify_rules(
        rule("kanunda hiç yazmayan bir ifade"),
        rule(M18_1, sub="4"),
        rule("Bu hüküm artık yürürlükte değildir", source_id="statute:old"),
        rule(M18_1, source_id="statute:none"),
    )

    assert dropped == {
        "quote_not_found": 1,
        "other_paragraph": 1,
        "not_in_force": 1,
        "unread_source": 1,
    }


@pytest.mark.parametrize(("count", "thin"), [(0, True), (1, True), (2, False), (3, False)])
def test_a_map_of_rules_is_thin_with_fewer_than_two_rows(count: int, thin: bool) -> None:
    rows = rows_of(*["unknown"] * count)

    assert is_thin(rows, rule_map=True) is thin
    # The same unknown rows are no thin case map: unknown is applicable there.
    assert is_thin(rows) is (count < 1)


def test_a_thin_map_of_rules_is_told_to_write_the_conditions_not_to_recheck_inapplicable_rows() -> (
    None
):
    text = thin_feedback(rows_of("unknown"), rule_map=True)

    assert text == RULE_MAP_THIN
    assert "not_applicable" not in text


def test_rule_rows_do_not_block_the_draft() -> None:
    from agent.gate import holding_issue

    rows, *_ = verify_rules(rule(M18_1, sub="1"))

    assert holding_issue(rows) is None


# Task 26d: the aspect of a row.


@pytest.mark.parametrize(
    ("given", "kept"),
    [
        ({"aspect": "usul"}, "usul"),
        ({"aspect": "kosul"}, "kosul"),
        ({"aspect": "yaptirim"}, "yaptirim"),
        ({}, None),
        ({"aspect": None}, None),
        # Not a row aspect: no label, the row is kept.
        ({"aspect": "dayanak"}, None),
        ({"aspect": "prosedür"}, None),
        ({"aspect": 3}, None),
    ],
)
def test_a_row_carries_its_aspect_and_an_unknown_one_is_no_label(
    given: dict[str, Any], kept: str | None
) -> None:
    rows, dropped, _, _ = verify({**row("statute:4857:m18", M18_4, sub="4"), **given})

    assert dropped == {}
    assert rows[0].aspect == kept


def test_a_rule_row_carries_its_aspect_into_the_holding_row() -> None:
    drafted = RuleMapDraft.model_validate(
        {"rows": [{**rule(M18_4), "aspect": "usul"}, {**rule(M18_1), "aspect": "sonuç"}]}
    )

    rows = verify_rows(drafted.as_holding(), READ, DAY).rows

    assert [r.aspect for r in rows] == ["usul", None]


def test_a_holding_row_stored_before_the_aspect_still_validates() -> None:
    stored = verify(row("statute:4857:m18", M18_4, sub="4")).rows[0].model_dump(mode="json")
    del stored["aspect"]

    assert HoldingRow.model_validate(stored).aspect is None


# Task 154c: the thresholds of a row stand on its verified quote.

GECICI_9_7000 = "7000 gün malullük, yaşlılık ve ölüm sigortaları primi ödemiş olmak şartıyla"
GECICI_9_4500 = "25 yıldan beri sigortalı bulunmak ve en az 4500 gün malullük"
GECICI_9_READ = [
    s
    for s in [
        as_read_source(
            hit(
                "statute:5510:gecici9",
                "5510 m.Geçici 9",
                "5510 Geçici m.9",
                f"erkek ise 60 yaşını doldurmak ve {GECICI_9_7000} veya {GECICI_9_4500}",
            )
        )
    ]
    if s is not None
]


def _threshold_row(quote: str, alternative: str, *thresholds: tuple[str, int, str]) -> dict:  # type: ignore[type-arg]
    return {
        **row("statute:5510:gecici9", quote, "unknown"),
        "thresholds": [{"kind": k, "value": v, "unit": u} for k, v, u in thresholds],
        "alternative": alternative,
    }


def test_a_threshold_stays_only_if_the_rows_quote_writes_its_number() -> None:
    drafted = HoldingDraft.model_validate(
        {
            "rows": [
                _threshold_row(
                    GECICI_9_7000,
                    "A",
                    ("prim_gunu", 7000, "gün"),
                    # Not in this quote: the model's arithmetic.
                    ("prim_gunu", 1200, "gün"),
                ),
                _threshold_row(
                    GECICI_9_4500,
                    "B",
                    ("sigortalilik_yili", 25, "yıl"),
                    ("prim_gunu", 4500, "gün"),
                    # The number is in the quote, but not as an age.
                    ("yas", 25, "yaş"),
                ),
            ]
        }
    )
    verified = verify_rows(drafted, GECICI_9_READ, DAY)

    found, dropped = thresholds_of([drafted], verified.rows, GECICI_9_READ)

    assert [(n, x.kind, x.value, x.group) for n, x in found] == [
        (1, "prim_gunu", 7000, "0:A"),
        (2, "sigortalilik_yili", 25, "0:B"),
        (2, "prim_gunu", 4500, "0:B"),
    ]
    assert found[0][1].ref == "5510 m.Geçici 9"
    assert dropped == {"not_in_quote": 2}


def test_a_dropped_row_has_no_threshold_and_a_correction_keeps_the_numbers_of_its_rows() -> None:
    first = HoldingDraft.model_validate(
        {
            "rows": [
                _threshold_row(GECICI_9_7000, "A", ("prim_gunu", 7000, "gün")),
                _threshold_row("uydurma bir alıntı 9000 gün", "C", ("prim_gunu", 9000, "gün")),
            ]
        }
    )
    second = HoldingDraft.model_validate(
        {"rows": [_threshold_row(GECICI_9_4500, "B", ("prim_gunu", 4500, "gün"))]}
    )
    verified = union_verified(
        verify_rows(first, GECICI_9_READ, DAY), verify_rows(second, GECICI_9_READ, DAY)
    )

    found, _ = thresholds_of([first, second], verified.rows, GECICI_9_READ)

    # The correction's row first, then the first draft's.
    assert [(n, x.value) for n, x in found] == [(1, 4500), (2, 7000)]


def test_group_ids_of_different_drafts_are_never_one_alternative() -> None:
    """Task 154c review: "A" of the first draft and "A" of the correction are different groups,
    so they are not merged into one "and"; the same id within one draft is."""
    first = HoldingDraft.model_validate(
        {"rows": [_threshold_row(GECICI_9_7000, "A", ("prim_gunu", 7000, "gün"))]}
    )
    second = HoldingDraft.model_validate(
        {
            "rows": [
                _threshold_row(
                    GECICI_9_4500, "A", ("sigortalilik_yili", 25, "yıl"), ("prim_gunu", 4500, "gün")
                )
            ]
        }
    )
    verified = union_verified(
        verify_rows(first, GECICI_9_READ, DAY), verify_rows(second, GECICI_9_READ, DAY)
    )

    found, _ = thresholds_of([first, second], verified.rows, GECICI_9_READ)

    assert [(x.value, x.group) for _, x in found] == [(25, "1:A"), (4500, "1:A"), (7000, "0:A")]
    merged, dropped = alternatives(found)
    assert [a.thresholds for a in merged] == [
        (("sigortalilik_yili", 25), ("prim_gunu", 4500)),
        (("prim_gunu", 7000),),
    ]
    assert dropped == {}


# Task 154d: rows the model left with no group id are grouped by the source's own words.


def _ungrouped(quote: str, *thresholds: tuple[str, int, str]) -> dict:  # type: ignore[type-arg]
    return {k: v for k, v in _threshold_row(quote, "A", *thresholds).items() if k != "alternative"}


ENTRY_CASE = (
    "2.3.2006'da işe girdim, şu an 5800 prim günüm var. Kıdem tazminatımı alıp yaşlılık "
    "aylığı için işten en erken hangi tarihte çıkabilirim?"
)


def test_the_live_shape_is_grouped_by_the_or_of_the_source_and_computes_1200_days() -> None:
    """QF-005 live: an ungrouped "7000 gün" row and an ungrouped "25 yıldan beri sigortalı
    bulunmak ve en az 4500 gün" row of 5510 Geçici m.9."""
    from agent.case_calc import case_calculation
    from hukuk_models.chat import CaseFacts

    drafted = HoldingDraft.model_validate(
        {
            "rows": [
                _ungrouped(GECICI_9_7000, ("prim_gunu", 7000, "gün")),
                _ungrouped(
                    GECICI_9_4500, ("sigortalilik_yili", 25, "yıl"), ("prim_gunu", 4500, "gün")
                ),
            ]
        }
    )
    verified = verify_rows(drafted, GECICI_9_READ, DAY)

    found, _ = thresholds_of([drafted], verified.rows, GECICI_9_READ)

    assert [(n, x.value, x.group) for n, x in found] == [
        (1, 7000, "text:1"),
        (2, 25, "text:2"),
        (2, 4500, "text:2"),
    ]
    assert grouping_feedback(found, verified.rows) is None
    calc, dropped = case_calculation(
        question=ENTRY_CASE,
        facts=CaseFacts(title="t", facts=[]),
        thresholds=found,
        question_type="olay",
        asked_aspects=["kosul"],
        today=date(2026, 12, 5),
    )
    assert calc is not None and dropped == {}
    assert [a.missing_days for a in calc.calculation.alternatives] == [1200, 0]


def test_quotes_joined_by_and_in_the_source_are_one_alternative() -> None:
    years, days = "25 yıldan beri sigortalı bulunmak", "en az 4500 gün malullük"
    drafted = HoldingDraft.model_validate(
        {
            "rows": [
                _ungrouped(years, ("sigortalilik_yili", 25, "yıl")),
                _ungrouped(days, ("prim_gunu", 4500, "gün")),
            ]
        }
    )
    verified = verify_rows(drafted, GECICI_9_READ, DAY)

    found, _ = thresholds_of([drafted], verified.rows, GECICI_9_READ)

    assert {x.group for _, x in found} == {"text:1"}
    assert [a.thresholds for a in alternatives(found)[0]] == [
        (("sigortalilik_yili", 25), ("prim_gunu", 4500))
    ]


def test_quotes_the_source_does_not_join_ask_for_the_group_ids() -> None:
    apart = [
        s
        for s in [
            as_read_source(
                hit(
                    "statute:5510:gecici9",
                    "5510 m.Geçici 9",
                    "5510 Geçici m.9",
                    f"erkek ise 60 yaşını doldurmak ve {GECICI_9_7000}.",
                    f"Erkek ise 60 yaşını doldurmak ve {GECICI_9_4500} primi ödemiş olmak.",
                )
            )
        ]
        if s is not None
    ]
    drafted = HoldingDraft.model_validate(
        {
            "rows": [
                _ungrouped(GECICI_9_7000, ("prim_gunu", 7000, "gün")),
                _ungrouped(GECICI_9_4500, ("prim_gunu", 4500, "gün")),
            ]
        }
    )
    verified = verify_rows(drafted, apart, DAY)

    found, _ = thresholds_of([drafted], verified.rows, apart)

    assert {x.group for _, x in found} == {None}
    feedback = grouping_feedback(found, verified.rows)
    assert feedback is not None and GECICI_9_7000 in feedback and GECICI_9_4500 in feedback


# Task 29b-2: a fact assumed at its ordinary value does not make a row unknown.


def _ise_iade_facts() -> Any:
    from agent.facts import build_facts
    from agent.llm_schemas import IntakeOutput
    from agent.topics import get_topic

    return build_facts(
        get_topic("ise_iade"),
        IntakeOutput.model_validate(
            {
                "topic": "ise_iade",
                "title": "Kıdem",
                "facts": [{"key": "kidem", "value": "5 ay", "status": "known"}],
            }
        ),
        None,
        question="5 ay",
        today=DAY,
    )


def test_a_row_depending_on_an_assumed_fact_keeps_its_result() -> None:
    from agent.holding import assumed_unknown_rows

    facts = _ise_iade_facts()
    candidate = {
        **row("statute:4857:m18", M18_1, "not_met"),
        "depends_on_facts": ["kidem", "onceki_donem"],
    }
    draft = HoldingDraft.model_validate({"rows": [candidate]})

    assert verify_rows(draft, READ, DAY, facts=facts)[0][0].result == "unknown"
    assumed = verify_rows(draft, READ, DAY, facts=facts, assumed={"onceki_donem"})[0]
    assert assumed[0].result == "not_met"
    # A fact that is unknown and not assumed still makes it unknown.
    other = {**candidate, "depends_on_facts": ["kidem", "onceki_donem", "yer_alti"]}
    still = verify_rows(
        HoldingDraft.model_validate({"rows": [other]}),
        READ,
        DAY,
        facts=facts,
        assumed={"onceki_donem"},
    )[0]
    assert still[0].result == "unknown"
    assert assumed_unknown_rows([draft], assumed, facts, {"onceki_donem"}) == []


def test_a_row_the_model_left_unknown_for_an_assumed_fact_alone_is_found() -> None:
    from agent.holding import assumed_unknown_rows

    facts = _ise_iade_facts()
    alone = {**row("statute:4857:m18", M18_1, "unknown"), "depends_on_facts": ["onceki_donem"]}
    mixed = {
        **row("statute:4857:m18", M18_4, "unknown"),
        "depends_on_facts": ["onceki_donem", "yer_alti"],
    }
    draft = HoldingDraft.model_validate({"rows": [alone, mixed]})
    rows = verify_rows(draft, READ, DAY, facts=facts, assumed={"onceki_donem"})[0]
    assert [r.result for r in rows] == ["unknown", "unknown"]

    found = assumed_unknown_rows([draft], rows, facts, {"onceki_donem"})

    assert [quote for _, quote in found] == [" ".join(M18_1.casefold().split())]
    assert assumed_unknown_rows([draft], rows, facts, set()) == []


def test_a_row_with_no_declared_dependencies_is_excused_by_no_assumption() -> None:
    from agent.holding import assumed_unknown_rows

    facts = _ise_iade_facts()
    bare = {**row("statute:4857:m18", M18_1, "unknown"), "depends_on_facts": []}
    draft = HoldingDraft.model_validate({"rows": [bare]})
    rows = verify_rows(draft, READ, DAY, facts=facts, assumed={"onceki_donem"})[0]
    assert [r.result for r in rows] == ["unknown"]

    assert assumed_unknown_rows([draft], rows, facts, {"onceki_donem"}) == []


def test_a_row_is_matched_to_its_draft_by_the_whole_quote_not_a_part_of_it() -> None:
    from agent.holding import assumed_unknown_rows

    facts = _ise_iade_facts()
    long = {**row("statute:4857:m18", M18_1, "unknown"), "depends_on_facts": ["onceki_donem"]}
    draft = HoldingDraft.model_validate({"rows": [long]})
    rows = verify_rows(draft, READ, DAY, facts=facts, assumed={"onceki_donem"})[0]
    # Same quote, other spacing: the same row.
    spaced = {**long, "condition_quote": f"  {M18_1.replace(' ', '  ')}  "}
    again = HoldingDraft.model_validate({"rows": [spaced]})
    assert assumed_unknown_rows([again], rows, facts, {"onceki_donem"}) != []
    # A short quote inside the row's quote is another row: it excuses nothing.
    short = {**long, "condition_quote": M18_1.split()[0]}
    other = HoldingDraft.model_validate({"rows": [short]})
    assert assumed_unknown_rows([other], rows, facts, {"onceki_donem"}) == []


def test_a_verified_row_keeps_the_dependencies_the_draft_declared() -> None:
    facts = _ise_iade_facts()
    declared = {**row("statute:4857:m18", M18_1, "unknown"), "depends_on_facts": ["onceki_donem"]}
    rows = verify_rows(HoldingDraft.model_validate({"rows": [declared]}), READ, DAY, facts=facts)[0]

    assert rows[0].depends_on_facts == ["onceki_donem"]
