"""The gate: what an answer must keep, in pure code."""

from collections.abc import Sequence
from datetime import date
from typing import Any

import pytest
from agent_fakes import M18_1, M18_4, draft, hit, row

from agent.amount_calc import amount_calculation
from agent.case_calc import Alternative, CaseCalc, CaseInputs, compute
from agent.facts import Assumption, build_facts, critical_unknown
from agent.gate import (
    DATE_ASSUMED_NOTE,
    GENERAL_NOTE,
    MAX_BRANCHES,
    GateResult,
    calculations_of,
    case_framed,
    check_draft,
    cite_sets,
    cited_by_status,
    cross_references,
    not_answered,
    progressive_in,
    uncited_required,
)
from agent.holding import verify_rows
from agent.llm_schemas import DraftOutput, HoldingDraft, IntakeOutput, RuleMapDraft
from agent.sources import Passage, ReadSource, as_read_source
from agent.topics import Topic, get_topic
from hukuk_models.chat import CaseFacts, Fact, HoldingRow, MissingSource, SourceGap

TOPIC = get_topic("ise_iade")
GAP = SourceGap(topic="İşe iade", missing_sources=[], given_facts=[], next_step="-")
DAY = date(2026, 10, 3)


def read() -> list[ReadSource]:
    found = as_read_source(
        hit(
            "statute:4857:m18",
            "4857 m.18",
            "4857 sayılı İş Kanunu m.18",
            f"(1) {M18_1}",
            f"(4) {M18_4}",
        )
    )
    assert found is not None
    return [found]


def rows(result: str = "met") -> list[HoldingRow]:
    holding = HoldingDraft.model_validate({"rows": [row("statute:4857:m18", M18_4, result)]})
    return verify_rows(holding, read(), DAY)[0]


def facts(known: bool) -> CaseFacts:
    every = [
        {
            "key": f.key,
            "value": "03.10.2026"
            if f.key == "bildirim_tarihi"
            else (f.choices[0].value if f.choices else "x"),
            "status": "known",
        }
        for f in TOPIC.facts
        if f.question or known
    ]
    chosen = every if known else [{"key": "kidem", "value": "5 ay", "status": "known"}]
    return build_facts(
        TOPIC,
        IntakeOutput.model_validate({"topic": "ise_iade", "title": "t", "facts": chosen}),
        None,
        question="03.10.2026",
        today=DAY,
    )


def check(output: dict, *, known: bool = False, result: str = "met", final: bool = False):  # type: ignore[no-untyped-def,type-arg]
    return check_draft(
        DraftOutput.model_validate(output),
        topic=TOPIC,
        facts=facts(known),
        rows=rows(result),
        read=read(),
        applied_on=DAY,
        date_assumed=False,
        final=final,
    )


def test_a_good_conditional_draft_becomes_an_answer_the_contract_accepts() -> None:
    result = check(draft())

    assert result.issues == []
    assert result.answer is not None
    assert result.answer.disclaimer == "Hukuki görüş değildir."
    assert result.answer.applied_law_text == "03.10.2026 tarihinde yürürlükte olan metin"
    assert result.answer.short_point_count == 1


def test_definite_with_everything_known_passes() -> None:
    result = check(draft("definite", missing=False), known=True)

    assert result.issues == []
    assert result.answer is not None and result.answer.status == "definite"


def test_definite_is_refused_while_a_critical_fact_is_unknown() -> None:
    result = check(draft("definite", missing=False))

    assert result.answer is None
    assert any("kritik olgu bilinmezken" in i for i in result.issues)


def test_definite_is_refused_when_a_holding_row_is_unknown() -> None:
    result = check(draft("definite", missing=False), known=True, result="unknown")

    assert result.answer is None
    assert any("sonucu bilinmeyen satır" in i for i in result.issues)


def test_conditional_must_say_what_it_depends_on() -> None:
    result = check(draft(missing=False))

    assert result.answer is None
    assert any("missing_info" in i for i in result.issues)


@pytest.mark.parametrize(
    "headline", ["Dava açılıyor.", "İşçi hak kazanıyor.", "Bu durum aranıyor."]
)
def test_the_progressive_scan_finds_iyor_forms(headline: str) -> None:
    output = DraftOutput.model_validate(draft(headline=headline))

    assert progressive_in(output)
    assert any("-iyor" in i for i in check(draft(headline=headline)).issues)


def test_the_progressive_scan_passes_formal_turkish() -> None:
    assert progressive_in(DraftOutput.model_validate(draft())) == []


def test_the_scan_looks_at_every_sentence_the_model_wrote() -> None:
    output = draft()
    output["points"][0]["text"] = "Kıdem aranıyor."
    output["missing_info"][0]["result"] = "Hüküm uygulanıyor."
    output["reasoning_summary"] = "Şart sağlanıyor."

    assert progressive_in(DraftOutput.model_validate(output)) == [
        "aranıyor",
        "sağlanıyor",
        "uygulanıyor",
    ]


def test_a_citation_to_a_text_not_in_force_on_the_date_drops() -> None:
    old = as_read_source(
        hit("statute:4857:m18", "4857 m.18", "t", M18_1, valid_to=date(2020, 1, 1))
    )
    assert old is not None

    result = check_draft(
        DraftOutput.model_validate(draft()),
        topic=TOPIC,
        facts=facts(False),
        rows=rows(),
        read=[old],
        applied_on=DAY,
        date_assumed=False,
    )

    assert result.answer is None
    assert result.drops.points == 1
    assert any("atıfı doğrulanan nokta kalmamıştır" in i for i in result.issues)


def test_no_verified_row_is_no_answer() -> None:
    result = check_draft(
        DraftOutput.model_validate(draft()),
        topic=TOPIC,
        facts=facts(False),
        rows=[],
        read=read(),
        applied_on=DAY,
        date_assumed=False,
    )

    assert result.answer is None
    assert any("hüküm haritası" in i for i in result.issues)


def test_the_calculations_of_the_template_are_added_by_code() -> None:
    topic = get_topic("kidem_ihbar")
    case = build_facts(
        topic,
        IntakeOutput.model_validate({"topic": "kidem_ihbar", "title": "t", "facts": []}),
        None,
        question="",
        today=DAY,
    )
    output = draft(topic_id="kidem_ihbar")
    # The branches of the facts still to be answered (at most two of the rest, task 29b-2).
    required = critical_unknown(topic, case)
    output["missing_info"] = [m for m in output["missing_info"] if m["fact_key"] in required]
    result = check_draft(
        DraftOutput.model_validate(output),
        topic=topic,
        facts=case,
        rows=rows(),
        read=read(),
        applied_on=DAY,
        date_assumed=True,
    )

    assert result.answer is not None
    assert [c.title for c in result.answer.calculations] == ["Kıdem tazminatı", "İhbar tazminatı"]
    assert "Olay tarihi bilinmediğinden" in result.answer.status_note


def test_the_not_answered_answer_shows_the_verified_rows_and_the_source_gap() -> None:
    kwargs = dict(
        topic=TOPIC, facts=facts(False), read=read(), applied_on=DAY, date_assumed=False, gap=GAP
    )

    answer = not_answered(rows=rows(), **kwargs)  # type: ignore[arg-type]

    assert answer.headline == "Doğrulanmış kaynakla cevap verilemedi."
    assert answer.holding_map.rows
    assert answer.source_gap == GAP
    # The fallback cites only its holding map rows, and that is what is counted.
    counts = cited_by_status(answer)
    assert (counts.approved, counts.unreviewed) == (1, 0)
    # With no verified row it is still the honest answer, not an error.
    empty = not_answered(rows=[], **kwargs)  # type: ignore[arg-type]
    assert empty.holding_map.rows == [] and empty.source_gap == GAP
    assert "Doğrulanan hüküm bulunmamaktadır." in empty.points[0].text
    # The "not verified" warning is the headline alone; the body says what is missing.
    assert answer.missing_info == []
    assert "elle incelenmesi" not in answer.points[0].text
    assert "oluşturulamamıştır" not in answer.points[0].text
    assert "yeterli bulunmamıştır" in answer.points[0].text
    absent = SourceGap(
        topic="İşe iade",
        missing_sources=[MissingSource(ref="4857 m.18", reason="not_found")],
        given_facts=[],
        next_step="-",
    )
    unread = not_answered(rows=[], **{**kwargs, "gap": absent})  # type: ignore[arg-type]
    assert unread.points[0].text.startswith("Bu soru için gereken kaynaklar okunamamıştır.")
    assert empty.status_note.startswith("Okunan kaynaklarda doğrulanabilen hüküm bulunamamıştır.")
    assert "yeterli değildir" not in empty.status_note
    assert "Eksik bilgiler" not in empty.status_note


def test_a_paragraph_the_text_read_does_not_have_is_not_cited() -> None:
    output = draft()
    output["points"][0]["citations"][0]["sub"] = "99"

    result = check(output)

    assert result.answer is not None
    assert result.answer.points[0].citations[0].ref == "4857 m.18"
    assert result.answer.points[0].citations[0].label == "4857 sayılı İş Kanunu m.18"


def test_the_scan_looks_at_the_rows_and_the_title_of_the_facts_too() -> None:
    output = DraftOutput.model_validate(draft())
    row_with = HoldingRow.model_validate(
        {
            **rows()[0].model_dump(),
            "condition": "Kıdem aranıyor",
            "fact_value": "Hâlâ çalışıyor",
        }
    )
    titled = facts(False).model_copy(update={"title": "Dava açılıyor"})

    assert progressive_in(output, [row_with], titled) == ["aranıyor", "açılıyor", "çalışıyor"]


def test_an_unread_must_read_source_forbids_definite() -> None:
    result = check_draft(
        DraftOutput.model_validate(draft("definite", missing=False)),
        topic=TOPIC,
        facts=facts(True),
        rows=rows(),
        read=read(),
        applied_on=DAY,
        date_assumed=False,
        unread=["2020/8"],
    )

    assert result.answer is None
    assert any("okunamayan kaynak" in i for i in result.issues)


def test_an_unread_must_read_source_is_named_in_the_note_of_a_conditional_answer() -> None:
    result = check_draft(
        DraftOutput.model_validate(draft()),
        topic=TOPIC,
        facts=facts(False),
        rows=rows(),
        read=read(),
        applied_on=DAY,
        date_assumed=False,
        unread=["2020/8"],
    )

    assert result.answer is not None
    assert "Okunamayan kaynaklar bulunmaktadır: 2020/8." in result.answer.status_note


def test_point_quote_in_another_paragraph_does_not_keep_model_sub() -> None:
    output = draft()
    output["points"][0]["citations"] = [
        {"source_id": "statute:4857:m18", "sub": "1", "quote": M18_4}
    ]
    result = check(output)
    assert result.answer is not None
    assert result.answer.points[0].citations[0].ref == "4857 m.18"


def test_a_point_may_name_its_read_source_by_kunye_and_the_paragraph_is_still_checked() -> None:
    output = draft()
    output["points"][0]["citations"] = [
        {"source_id": "4857 m.18/4", "quote": M18_4},
        {"source_id": "4857 m.18/1", "quote": M18_4},
        {"source_id": "4857 m.19", "quote": M18_4},
    ]
    result = check(output)
    assert result.answer is not None
    cited = result.answer.points[0].citations
    assert [(c.source_id, c.ref) for c in cited] == [
        ("statute:4857:m18", "4857 m.18/4"),
        ("statute:4857:m18", "4857 m.18"),
    ]
    assert result.drops.citations == 1


def test_fallback_never_returns_informal_holding_rows() -> None:
    informal = rows()[0].model_copy(update={"condition": "Kıdem aranıyorsa"})
    fallback = not_answered(
        topic=TOPIC,
        facts=facts(False),
        rows=[informal],
        read=read(),
        applied_on=DAY,
        date_assumed=False,
        gap=GAP,
    )
    assert fallback.holding_map.rows == []


def test_the_expiry_day_is_not_a_valid_citation_date() -> None:
    expired = read()[0].model_copy(update={"valid_to": DAY})
    result = check_draft(
        DraftOutput.model_validate(draft()),
        topic=TOPIC,
        facts=facts(False),
        rows=rows(),
        read=[expired],
        applied_on=DAY,
        date_assumed=False,
    )
    assert result.answer is None
    assert result.drops.citations == result.drops.points == 1


def test_missing_info_citation_purpose_is_also_checked_for_formal_tense() -> None:
    output = draft()
    output["missing_info"][0]["citations"] = [
        {"source_id": "statute:4857:m18", "used_for": "Kıdem aranıyorsa"}
    ]
    assert progressive_in(DraftOutput.model_validate(output)) == ["aranıyorsa"]
    assert check(output).answer is None


@pytest.mark.parametrize(
    ("status", "has_rows", "expected"),
    [
        (
            "definite",
            True,
            {
                "critical_unknown": 6,
                "unread_source": 1,
                "unknown_holding": 1,
                "unsupported_headline": 1,
            },
        ),
        (
            "conditional",
            False,
            {
                "missing_conditions": 1,
                "no_verified_rows": 1,
                # Only the first MAX_BRANCHES critical facts must be a branch (task 29b-2).
                "uncovered_critical_facts": MAX_BRANCHES,
            },
        ),
    ],
)
def test_issue_counts_use_fixed_codes_while_feedback_keeps_details(
    status: str, has_rows: bool, expected: dict[str, int]
) -> None:
    private = "PRIVATE_SOURCE_12345678901"
    result = check_draft(
        DraftOutput.model_validate(draft(status, missing=False)),
        topic=TOPIC,
        facts=facts(False),
        rows=rows("unknown") if has_rows else [],
        read=read(),
        applied_on=DAY,
        date_assumed=False,
        unread=[private],
    )
    assert result.answer is None
    assert result.issue_counts == expected
    if status == "definite":
        assert private in " ".join(result.issues)
    assert private not in str(result.issue_counts)


@pytest.mark.parametrize(
    ("results", "blocked"),
    [
        ([], True),
        (["not_applicable"], True),
        (["not_applicable", "not_applicable"], True),
        (["not_applicable", "met"], False),
        (["not_applicable", "unknown"], False),
        (["unknown"], False),
        (["not_met"], False),
        (["met"], False),
    ],
)
def test_holding_applicability_controls_ordinary_draft(results: list[str], blocked: bool) -> None:
    verified = [r for value in results for r in rows(value)]
    result = check_draft(
        DraftOutput.model_validate(draft(headline_rows=tuple(range(1, len(results) + 1)))),
        topic=TOPIC,
        facts=facts(False),
        rows=verified,
        read=read(),
        applied_on=DAY,
        date_assumed=False,
    )
    assert (result.answer is None) is blocked
    if results and blocked:
        assert result.issue_counts == {"all_holdings_not_applicable": 1}
        fallback = not_answered(
            topic=TOPIC,
            facts=facts(False),
            rows=verified,
            read=read(),
            applied_on=DAY,
            date_assumed=False,
            gap=GAP,
        )
        assert fallback.holding_map.rows == verified
        assert all(m.fact_key is None for m in fallback.missing_info)
        assert fallback.read_sources.items[0].source_id == read()[0].source_id


def test_conditional_branch_with_invalid_quote_cannot_keep_its_consequence() -> None:
    output = draft()
    output["missing_info"][0]["citations"] = [
        {"source_id": "statute:4857:m18", "quote": "Okunmamış bir hüküm metni"}
    ]
    result = check(output)
    assert result.answer is None
    assert result.issue_counts["unsupported_branch"] == 1


def test_source_id_without_quote_cannot_support_a_claim() -> None:
    output = draft()
    output["points"][0]["citations"] = [{"source_id": "statute:4857:m18"}]
    result = check(output)
    assert result.answer is None
    assert result.drops.citations == 1


@pytest.mark.parametrize("omitted", [("sozlesme_turu",), ("isci_sayisi",)])
def test_conditional_rejects_omitted_critical_fact_keys(omitted: tuple[str, ...]) -> None:
    output = draft()
    # Only the first two critical unknown facts must be branches (task 29b-2).
    required = critical_unknown(TOPIC, facts(False))[:MAX_BRANCHES]
    assert len(required) == 2
    output["missing_info"] = [
        {"fact_key": key, "condition": key, "result": "Bilgi gerekmektedir."}
        for key in required
        if key not in omitted
    ]
    # Duplicates, null keys and known/unrelated keys cannot replace a missing critical key.
    output["missing_info"] += [output["missing_info"][0]] + [
        {"fact_key": key, "condition": "Ek bilgi", "result": "Bilgi gerekmektedir."}
        for key in (None, "kidem")
    ]
    # The branch on the known fact `kidem` drops first; the rest above two are the surplus.
    extra = len(output["missing_info"]) - 1 - MAX_BRANCHES
    result = check(output)
    assert result.answer is None
    # The padding makes more than two branches: the soft `too_many_branches` is raised as well.
    assert result.issue_counts == {
        "uncovered_critical_facts": len(omitted),
        "too_many_branches": extra,
    }
    assert all(key in " ".join(result.issues) for key in omitted)
    assert all(key not in str(result.issue_counts) for key in omitted)


@pytest.mark.parametrize("known", [False, True])
@pytest.mark.parametrize("no_facts", [False, True])
def test_conditional_coverage_uses_actual_critical_unknowns_only(
    known: bool, no_facts: bool
) -> None:
    topic = TOPIC.model_copy(update={"facts": [], "event_date_fact": None}) if no_facts else TOPIC
    case = facts(known)
    case = case.model_copy(
        update={
            "facts": [
                *case.facts,
                Fact(key="unrelated", label="Ek", value="x", status="known"),
                Fact(key="noncritical", label="Ek", status="unknown"),
            ]
        }
    )
    output = draft()
    output["missing_info"] = [
        {
            "fact_key": key,
            "condition": "Eksik bilgi",
            "result": "Okunan kaynaklarla sonuç belirlenememektedir.",
        }
        for key in [*critical_unknown(topic, case), None, *(["kidem"] if topic.facts else [])]
    ]
    result = check_draft(
        DraftOutput.model_validate(output),
        topic=topic,
        facts=case,
        rows=rows("unknown"),
        read=read(),
        applied_on=DAY,
        date_assumed=False,
        unread=["Okunamayan kaynak"],
        # The extra branches (a null key, an unrelated one) are cut by the last draft (29b-2).
        final=True,
    )
    assert result.issues == []
    assert result.answer is not None
    assert all(not item.citations for item in result.answer.missing_info)


def test_register_checks_generated_values_without_rewriting_user_or_source_text() -> None:
    original = "İşçi çalışıyor ve önceki dönemini bilmiyor"
    source = as_read_source(hit("statute:4857:m18", "4857 m.18", "4857 m.18", original))
    assert source is not None
    candidate = {
        **row("statute:4857:m18", original, "unknown"),
        "condition": "Önceki çalışma süresi belirsizdir",
        "fact_value": "Önceki dönem bilinmemektedir",
        "depends_on_facts": ["onceki_donem"],
    }
    case = facts(False)
    case.facts.append(Fact(key="verbatim", label="Özgün metin", value=original, status="known"))
    before = case.model_dump()
    verified, dropped, _, _ = verify_rows(
        HoldingDraft.model_validate({"rows": [candidate]}), [source], DAY, facts=case
    )
    assert dropped == {}
    output = DraftOutput.model_validate(draft())
    assert progressive_in(output, verified, case) == []
    for field in ("condition", "fact_value"):
        informal = verified[0].model_copy(update={field: "Olgu bilinmiyor"})
        assert progressive_in(output, [informal], case) == ["bilinmiyor"]
    assert case.model_dump() == before
    assert verified[0].condition_quote == verified[0].citation.quote == original
    assert source.passages[0].text == original


UNREVIEWED_M17 = "Bildirim şartına uymayan taraf tazminat ödemek zorundadır"


def read_with_unreviewed() -> list[ReadSource]:
    unreviewed = as_read_source(
        hit(
            "analyzed:4857:m.17:2003-06-10",
            "4857 m.17",
            "4857 m.17",
            UNREVIEWED_M17,
            review_status="analyzed",
            band="medium",
        )
    )
    assert unreviewed is not None
    return [*read(), unreviewed]


def check_with_unreviewed(points: list[dict]):  # type: ignore[no-untyped-def,type-arg]
    return check_draft(
        DraftOutput.model_validate(draft(points=points)),
        topic=TOPIC,
        facts=facts(False),
        rows=rows(),
        read=read_with_unreviewed(),
        applied_on=DAY,
        date_assumed=False,
    )


def test_a_point_is_marked_exactly_when_it_rests_on_an_unreviewed_source() -> None:
    approved = {"source_id": "statute:4857:m18", "sub": "1", "quote": M18_1}
    unreviewed = {"source_id": "analyzed:4857:m.17:2003-06-10", "quote": UNREVIEWED_M17}
    result = check_with_unreviewed(
        [
            {"text": "Onaylı kaynağa dayanan nokta.", "citations": [approved]},
            {"text": "Onaysız kaynağa dayanan nokta.", "citations": [unreviewed]},
            {"text": "İki kaynağa dayanan nokta.", "citations": [approved, unreviewed]},
        ]
    )

    assert result.answer is not None
    assert [p.unreviewed for p in result.answer.points] == [False, True, True]
    cited = [c for p in result.answer.points for c in p.citations]
    assert [(c.review_status, c.band) for c in cited] == [
        ("approved", None),
        ("analyzed", "medium"),
        ("approved", None),
        ("analyzed", "medium"),
    ]
    # two points on the approved source and the holding map row on it; two on the unreviewed
    counts = cited_by_status(result.answer)
    assert (counts.approved, counts.unreviewed) == (3, 2)
    listed = {i.ref: (i.review_status, i.band) for i in result.answer.read_sources.items}
    assert listed == {"4857 m.18": ("approved", None), "4857 m.17": ("analyzed", "medium")}


def test_an_unreviewed_source_that_was_not_read_is_not_cited_either() -> None:
    approved = {"source_id": "statute:4857:m18", "sub": "1", "quote": M18_1}
    not_read = {"source_id": "analyzed:5510:m.8:2008-10-01", "quote": UNREVIEWED_M17}
    wrong_quote = {"source_id": "analyzed:4857:m.17:2003-06-10", "quote": "Okunmamış bir metin"}
    result = check_with_unreviewed(
        [
            {"text": "Okunan kaynağa dayanan nokta.", "citations": [approved, not_read]},
            {"text": "Okunmamış kaynağa dayanan nokta.", "citations": [not_read]},
            {"text": "Kaynakta olmayan alıntıya dayanan nokta.", "citations": [wrong_quote]},
        ]
    )

    assert result.answer is not None
    assert [p.text for p in result.answer.points] == ["Okunan kaynağa dayanan nokta."]
    assert not result.answer.points[0].unreviewed
    assert (result.drops.citations, result.drops.points) == (3, 2)
    counts = cited_by_status(result.answer)
    assert (counts.approved, counts.unreviewed) == (2, 0)


@pytest.mark.parametrize("basis", [[], [0], [2], [1, 5]])
def test_a_headline_that_names_no_verified_holding_row_is_refused(basis: list[int]) -> None:
    output = draft()
    output["headline_rows"] = basis

    result = check(output)

    assert result.answer is None
    assert result.issue_counts == {"unsupported_headline": 1}
    assert any("headline_rows" in i for i in result.issues)


def test_a_headline_on_a_row_whose_source_was_not_read_is_refused() -> None:
    other = as_read_source(hit("statute:4857:m17", "4857 m.17", "4857 m.17", M18_1))
    assert other is not None

    result = check_draft(
        DraftOutput.model_validate(draft()),
        topic=TOPIC,
        facts=facts(False),
        rows=rows(),
        read=[other],
        applied_on=DAY,
        date_assumed=False,
    )

    assert result.answer is None
    assert result.issue_counts["unsupported_headline"] == 1


QUALIFIED = "İşçi hak kazanır. Ancak süre dolmuyorsa hak kazanamaz."


def informal_draft() -> dict:  # type: ignore[type-arg]
    output = draft()
    good = output["points"][0]
    cited = {**good["citations"][0], "used_for": "Kıdem aranıyor."}
    output["points"] = [
        good,
        {"text": QUALIFIED, "citations": good["citations"]},
        {"text": "Bildirim şartı aranmaktadır.", "citations": [cited]},
    ]
    output["missing_info"].append(
        {"fact_key": None, "condition": "Ek koşul vardır. Süre işliyorsa", "result": "Belirsizdir."}
    )
    output["reasoning_summary"] = (
        "Kıdem şartı 4857 s. Kanun m. 18 uyarınca aranmaktadır. Şart sağlanıyor."
    )
    return output


def test_the_register_feedback_names_the_informal_sentences() -> None:
    result = check(informal_draft())

    assert result.answer is None
    # The appended extra branch makes three: the soft `too_many_branches` is raised as well (29b-2).
    assert result.issue_counts == {"progressive_form": 4, "too_many_branches": 1}
    feedback = " ".join(result.issues)
    for sentence in (
        "Ancak süre dolmuyorsa hak kazanamaz.",
        "Kıdem aranıyor.",
        "Süre işliyorsa",
        "Şart sağlanıyor.",
    ):
        assert f"«{sentence}»" in feedback
    assert "«İşçi hak kazanır.»" not in feedback


def test_after_the_correction_an_entry_with_an_informal_sentence_drops_whole() -> None:
    result = check(informal_draft(), final=True)

    assert result.issues == []
    assert result.answer is not None
    # The qualified point would say the opposite of what it means without its second sentence.
    assert [p.text for p in result.answer.points] == ["Altı aylık kıdem şartı aranmaktadır."]
    assert None not in [m.fact_key for m in result.answer.missing_info]
    assert result.answer.holding_map.reasoning_summary == (
        "Kıdem şartı 4857 s. Kanun m. 18 uyarınca aranmaktadır."
    )
    assert (result.drops.sentences, result.drops.points, result.drops.branches) == (1, 2, 1)


@pytest.mark.parametrize(
    "text",
    [
        "4857 s. Kanun m. 18/1 uyarınca işçi çalışıyor.",
        "Bkz. md. 25 vb. hükümler aranıyor.",
        "Kanunun 2. fıkrası uygulanıyor.",
    ],
)
def test_the_sentence_splitter_does_not_cut_at_abbreviations_or_numbers(text: str) -> None:
    from agent.gate import progressive_sentences

    assert progressive_sentences([f"Hüküm açıktır. {text}"]) == [text]


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ("headline", "progressive_form"),
        ("reasoning_summary", "progressive_form"),
        ("critical_branch", "uncovered_critical_facts"),
        ("points", "no_verified_points"),
    ],
)
def test_after_the_correction_an_answer_that_loses_its_meaning_is_refused(
    change: str, code: str
) -> None:
    output = draft()
    if change == "critical_branch":
        output["missing_info"][0]["result"] = "Sonuç bellidir. Hüküm uygulanıyor."
    elif change == "points":
        output["points"][0]["text"] = "Kıdem aranmaktadır. Ancak süre dolmuyor."
    elif change == "headline":
        output[change] = "Dava açılamaz. Ancak kıdem şartı aranıyor."
    else:
        output[change] = "Sonuç belirsiz kalıyor."

    result = check(output, final=True)

    assert result.answer is None
    assert code in result.issue_counts


def test_after_the_correction_informal_text_outside_the_draft_is_still_refused() -> None:
    titled = facts(False).model_copy(update={"title": "Dava açılıyor"})

    result = check_draft(
        DraftOutput.model_validate(draft()),
        topic=TOPIC,
        facts=titled,
        rows=rows(),
        read=read(),
        applied_on=DAY,
        date_assumed=False,
        final=True,
    )

    assert result.answer is None
    assert result.issue_counts == {"progressive_form": 1}


ONLY_UNREVIEWED = "Cevabın dayandığı kaynakların tamamı onaysızdır (test)"


def test_an_answer_resting_only_on_unreviewed_sources_says_so_in_its_note() -> None:
    unreviewed = read_with_unreviewed()[1]
    holding = HoldingDraft.model_validate(
        {"rows": [row("analyzed:4857:m.17:2003-06-10", UNREVIEWED_M17)]}
    )
    on_unreviewed = verify_rows(holding, [unreviewed], DAY)[0]
    cited = {"source_id": "analyzed:4857:m.17:2003-06-10", "quote": UNREVIEWED_M17}
    for status, known in (("conditional", False), ("definite", True)):
        result = check_draft(
            DraftOutput.model_validate(
                draft(
                    status,
                    missing=not known,
                    points=[{"text": "Onaysız kaynağa dayanan nokta.", "citations": [cited]}],
                )
            ),
            topic=TOPIC,
            facts=facts(known),
            rows=on_unreviewed,
            read=[unreviewed],
            applied_on=DAY,
            date_assumed=False,
        )

        assert result.answer is not None
        assert ONLY_UNREVIEWED in result.answer.status_note


def test_an_answer_resting_partly_on_approved_sources_has_no_unreviewed_note() -> None:
    unreviewed = {"source_id": "analyzed:4857:m.17:2003-06-10", "quote": UNREVIEWED_M17}

    result = check_with_unreviewed(
        [{"text": "Onaysız kaynağa dayanan nokta.", "citations": [unreviewed]}]
    )

    assert result.answer is not None
    assert result.answer.points[0].unreviewed
    assert ONLY_UNREVIEWED not in result.answer.status_note


def test_an_unknown_fact_row_gives_a_branch_for_the_first_critical_unknowns() -> None:
    holding = HoldingDraft.model_validate(
        {
            "rows": [
                {**row("statute:4857:m18", M18_1, "met"), "fact_value": "işçi sayısı bilinmiyor"}
            ]
        }
    )
    verified = verify_rows(holding, read(), DAY)[0]
    required = critical_unknown(TOPIC, facts(False))
    output = draft()

    def gate(branches: list[dict]):  # type: ignore[no-untyped-def,type-arg]
        return check_draft(
            DraftOutput.model_validate({**output, "missing_info": branches}),
            topic=TOPIC,
            facts=facts(False),
            rows=verified,
            read=read(),
            applied_on=DAY,
            date_assumed=False,
        )

    assert [r.result for r in verified] == ["unknown"]
    answer = gate(output["missing_info"]).answer
    assert answer is not None
    assert [m.fact_key for m in answer.missing_info] == required[:MAX_BRANCHES]
    assert answer.holding_map.rows[0].fact_value == "işçi sayısı bilinmemektedir"
    for key in required[:MAX_BRANCHES]:
        left_out = [m for m in output["missing_info"] if m["fact_key"] != key]
        assert gate(left_out).issue_counts == {"uncovered_critical_facts": 1}


def test_a_headline_on_inapplicable_rows_only_is_refused() -> None:
    both = [*rows("not_applicable"), *rows("met")]
    for basis, refused in (([1], True), ([1, 2], False), ([2], False)):
        output = draft()
        output["headline_rows"] = basis
        result = check_draft(
            DraftOutput.model_validate(output),
            topic=TOPIC,
            facts=facts(False),
            rows=both,
            read=read(),
            applied_on=DAY,
            date_assumed=False,
        )
        assert ("unsupported_headline" in result.issue_counts) is refused


@pytest.mark.parametrize(("result", "refused"), [("met", False), ("not_met", False)])
def test_a_definite_headline_names_a_met_or_not_met_row(result: str, refused: bool) -> None:
    both = [*rows("not_applicable"), *rows(result)]
    for basis, expected in (([1], True), ([1, 2], refused)):
        output = draft("definite", missing=False)
        output["headline_rows"] = basis
        gate = check_draft(
            DraftOutput.model_validate(output),
            topic=TOPIC,
            facts=facts(True),
            rows=both,
            read=read(),
            applied_on=DAY,
            date_assumed=False,
        )
        assert ("unsupported_headline" in gate.issue_counts) is expected
        assert (gate.answer is None) is expected


def invented_branch() -> dict:  # type: ignore[type-arg]
    output = draft()
    output["missing_info"].append(
        {"fact_key": "fesih_bildirim_tarihi", "condition": "Ek koşul", "result": "Belirsizdir."}
    )
    return output


def test_a_branch_key_outside_the_template_is_refused_with_the_keys_allowed() -> None:
    result = check(invented_branch())

    assert result.answer is None
    # The invented branch is a third one: the soft `too_many_branches` is raised as well (29b-2).
    assert result.issue_counts == {"unknown_fact_key": 1, "too_many_branches": 1}
    feedback = " ".join(result.issues)
    assert "fesih_bildirim_tarihi" in feedback and "bildirim_tarihi, onceki_donem" in feedback


def test_after_the_correction_a_branch_key_outside_the_template_drops_its_branch() -> None:
    result = check(invented_branch(), final=True)

    assert result.issues == []
    assert result.answer is not None
    assert "fesih_bildirim_tarihi" not in [m.fact_key for m in result.answer.missing_info]
    assert result.drops.branches == 1


def test_the_fallback_says_when_its_rows_rest_only_on_unreviewed_sources() -> None:
    from agent.gate import ONLY_UNREVIEWED as NOTE

    unreviewed = read_with_unreviewed()[1]
    holding = HoldingDraft.model_validate(
        {"rows": [row("analyzed:4857:m.17:2003-06-10", UNREVIEWED_M17)]}
    )

    def fallback(verified: list[HoldingRow], sources: list[ReadSource]):  # type: ignore[no-untyped-def]
        return not_answered(
            topic=TOPIC,
            facts=facts(False),
            rows=verified,
            read=sources,
            applied_on=DAY,
            date_assumed=False,
            gap=GAP,
        )

    only = fallback(verify_rows(holding, [unreviewed], DAY)[0], [unreviewed])
    approved = fallback(rows(), read())

    assert NOTE in only.status_note
    assert NOTE not in approved.status_note


# Task 26b: the answer of a bilgi question is `general`.


def rule_rows() -> list[HoldingRow]:
    """The map of rules of a bilgi question: rows applied to no case."""
    rules = RuleMapDraft.model_validate(
        {
            "rows": [
                {"source_id": "statute:4857:m18", "condition": "Kıdem", "condition_quote": M18_1}
            ]
        }
    )
    return verify_rows(rules.as_holding(), read(), DAY)[0]


def general(**changes: Any) -> dict[str, Any]:
    output = draft(
        "general", missing=False, headline="İşe iade için altı aylık kıdem şartı aranır."
    )
    return output | changes


def check_general(
    output: dict[str, Any],
    *,
    final: bool = False,
    unread: Sequence[str] = (),
    topic: Topic = TOPIC,
    given: CaseFacts | None = None,
    sources: list[ReadSource] | None = None,
) -> GateResult:
    return check_draft(
        DraftOutput.model_validate(output),
        topic=topic,
        facts=given or facts(False),
        rows=rule_rows(),
        read=read() if sources is None else sources,
        applied_on=DAY,
        date_assumed=True,
        unread=unread,
        final=final,
        question_type="bilgi",
    )


def test_a_general_draft_becomes_a_general_answer_with_no_case_in_it() -> None:
    kidem = get_topic("kidem_ihbar")
    no_facts = build_facts(
        kidem,
        IntakeOutput.model_validate({"topic": "kidem_ihbar", "title": "t", "facts": []}),
        None,
        question="",
        today=DAY,
    )
    assert critical_unknown(kidem, no_facts) and kidem.calculations

    result = check_general(general(), topic=kidem, given=no_facts)

    assert result.issues == []
    answer = result.answer
    assert answer is not None
    assert (answer.status, answer.question_type) == ("general", "bilgi")
    # No branch is required for the unknown critical facts; no chip, no calculation for them.
    assert answer.missing_info == [] and answer.fact_chips == [] and answer.calculations == []
    assert answer.status_note == f"{GENERAL_NOTE} {DATE_ASSUMED_NOTE}"
    # Task 29b-2: no holding map in a general answer.
    assert answer.holding_map.rows == []


def test_a_general_answer_shows_only_the_scope_the_user_gave() -> None:
    answer = check_general(general()).answer

    assert answer is not None
    assert [(c.fact_key, c.status) for c in answer.fact_chips] == [("kidem", "known")]


def test_a_general_answer_keeps_what_varies_with_the_case_as_verified_branches() -> None:
    branch = {
        "fact_key": "isci_sayisi",
        "condition": "İşyerinde otuz veya daha fazla işçi çalışmakta ise",
        "result": "İş güvencesi hükümleri uygulanır.",
        "citations": [{"source_id": "statute:4857:m18", "quote": M18_1}],
    }

    answer = check_general(general(missing_info=[branch])).answer

    assert answer is not None and [m.fact_key for m in answer.missing_info] == ["isci_sayisi"]
    assert answer.missing_info[0].citations[0].quote == M18_1


ENTRY_QUESTION = (
    "5.6.2005 tarihinde işe başlayan kişi yaşlılık aylığı nedeniyle kıdem tazminatını hangi "
    "koşullarla alır"
)


def test_a_general_answer_drops_a_branch_on_the_date_the_question_gives() -> None:
    """Task 154d (IB-009 live): the first insurance date is given (the entry date of the
    question); a branch "if it is after 30.4.2008, 5510 m.28" states a rule the case does not fall
    under. It drops; a branch on what the question leaves open stays."""
    kidem = get_topic("kidem_ihbar")
    given = build_facts(
        kidem,
        IntakeOutput.model_validate(
            {
                "topic": "kidem_ihbar",
                "title": "t",
                "facts": [
                    {"key": "ilk_sigortalilik_tarihi", "value": "5.6.2005", "status": "known"}
                ],
            }
        ),
        None,
        question=ENTRY_QUESTION,
        today=DAY,
    )
    cited = [{"source_id": "statute:4857:m18", "quote": M18_1}]
    regime = {
        "fact_key": "ilk_sigortalilik_tarihi",
        "condition": "İlk sigortalılık 30/4/2008 tarihinden sonra ise",
        "result": "Başka bir hükmün gün şartı uygulanır.",
        "citations": cited,
    }
    open_branch = {
        "fact_key": "hizmet_suresi",
        "condition": "Çalışma süresi bir yıldan az ise",
        "result": "Kıdem tazminatı doğmaz.",
        "citations": cited,
    }

    result = check_general(general(missing_info=[regime, open_branch]), topic=kidem, given=given)

    assert result.answer is not None
    assert [m.fact_key for m in result.answer.missing_info] == ["hizmet_suresi"]
    assert result.drops.known == 1


def test_a_conditional_answer_drops_a_branch_on_a_known_fact_while_another_stays() -> None:
    known_branch = {
        "fact_key": "kidem",
        "condition": "Kıdem altı aydan az ise",
        "result": "İş güvencesi uygulanmaz.",
    }
    output = draft()
    output["missing_info"] = [known_branch, *output["missing_info"]]

    result = check(output)

    assert result.answer is not None
    assert "kidem" not in [m.fact_key for m in result.answer.missing_info]
    assert result.drops.known == 1


def test_a_conditional_answer_whose_every_branch_is_on_a_known_fact_is_judged_as_written() -> None:
    """A conditional answer must say what it depends on: with no other branch, the branches on
    known facts stay (the answer is not lost to a branch it wrote too many)."""
    output = draft()
    output["missing_info"] = [
        {"fact_key": "kidem", "condition": "Kıdem altı aydan az ise", "result": "Uygulanmaz."}
    ]

    result = check(output, known=True)

    assert result.answer is not None
    assert [m.fact_key for m in result.answer.missing_info] == ["kidem"]
    assert result.drops.known == 0


@pytest.mark.parametrize(
    "headline",
    [
        "Somut olayda işçi sayısı bilinmediğinden sonuç belirlenememektedir.",
        "Olgular bilinmediğinden kıdem şartının sağlanıp sağlanmadığı söylenemez.",
        "İşçi sayısı belirtilmediğinden dava hakkı belirlenememektedir.",
        "Eksik bilgiler nedeniyle sonuç olguya göre belirlenememektedir.",
    ],
)
def test_a_case_framed_headline_is_refused_once_then_the_corrected_one_passes(
    headline: str,
) -> None:
    refused = check_general(general(headline=headline))

    assert refused.answer is None
    assert refused.issue_counts == {"case_framed_headline": 1}
    assert check_general(general(), final=True).answer is not None


@pytest.mark.parametrize(
    "headline",
    [
        "İşe iade için altı aylık kıdem şartı aranır.",
        # A rule that something cannot be set below a floor is no case frame.
        "Prime esas kazanç asgari ücretin altında belirlenememektedir.",
    ],
)
def test_a_headline_that_states_the_rule_is_no_case_frame(headline: str) -> None:
    assert not case_framed(headline)


def test_the_status_must_match_the_question_type() -> None:
    as_case = check_general(general(status="conditional"))
    as_rule = check(general())

    assert as_case.answer is None and "status_type" in as_case.issue_counts
    assert as_rule.answer is None and "status_type" in as_rule.issue_counts


def test_md25_holds_for_a_general_answer() -> None:
    """No citation of a source not read, the quote is checked, and an unread required source is
    named in the note."""
    unread_source = general(
        points=[
            {
                "text": "Kural.",
                "citations": [{"source_id": "statute:4857:m99", "quote": M18_1}],
            }
        ]
    )
    wrong_quote = general(
        points=[
            {
                "text": "Kural.",
                "citations": [{"source_id": "statute:4857:m18", "quote": "kanunda yazmayan söz"}],
            }
        ]
    )

    for output in (unread_source, wrong_quote):
        result = check_general(output)
        assert result.answer is None and result.drops.citations == 1
        assert "no_verified_points" in result.issue_counts
    noted = check_general(general(), unread=["1475 m.14"]).answer
    assert noted is not None
    assert noted.status_note.endswith("Okunamayan kaynaklar bulunmaktadır: 1475 m.14.")


def test_the_fallback_of_a_bilgi_question_names_no_missing_fact_of_a_case() -> None:
    answer = not_answered(
        topic=TOPIC,
        facts=facts(False),
        rows=rule_rows(),
        read=read(),
        applied_on=DAY,
        date_assumed=False,
        gap=GAP,
        question_type="bilgi",
    )

    assert (answer.status, answer.question_type) == ("conditional", "bilgi")
    assert answer.source_gap is not None
    assert all(c.status != "unknown" for c in answer.fact_chips)
    assert "Eksik bilgiler" not in answer.status_note


# Task 26d: the condition/procedure rule and the required citation.

M18_4_POINT: dict[str, Any] = {
    "text": "Süreler birleştirilerek hesap edilir.",
    "citations": [{"source_id": "statute:4857:m18", "sub": "4", "quote": M18_4}],
}
M18_1_POINT: dict[str, Any] = {
    "text": "Altı aylık kıdem şartı aranmaktadır.",
    "citations": [{"source_id": "statute:4857:m18", "sub": "1", "quote": M18_1}],
}


def aspect_rows() -> list[HoldingRow]:
    """Row 1 a condition (m.18/1), row 2 a procedure (m.18/4)."""
    holding = HoldingDraft.model_validate(
        {
            "rows": [
                row("statute:4857:m18", M18_1, "met", sub="1", aspect="kosul"),
                row("statute:4857:m18", M18_4, "met", sub="4", aspect="usul"),
            ]
        }
    )
    return verify_rows(holding, read(), DAY)[0]


def check_aspects(
    output: dict[str, Any],
    aspects: Sequence[str],
    *,
    final: bool = False,
    must_cite: Sequence[str] = (),
    cite_groups: dict[str, str] | None = None,
) -> GateResult:
    return check_draft(
        DraftOutput.model_validate(output),
        topic=TOPIC,
        facts=facts(False),
        rows=aspect_rows(),
        read=read(),
        applied_on=DAY,
        date_assumed=False,
        final=final,
        asked_aspects=aspects,
        must_cite=must_cite,
        cite_groups=cite_groups,
    )


def test_a_kosul_question_refuses_a_usul_row_as_the_headline_basis_then_drops_it() -> None:
    first = check_aspects(draft(headline_rows=(2,)), ["kosul"])

    assert first.answer is None and first.issue_counts.get("usul_headline") == 1
    assert any("usul satırı (2)" in i for i in first.issues)
    # The last draft: the usul row no longer counts; with a condition row left the answer stands.
    last = check_aspects(draft(headline_rows=(1, 2)), ["kosul"], final=True)
    assert last.answer is not None and last.drops.usul == 1
    # Left with the usul row alone, the headline has no basis, as any unsupported headline, but
    # the trace names why: it rested on usul rows only.
    alone = check_aspects(draft(headline_rows=(2,)), ["kosul"], final=True)
    assert alone.answer is None and alone.issue_counts.get("usul_headline_final") == 1
    assert "unsupported_headline" not in alone.issue_counts
    # A final headline with no basis of any kind is still `unsupported_headline`.
    none = check_aspects(draft(headline_rows=(9,)), ["kosul"], final=True)
    assert none.answer is None and "unsupported_headline" in none.issue_counts
    assert "usul_headline_final" not in none.issue_counts


def test_a_kosul_question_refuses_a_point_on_usul_quotes_alone_then_drops_it() -> None:
    output = draft(points=[M18_1_POINT, M18_4_POINT])

    first = check_aspects(output, ["kosul", "sure"])
    assert first.answer is None and first.issue_counts.get("usul_point") == 1
    assert any("yalnız usul satırlarının alıntısına" in i and ": 2." in i for i in first.issues)

    last = check_aspects(output, ["kosul", "sure"], final=True)
    assert last.answer is not None
    assert [p.text for p in last.answer.points] == [M18_1_POINT["text"]]
    assert last.drops.usul == 1 and last.drops.points == 1
    # The row stays in the holding map, labelled.
    assert [r.aspect for r in last.answer.holding_map.rows] == ["kosul", "usul"]


def test_a_point_on_a_usul_and_a_kosul_quote_is_not_usul_alone() -> None:
    both = {**M18_4_POINT, "citations": M18_4_POINT["citations"] + M18_1_POINT["citations"]}

    result = check_aspects(draft(points=[both]), ["kosul"])

    assert result.answer is not None and result.issues == []


@pytest.mark.parametrize("aspects", [["kosul", "usul"], ["usul"], [], ["sure"]])
def test_the_usul_rule_is_off_when_the_procedure_is_asked_or_no_condition_is(
    aspects: list[str],
) -> None:
    result = check_aspects(draft(headline_rows=(2,), points=[M18_4_POINT]), aspects)

    assert result.issues == []
    assert result.answer is not None and result.drops.usul == 0


def test_a_required_source_not_cited_is_corrected_once_then_the_answer_passes() -> None:
    first = check_aspects(draft(), [], must_cite=["4857 m.18", "5510 m.11"])

    assert first.answer is None and first.issue_counts == {"uncited_required": 1}
    assert any("5510 m.11" in i and "4857 m.18" not in i for i in first.issues)
    # Refused for that alone, the answer is kept in case the correction fails.
    assert first.kept is not None and first.uncited == ["5510 m.11"]

    last = check_aspects(draft(), [], must_cite=["4857 m.18", "5510 m.11"], final=True)
    assert last.answer is not None and last.issues == []
    assert last.uncited == ["5510 m.11"]


def test_a_required_source_cited_at_a_paragraph_counts_and_asks_nothing() -> None:
    result = check_aspects(draft(), [], must_cite=["4857 m.18"])

    assert result.answer is not None and result.uncited == [] and result.kept is None


# Task 26e: required sources of one group are alternatives; one cited is enough.
GROUP = {"4857 m.24": "fesih_hakli_neden", "4857 m.25": "fesih_hakli_neden"}


def test_a_group_none_of_whose_sources_is_cited_is_corrected_once_then_listed_whole() -> None:
    refs = ["4857 m.24", "4857 m.25"]

    first = check_aspects(draft(), [], must_cite=refs, cite_groups=GROUP)

    assert first.answer is None and first.issue_counts == {"uncited_required": 1}
    assert any("4857 m.24 veya 4857 m.25" in i for i in first.issues)
    assert first.kept is not None and first.uncited == refs

    last = check_aspects(draft(), [], must_cite=refs, cite_groups=GROUP, final=True)
    assert last.answer is not None and last.issues == []
    assert last.uncited == refs


def test_one_cited_source_of_a_group_satisfies_the_group() -> None:
    groups = {"4857 m.18": "g", "5510 m.11": "g"}

    result = check_aspects(draft(), [], must_cite=["4857 m.18", "5510 m.11"], cite_groups=groups)

    assert result.answer is not None and result.uncited == [] and result.kept is None


def test_uncited_required_keeps_lone_sources_apart_from_groups() -> None:
    refs = ["4857 m.17", "4857 m.24", "4857 m.25"]

    assert uncited_required(refs, [], GROUP) == refs
    assert cite_sets(refs, GROUP) == [["4857 m.17"], ["4857 m.24", "4857 m.25"]]


def test_an_answer_refused_for_a_hard_issue_keeps_nothing() -> None:
    result = check_aspects(draft(headline="Dava açılıyor."), [], must_cite=["5510 m.11"])

    assert result.answer is None and result.kept is None


# Task 154b: the answer names the institution in the lawyer's term, not the statute's
# cross-reference; a soft issue, asked once.
CROSS_REFERENCE = "İşverenin 17. maddenin II numaralı bendi dışındaki feshinde kıdem doğar."
LAWYER = "İşverenin haklı sebebe dayanmayan feshinde (haksız fesih) kıdem tazminatı doğar."


def _point(text: str) -> dict[str, Any]:
    cited = [{"source_id": "statute:4857:m18", "sub": "1", "quote": M18_1}]
    return {"text": text, "citations": cited}


@pytest.mark.parametrize(
    ("text", "found"),
    [
        (CROSS_REFERENCE, ["numaralı bendi dışındaki"]),
        ("Ceza (a) bendi uyarınca verilir.", ["(a) bendi uyarınca"]),
        ("Fesih (II) bendi dışındaki bir sebebe dayanır.", ["(ıı) bendi dışındaki"]),
        # A precise citation in the text is no copy (review of 154b).
        (
            "5510 sayılı Kanunun 4 üncü maddesinin birinci fıkrasının (a) bendi kapsamındaki "
            "sigortalı",
            [],
        ),
        # The lawyer's term, and an article cited as a künye, are no cross-reference.
        (LAWYER, []),
        ("Ceza 5510 m.102/1-a uyarınca bir asgari ücrettir.", []),
        # What the text quotes is the source's words.
        ('Kanun "17 nci maddesinin II numaralı bendinde gösterilen" sebepleri ayırır.', []),
        ("Kanun ‘II numaralı bendi dışında’ diye yazar.", []),
        ("Kanun 'II numaralı bendi dışında' diye yazar.", []),
        ("Kanun “II numaralı bendi dışında” diye yazar.", []),
        # The apostrophe of a suffix opens no quote.
        (
            "m.24'te ve m.25'te II numaralı bendi dışındaki hal",
            ["numaralı bendi dışındaki"],
        ),
        ("m.24’te ve m.25’te II numaralı bendi dışındaki hal", ["numaralı bendi dışındaki"]),
    ],
)
def test_the_cross_reference_wording_is_found_in_the_answer_s_own_text(
    text: str, found: list[str]
) -> None:
    output = DraftOutput.model_validate(draft(points=[_point(text)]))
    assert cross_references(output) == found


def test_the_cross_reference_is_looked_for_in_the_headline_points_and_branches_only() -> None:
    in_branch = draft(headline=CROSS_REFERENCE)
    in_branch["missing_info"][0]["result"] = (
        "Kanunun 25 inci maddesinin II numaralı bendi uygulanır."
    )
    found = cross_references(DraftOutput.model_validate(in_branch))
    assert found == ["numaralı bendi dışındaki", "numaralı bendi uygulanır"]
    # A citation's quote and its purpose are the source's words and the model's label.
    quoted = draft()
    quoted["points"][0]["citations"][0]["used_for"] = "II numaralı bendi dışındaki fesih"
    quoted["reasoning_summary"] = "Kanunun II numaralı bendi dışındaki fesih kıdem doğurur."
    assert cross_references(DraftOutput.model_validate(quoted)) == []


def test_a_cross_reference_asks_one_correction_and_never_costs_the_answer() -> None:
    first = check(draft(points=[_point(CROSS_REFERENCE)]))

    assert first.answer is None
    assert first.issue_counts == {"statute_cross_reference": 1}
    assert any("numaralı bendi dışındaki" in i and "terim" in i for i in first.issues)
    # Refused for that alone: the answer is kept in case the correction fails.
    assert first.kept is not None
    # The corrected (final) draft is not asked again: the answer stands as it is.
    last = check(draft(points=[_point(CROSS_REFERENCE)]), final=True)
    assert last.answer is not None and last.issues == []


def test_the_lawyer_s_term_passes_the_gate() -> None:
    result = check(draft(points=[_point(LAWYER)]))
    assert result.answer is not None and result.issues == []


# Task 154c: the answer states no other number than the computation.

CALC_TODAY = date(2026, 10, 28)


def _calc(computed: bool = True) -> CaseCalc:
    found = (
        [
            Alternative("5510 m.Geçici 9", (("prim_gunu", 7000),)),
            Alternative("5510 m.Geçici 9", (("sigortalilik_yili", 25), ("prim_gunu", 4500))),
        ]
        if computed
        else []
    )
    calc = compute(found, CaseInputs(start=date(2006, 2, 1), days=5800), CALC_TODAY)
    assert calc is not None
    return calc


def check_calc(output: dict[str, Any], calc: CaseCalc, *, final: bool = False) -> GateResult:
    return check_draft(
        DraftOutput.model_validate(output),
        topic=TOPIC,
        facts=facts(False),
        rows=rows(),
        read=read(),
        applied_on=DAY,
        date_assumed=False,
        final=final,
        calc=calc,
        question="İşe giriş tarihim 1.2.2006, ödenmiş 5800 gün prim var.",
        today=CALC_TODAY,
    )


def test_the_computed_numbers_pass_and_the_calculation_is_in_the_answer() -> None:
    calc = _calc()
    result = check_calc(
        draft(
            points=[
                _point("Eksik prim günü 1.200 gündür; en erken tarih 28.02.2030'dur."),
                _point("25 yıllık süre 01.02.2031 tarihinde dolmaktadır."),
            ]
        ),
        calc,
    )

    assert result.issues == []
    assert result.answer is not None
    assert result.answer.calculations[0] == calc.calculation
    # The template's calculation needs follow.
    assert [c.title for c in result.answer.calculations[1:]] == [
        c.title for c in TOPIC.calculations
    ]


def test_a_different_number_of_missing_days_is_corrected() -> None:
    result = check_calc(draft(points=[_point("Eksik prim günü 1.300 gündür.")]), _calc())

    assert result.answer is None and result.kept is None
    assert result.issue_counts["calculation_mismatch"] == 1
    assert "1.300 gün" in result.issues[0] and "1.200" in result.issues[0]


def test_a_different_earliest_date_is_corrected() -> None:
    result = check_calc(
        draft(headline="En erken 01.03.2030 tarihinde ayrılabilirsiniz.", points=[_point("x.")]),
        _calc(),
    )

    assert result.answer is None
    assert result.issue_counts["calculation_mismatch"] == 1
    assert "01.03.2030" in result.issues[0] and "28.02.2030" in result.issues[0]


def test_the_last_draft_loses_the_point_with_a_wrong_number() -> None:
    result = check_calc(
        draft(points=[_point("Eksik prim günü 1.300 gündür."), _point("Kıdem şartı aranır.")]),
        _calc(),
        final=True,
    )

    assert result.answer is not None
    assert [p.text for p in result.answer.points] == ["Kıdem şartı aranır."]
    assert result.drops.points == 1


def test_the_last_draft_with_a_wrong_headline_is_refused() -> None:
    result = check_calc(
        draft(headline="Eksik prim günü 900 gündür.", points=[_point("Kıdem şartı aranır.")]),
        _calc(),
        final=True,
    )

    assert result.answer is None
    assert "calculation_mismatch" in result.issue_counts


def test_with_nothing_computed_no_number_is_guessed() -> None:
    calc = _calc(computed=False)
    result = check_calc(draft(points=[_point("Yaklaşık 1.200 gün daha prim gerekir.")]), calc)

    assert result.answer is None
    assert "hesap yapılamamıştır" in result.issues[0]


def test_the_fallback_keeps_the_computation() -> None:
    calc = _calc()
    answer = not_answered(
        topic=TOPIC,
        facts=facts(False),
        rows=rows(),
        read=read(),
        applied_on=DAY,
        date_assumed=False,
        gap=GAP,
        calc=calc,
    )

    assert answer.calculations == [calc.calculation]


# Task 29b-3: the answer states no other TL amount than the amount computation.

AMOUNT_QUESTION = (
    "3 yıl çalışan işçiyi 10.10.2026'da bildirimsiz çıkardım, ihbar tazminatı ne kadar"
)


def _amount_calc(wage: str | None = "40.000 TL") -> CaseCalc:
    kidem = get_topic("kidem_ihbar")
    given = {"fesih_tarihi": "10.10.2026", "hizmet_suresi": "3 yıl", "ucret": wage}
    amounts_facts = CaseFacts(
        title="t",
        facts=[
            Fact(key=f.key, label=f.label, value=v, status="known")
            if (v := given.get(f.key))
            else Fact(key=f.key, label=f.label, status="unknown")
            for f in kidem.facts
        ],
        event_date=date(2026, 10, 10),
    )
    calc = amount_calculation(
        topic=kidem,
        question=AMOUNT_QUESTION,
        facts=amounts_facts,
        question_type="olay",
        asked_aspects=["tutar"],
    )
    assert calc is not None
    return calc


def check_amount(output: dict[str, Any], calc: CaseCalc, *, final: bool = False) -> GateResult:
    return check_draft(
        DraftOutput.model_validate(output),
        topic=TOPIC,
        facts=facts(False),
        rows=rows(),
        read=read(),
        applied_on=DAY,
        date_assumed=False,
        final=final,
        calc=calc,
        question=AMOUNT_QUESTION,
        today=date(2026, 12, 14),
    )


def test_the_engines_amounts_and_the_users_own_wage_pass() -> None:
    result = check_amount(
        draft(
            headline="İhbar tazminatı 56.000,00 TL brüttür.",
            points=[
                _point("Aylık brüt ücret 40.000 TL, bildirim süresi 6 haftadır; damga 425,04 TL.")
            ],
        ),
        _amount_calc(),
    )

    assert result.issues == []


def test_another_tl_amount_is_corrected_with_the_engines_result() -> None:
    result = check_amount(
        draft(headline="İhbar tazminatı yaklaşık 18.666,67 TL'dir.", points=[_point("x.")]),
        _amount_calc(),
    )

    assert result.answer is None
    assert result.issue_counts["calculation_mismatch"] == 1
    assert "18.666,67 TL" in result.issues[0] and "56.000,00 TL" in result.issues[0]


def test_an_amount_that_only_a_source_passage_has_is_not_free() -> None:
    # 41.828,42 TL: a ceiling of an old period, in a passage the model read (not the engine's).
    passage = Passage(char_start=None, text="Kıdem tazminatı tavanı 41.828,42 TL idi.")
    source = [s.model_copy(update={"passages": [*s.passages, passage]}) for s in read()]
    result = check_draft(
        DraftOutput.model_validate(
            draft(
                headline="İhbar tazminatı 56.000,00 TL; tavan 41.828,42 TL.", points=[_point("x.")]
            )
        ),
        topic=TOPIC,
        facts=facts(False),
        rows=rows(),
        read=source,
        applied_on=DAY,
        date_assumed=False,
        final=False,
        calc=_amount_calc(),
        question=AMOUNT_QUESTION,
        today=date(2026, 12, 14),
    )

    assert result.answer is None
    assert result.issue_counts["calculation_mismatch"] == 1
    assert "41.828,42 TL" in result.issues[0]


def test_without_the_wage_no_tl_amount_is_written() -> None:
    result = check_amount(
        draft(points=[_point("İhbar tazminatı 56.000 TL tutarındadır.")]), _amount_calc(wage=None)
    )

    assert result.answer is None
    assert "hesap yapılamamıştır" in result.issues[0]


def test_the_last_draft_loses_the_sentence_with_a_wrong_amount() -> None:
    result = check_amount(
        draft(points=[_point("Tutar 10.000 TL'dir."), _point("Süre altı haftadır.")]),
        _amount_calc(),
        final=True,
    )

    assert result.answer is not None
    assert [p.text for p in result.answer.points] == ["Süre altı haftadır."]


def test_the_computed_amount_replaces_the_templates_need_of_it() -> None:
    kidem = get_topic("kidem_ihbar")
    calc = _amount_calc()

    titles = [c.title for c in calculations_of(kidem, "olay", calc)]

    assert titles == ["İhbar tazminatı tutarı", "Kıdem tazminatı"]


# Task 29b-2: assumptions, the two-branch limit, "önemli farklar".


def assumed_all() -> list[Assumption]:
    """Every critical fact the case leaves unknown, assumed at an ordinary value."""
    return [
        Assumption(key, TOPIC.fact(key).label, f"{key} olağan değerindedir.")  # type: ignore[union-attr]
        for key in critical_unknown(TOPIC, facts(False))
    ]


def check_assumed(
    output: dict,  # type: ignore[type-arg]
    assumptions: list[Assumption],
    *,
    result: str = "met",
    assumed_rows: tuple[tuple[str, str], ...] = (),
    final: bool = False,
) -> GateResult:
    return check_draft(
        DraftOutput.model_validate(output),
        topic=TOPIC,
        facts=facts(False),
        rows=rows(result),
        read=read(),
        applied_on=DAY,
        date_assumed=False,
        final=final,
        assumptions=assumptions,
        assumed_rows=assumed_rows,
    )


def stated(assumptions: list[Assumption]) -> list[dict[str, str]]:
    return [{"key": a.key, "text": a.value} for a in assumptions]


def test_a_definite_answer_rests_on_a_listed_assumption_and_states_it() -> None:
    listed = assumed_all()
    output = {**draft("definite", missing=False), "assumptions": stated(listed)}

    result = check_assumed(output, listed)

    assert result.issues == []
    answer = result.answer
    assert answer is not None and answer.status == "definite"
    assert [a.key for a in answer.assumptions] == [a.key for a in listed]
    assert answer.assumptions[0].label == listed[0].label
    assert answer.status_note == "Verdiğiniz bilgilere ve cevapta belirtilen varsayımlara göre."


def test_a_definite_answer_with_an_unknown_fact_outside_the_list_is_still_refused() -> None:
    listed = assumed_all()[:-1]
    output = {**draft("definite", missing=False), "assumptions": stated(listed)}

    result = check_assumed(output, listed)

    assert result.answer is None
    assert result.issue_counts == {"critical_unknown": 1}


def test_a_definite_answer_never_hides_the_assumptions_it_rests_on() -> None:
    listed = assumed_all()
    output = draft("definite", missing=False)

    refused = check_assumed(output, listed)
    assert refused.answer is None and "assumption_missing" in refused.issue_counts

    # The last draft shows every assumption listed, so the certainty is never bare.
    last = check_assumed(output, listed, final=True)
    assert last.answer is not None
    assert [a.key for a in last.answer.assumptions] == [a.key for a in listed]


def test_an_assumption_the_list_does_not_have_is_dropped() -> None:
    listed = assumed_all()
    invented = {"key": "uydurma", "text": "Uydurma varsayım."}
    output = {**draft("definite", missing=False), "assumptions": [invented, *stated(listed)]}

    answer = check_assumed(output, listed).answer

    assert answer is not None and [a.key for a in answer.assumptions] == [a.key for a in listed]


def test_a_row_unknown_for_an_assumed_fact_alone_does_not_stop_a_definite_answer() -> None:
    listed = assumed_all()
    output = {**draft("definite", missing=False), "assumptions": stated(listed)}
    the_row = rows("unknown")[0].model_copy(update={"depends_on_facts": [listed[0].key]})
    key = (the_row.citation.source_id, " ".join(the_row.condition_quote.casefold().split()))
    # The headline rests on a met row; a second row, on the assumed fact, is unknown.
    both = [
        *verify_rows(
            HoldingDraft.model_validate({"rows": [row("statute:4857:m18", M18_1, "met")]}),
            read(),
            DAY,
        )[0],
        the_row,
    ]

    def run(draft_output: dict, rows_: list[HoldingRow], excused: tuple = ()) -> GateResult:  # type: ignore[type-arg]
        return check_draft(
            DraftOutput.model_validate(draft_output),
            topic=TOPIC,
            facts=facts(False),
            rows=rows_,
            read=read(),
            applied_on=DAY,
            date_assumed=False,
            assumptions=listed,
            assumed_rows=excused,
        )

    ok = run(output, both, (key,))
    assert ok.issues == [] and ok.answer is not None
    assert [r.result for r in ok.answer.holding_map.rows] == ["met", "unknown"]
    # The same row, not excused: still refused.
    assert run(output, both).issue_counts == {"unknown_holding": 1}
    # An excused row needs its assumption shown.
    bare = draft("definite", missing=False)
    assert "assumption_missing" in run(bare, both, (key,)).issue_counts


def test_a_draft_with_three_branches_is_corrected_then_keeps_the_first_two() -> None:
    output = draft()
    keys = critical_unknown(TOPIC, facts(False))
    # Needed: only the first two facts; the rest are not required, so the third is a spare branch.
    output["missing_info"] = [
        {"fact_key": k, "condition": f"{k} ise", "result": "Sonuç değişmektedir."} for k in keys[:3]
    ]

    def run(final: bool) -> GateResult:
        return check_draft(
            DraftOutput.model_validate(output),
            topic=TOPIC,
            facts=facts(False),
            rows=rows(),
            read=read(),
            applied_on=DAY,
            date_assumed=False,
            final=final,
            needed=keys[:2],
        )

    first = run(False)
    assert first.issue_counts == {"too_many_branches": 1}
    # Soft: the answer is kept for the case the correction fails, with the first two branches.
    assert first.answer is None and first.kept is not None
    assert [m.fact_key for m in first.kept.missing_info] == keys[:MAX_BRANCHES]

    last = run(True)
    assert last.issues == [] and last.answer is not None
    assert [m.fact_key for m in last.answer.missing_info] == keys[:MAX_BRANCHES]
    assert last.drops.branches == 1


def test_a_critical_fact_beyond_the_two_branches_is_named_in_one_line_not_hidden() -> None:
    keys = critical_unknown(TOPIC, facts(False))
    output = draft()
    output["missing_info"] = [
        {"fact_key": k, "condition": f"{k} ise", "result": "Sonuç değişmektedir."} for k in keys
    ]

    result = check_draft(
        DraftOutput.model_validate(output),
        topic=TOPIC,
        facts=facts(False),
        rows=rows(),
        read=read(),
        applied_on=DAY,
        date_assumed=False,
        final=True,
    )

    assert result.answer is not None
    assert [m.fact_key for m in result.answer.missing_info] == keys[:MAX_BRANCHES]
    # The rest are no branch, but none is lost: their labels are the "other information" line.
    assert result.answer.further_unknowns == [TOPIC.fact(k).label for k in keys[MAX_BRANCHES:]]  # type: ignore[union-attr]
    assert result.drops.branches == len(keys) - MAX_BRANCHES


def test_a_definite_answer_missing_one_of_its_two_assumptions_is_refused() -> None:
    listed = assumed_all()
    assert len(listed) > 1

    one = {**draft("definite", missing=False), "assumptions": stated(listed[:1])}
    refused = check_assumed(one, listed)
    assert refused.answer is None
    assert refused.issue_counts == {"assumption_missing": len(listed) - 1}
    # The last draft adds the missing ones from the list, in the listed words.
    last = check_assumed(one, listed, final=True)
    assert last.answer is not None
    assert [a.key for a in last.answer.assumptions] == [a.key for a in listed]

    both = {**draft("definite", missing=False), "assumptions": stated(listed)}
    assert check_assumed(both, listed).issues == []


def test_the_assumption_is_shown_in_the_listed_words_not_the_drafts() -> None:
    listed = assumed_all()
    output = {
        **draft("definite", missing=False),
        "assumptions": [{"key": a.key, "text": "Başka bir hukuki iddia."} for a in listed],
    }

    answer = check_assumed(output, listed).answer

    assert answer is not None
    assert [a.text for a in answer.assumptions] == [a.value for a in listed]


def test_a_row_unknown_for_an_assumed_fact_needs_that_assumption_shown() -> None:
    # Only the row's own dependency (not a critical fact) is assumed: it must still show.
    key = "onceki_donem"
    listed = [Assumption(key, TOPIC.fact(key).label, "Önceki dönem yoktur.")]  # type: ignore[union-attr]
    the_row = rows("unknown")[0].model_copy(update={"depends_on_facts": [key]})
    excused = (the_row.citation.source_id, " ".join(the_row.condition_quote.casefold().split()))
    everything = facts(True)
    facts_ = everything.model_copy(
        update={
            "facts": [
                f.model_copy(update={"status": "unknown"}) if f.key == key else f
                for f in everything.facts
            ]
        }
    )
    both = [
        *verify_rows(
            HoldingDraft.model_validate({"rows": [row("statute:4857:m18", M18_1, "met")]}),
            read(),
            DAY,
        )[0],
        the_row,
    ]

    def run(output: dict) -> GateResult:  # type: ignore[type-arg]
        return check_draft(
            DraftOutput.model_validate(output),
            topic=TOPIC,
            facts=facts_,
            rows=both,
            read=read(),
            applied_on=DAY,
            date_assumed=False,
            assumptions=listed,
            assumed_rows=(excused,),
        )

    bare = run(draft("definite", missing=False))
    assert bare.issue_counts == {"assumption_missing": 1}
    assert run({**draft("definite", missing=False), "assumptions": stated(listed)}).issues == []


def test_a_general_answer_carries_its_differences_with_their_sources_and_no_map() -> None:
    output = general()
    cited = output["points"][0]["citations"]
    output["differences"] = [
        {"text": "Süre ilk gün başlamaktadır.", "citations": cited},
        {"text": "Atfı olmayan fark.", "citations": []},
    ]
    output["assumptions"] = [{"key": "x", "text": "Varsayım olmamalıdır."}]

    answer = check_general(output).answer

    assert answer is not None
    assert [d.text for d in answer.differences] == ["Süre ilk gün başlamaktadır."]
    assert answer.holding_map.rows == []
    # A general answer judges no case: it states no assumption.
    assert answer.assumptions == []
    assert cited_by_status(answer).approved + cited_by_status(answer).unreviewed == 2


def test_a_case_answer_has_no_differences() -> None:
    output = draft()
    output["differences"] = [{"text": "Fark.", "citations": draft()["points"][0]["citations"]}]

    answer = check(output).answer

    assert answer is not None and answer.differences == []
    assert answer.holding_map.rows
