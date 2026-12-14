"""The chat contract (task 15): the schema validators and the hand-made fixtures against them."""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from hukuk_models.chat import (
    Answer,
    Calculation,
    CaseFacts,
    ChatEvent,
    Clarification,
    FactsEvent,
    MessageRequest,
    QuestionInput,
    Turn,
)

FIXTURES = Path(__file__).parents[3] / "eval" / "fixtures"
IDS = ["SB-001", "SB-016", "SB-026"]


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def answer_files() -> list[Path]:
    return sorted(FIXTURES.glob("*.answer.json"))


@pytest.mark.parametrize("path", answer_files(), ids=lambda p: p.name)
def test_answer_fixtures_validate(path: Path) -> None:
    answer = Answer.model_validate(load(path))
    assert answer.disclaimer == "Hukuki görüş değildir."
    # the stream carries it unchanged
    ChatEvent.model_validate({"type": "answer", "answer": answer.model_dump(mode="json")})


@pytest.mark.parametrize("case_id", IDS)
def test_scenarios_validate(case_id: str) -> None:
    raw = load(FIXTURES / f"{case_id}.scenario.json")
    CaseFacts.model_validate(raw["facts"])
    CaseFacts.model_validate(raw["facts_complete"])
    clarification = Clarification.model_validate(raw["clarification"])
    assert set(raw["complete_answers"]) == {q.id for q in clarification.questions}
    assert Answer.model_validate(load(FIXTURES / raw["on_skip"])).status == "conditional"


def test_every_event_type_round_trips() -> None:
    for payload in (
        {"type": "step", "node": "retrieve", "label": "Kaynaklar okunuyor"},
        {"type": "error", "code": "chat_unavailable", "params": {}},
        {"type": "done", "turn_id": None, "trace_id": None},
    ):
        assert ChatEvent.model_validate(payload).model_dump(mode="json")["type"] == payload["type"]
    with pytest.raises(ValidationError):
        ChatEvent.model_validate({"type": "nope"})
    with pytest.raises(ValidationError):
        ChatEvent.model_validate({"type": "error", "code": "not_a_code"})


def _fixture_answer(name: str = "SB-001.answer.json") -> dict[str, Any]:
    return load(FIXTURES / name)  # type: ignore[no-any-return]


def test_conditional_answer_needs_missing_info() -> None:
    raw = _fixture_answer()
    assert raw["status"] == "conditional"
    raw["missing_info"] = []
    with pytest.raises(ValidationError, match="missing_info"):
        Answer.model_validate(raw)


def test_conditional_source_gap_answer_needs_no_missing_info() -> None:
    raw = _fixture_answer()
    raw["missing_info"] = []
    raw["source_gap"] = {
        "topic": "İşe iade",
        "missing_sources": [],
        "given_facts": [],
        "next_step": "-",
    }
    assert Answer.model_validate(raw).missing_info == []


def test_definite_answer_cannot_rest_on_an_unknown_fact() -> None:
    raw = _fixture_answer("SB-016.answer.json")
    assert raw["status"] == "definite"
    raw["fact_chips"][0]["status"] = "unknown"
    with pytest.raises(ValidationError, match="unknown fact"):
        Answer.model_validate(raw)


def test_definite_answer_has_no_unknown_holding_row() -> None:
    raw = _fixture_answer("SB-016.answer.json")
    raw["holding_map"]["rows"][0]["result"] = "unknown"
    with pytest.raises(ValidationError, match="unknown row"):
        Answer.model_validate(raw)


def test_a_citation_must_have_been_read() -> None:
    raw = _fixture_answer()
    raw["read_sources"]["items"] = []
    raw["read_sources"].update(statute_articles=0, decisions=0, admin_acts=0)
    with pytest.raises(ValidationError, match="cited but not read"):
        Answer.model_validate(raw)


def test_read_source_counts_come_from_items() -> None:
    raw = _fixture_answer()
    raw["read_sources"]["decisions"] += 1
    with pytest.raises(ValidationError, match="counts"):
        Answer.model_validate(raw)


def test_regulations_and_general_letters_are_counted_apart_and_old_answers_stay_valid() -> None:
    """Task 27c: an answer stored before the new types has no count of them and stays valid; a
    regulation or general letter read is counted in its own field and carries its kind and legal
    status."""
    raw = _fixture_answer()
    assert "regulations" not in raw["read_sources"]
    assert Answer.model_validate(raw).read_sources.regulations == 0

    item = {
        **raw["read_sources"]["items"][0],
        "source_id": "ext-reg",
        "category": "regulation",
        "kind": "yonetmelik",
        "legal_status": "mulga",
        "label": "Yıllık Ücretli İzin Yönetmeliği m.4 (mülga)",
        "ref": "yonetmelik-yillik-ucretli-izin-yonetmeligi m.4",
    }
    letter = {**item, "source_id": "ext-gy", "category": "general_letter", "kind": "genel_yazi"}
    raw["read_sources"]["items"] += [item, letter]
    with pytest.raises(ValidationError, match="counts"):
        Answer.model_validate(raw)
    raw["read_sources"].update(regulations=1, general_letters=1)
    read = Answer.model_validate(raw).read_sources
    assert (read.regulations, read.general_letters) == (1, 1)
    assert read.items[-2].legal_status == "mulga"


def test_the_parts_of_one_document_unit_count_as_one_regulation() -> None:
    raw = _fixture_answer()
    base = {
        **raw["read_sources"]["items"][0],
        "category": "regulation",
        "kind": "yonetmelik",
        "label": "Yıllık Ücretli İzin Yönetmeliği m.4",
    }
    key = "yonetmelik-yillik-ucretli-izin-yonetmeligi"
    raw["read_sources"]["items"] += [
        {**base, "source_id": f"ext-{n}", "ref": f"{key} m.4/{n}"} for n in (1, 2)
    ]
    raw["read_sources"]["regulations"] = 2
    with pytest.raises(ValidationError, match="counts"):
        Answer.model_validate(raw)
    raw["read_sources"]["regulations"] = 1
    assert Answer.model_validate(raw).read_sources.regulations == 1


def test_disclaimer_is_fixed() -> None:
    raw = _fixture_answer()
    raw["disclaimer"] = "Hukuki görüştür."
    with pytest.raises(ValidationError):
        Answer.model_validate(raw)


def test_unknown_fields_are_rejected() -> None:
    raw = _fixture_answer()
    raw["extra"] = 1
    with pytest.raises(ValidationError):
        Answer.model_validate(raw)


def test_fact_value_matches_status() -> None:
    CaseFacts.model_validate(
        {"title": "t", "facts": [{"key": "a", "label": "A", "status": "unknown"}]}
    )
    with pytest.raises(ValidationError):
        CaseFacts.model_validate(
            {"title": "t", "facts": [{"key": "a", "label": "A", "value": "x", "status": "unknown"}]}
        )
    with pytest.raises(ValidationError):
        CaseFacts.model_validate(
            {"title": "t", "facts": [{"key": "a", "label": "A", "status": "known"}]}
        )


def test_message_request_is_exactly_one_thing() -> None:
    assert MessageRequest(text="soru").mode == "short"
    assert MessageRequest(skip=True)
    for bad in ({}, {"text": "a", "skip": True}, {"text": ""}):
        with pytest.raises(ValidationError):
            MessageRequest.model_validate(bad)
    with pytest.raises(ValidationError):
        MessageRequest.model_validate({"clarification_answers": [{"question_id": "q1"}]})


SOURCE_GAP = {
    "topic": "Bildirim süreleri",
    "missing_sources": [{"ref": "4857 m.17", "reason": "not_found"}],
    "given_facts": [{"key": "kidem", "label": "Kıdem: 2 yıl", "value": "2 yıl", "status": "known"}],
    "next_step": "Bu soru, şu kaynaklar bilgi tabanına eklendiğinde cevaplanabilir: 4857 m.17.",
}


def test_only_a_choice_and_a_date_carry_options() -> None:
    options = [{"value": "yok", "label": "Tutanak tutulmadı"}]
    assert QuestionInput(kind="date", options=options).options[0].value == "yok"
    assert QuestionInput(kind="date").options == []
    assert QuestionInput(kind="choice", options=options).kind == "choice"
    with pytest.raises(ValidationError):
        QuestionInput(kind="choice")
    for kind in ("number", "text"):
        with pytest.raises(ValidationError):
            QuestionInput(kind=kind, options=options)


def test_turn_roles() -> None:
    base = {"id": "00000000-0000-4000-8000-000000000000", "created_at": "2026-10-28T00:00:00Z"}
    Turn.model_validate({**base, "role": "user", "text": "soru"})
    with pytest.raises(ValidationError):
        Turn.model_validate({**base, "role": "assistant", "text": "soru"})
    with pytest.raises(ValidationError):
        Turn.model_validate({**base, "role": "assistant"})
    # A turn that ended in an error is stored too, so that it can get feedback (task 19, B4).
    error = {"type": "error", "code": "answer_not_verified", "source_gap": SOURCE_GAP}
    assert Turn.model_validate({**base, "role": "assistant", "error": error}).error
    with pytest.raises(ValidationError):
        Turn.model_validate(
            {**base, "role": "assistant", "error": error, "answer": _fixture_answer()}
        )
    with pytest.raises(ValidationError):
        Turn.model_validate({**base, "role": "user", "text": "soru", "error": error})


def test_a_source_gap_names_only_known_reasons_and_given_facts() -> None:
    from hukuk_models.chat import SourceGap

    assert SourceGap.model_validate(SOURCE_GAP).missing_sources[0].reason == "not_found"
    answer = Answer.model_validate({**_fixture_answer(), "source_gap": SOURCE_GAP})
    assert answer.source_gap is not None
    bad_reason = {**SOURCE_GAP, "missing_sources": [{"ref": "4857 m.17", "reason": "lost"}]}
    unknown = {"key": "isci_sayisi", "label": "İşçi sayısı", "status": "unknown"}
    for bad in (bad_reason, {**SOURCE_GAP, "given_facts": [unknown]}):
        with pytest.raises(ValidationError):
            SourceGap.model_validate(bad)


def test_only_the_source_gap_answer_may_have_no_holding_row() -> None:
    raw = _fixture_answer()
    raw["holding_map"]["rows"] = []
    with pytest.raises(ValidationError, match="holding map row"):
        Answer.model_validate(raw)
    assert Answer.model_validate({**raw, "source_gap": SOURCE_GAP}).holding_map.rows == []


def test_a_point_is_unreviewed_exactly_when_one_of_its_citations_is() -> None:
    from hukuk_models.chat import AnswerPoint

    approved = _fixture_answer()["points"][0]["citations"][0]
    assert approved["review_status"] == "approved"
    analyzed = {**approved, "review_status": "analyzed", "band": "medium"}

    def point(citations: list[dict[str, Any]], **given: bool) -> AnswerPoint:
        return AnswerPoint.model_validate({"text": "Nokta.", "citations": citations, **given})

    assert point([approved, analyzed]).unreviewed
    assert point([approved, analyzed], unreviewed=False).unreviewed
    assert not point([approved]).unreviewed
    assert not point([approved], unreviewed=True).unreviewed
    assert not point([]).unreviewed


# Task 26b: the question type and the `general` answer.


def _general() -> dict[str, Any]:
    """SB-016's answer as the answer of a bilgi question: the rule, applied to no case."""
    raw = _fixture_answer("SB-016.answer.json")
    raw.update(status="general", question_type="bilgi", calculations=[])
    for row in raw["holding_map"]["rows"]:
        row.update(fact_value=None, result="unknown")
    return raw


def test_a_general_answer_answers_a_bilgi_question_and_judges_no_case() -> None:
    answer = Answer.model_validate(_general())
    assert (answer.status, answer.question_type) == ("general", "bilgi")
    # What varies with the case is optional, and may be given.
    raw = _general()
    raw["missing_info"] = [{"condition": "Belge geç verilmişse", "result": "İndirim yoktur."}]
    assert Answer.model_validate(raw).missing_info


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"question_type": "olay"}, "answers a bilgi question"),
        ({"calculations": [{"title": "Ceza", "needs": ["tutar"]}]}, "no calculation"),
    ],
)
def test_a_general_answer_has_no_case_in_it(change: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        Answer.model_validate(_general() | change)


def test_a_general_answer_has_no_unknown_chip_and_no_fact_value() -> None:
    raw = _general()
    raw["fact_chips"][0]["status"] = "unknown"
    with pytest.raises(ValidationError, match="no unknown fact chip"):
        Answer.model_validate(raw)
    raw = _general()
    raw["holding_map"]["rows"][0]["fact_value"] = "15 gün içinde ödenmedi"
    with pytest.raises(ValidationError, match="no fact"):
        Answer.model_validate(raw)


def test_a_bilgi_question_is_answered_general_unless_with_the_source_gap() -> None:
    raw = _fixture_answer()
    raw["question_type"] = "bilgi"
    with pytest.raises(ValidationError, match="answered general"):
        Answer.model_validate(raw)
    raw["source_gap"] = SOURCE_GAP
    assert Answer.model_validate(raw).question_type == "bilgi"


def test_md25_holds_for_a_general_answer() -> None:
    raw = _general()
    raw["read_sources"]["items"] = []
    raw["read_sources"].update(statute_articles=0, decisions=0, admin_acts=0)
    with pytest.raises(ValidationError, match="cited but not read"):
        Answer.model_validate(raw)
    # Task 29b-2: a general answer shows no holding map, so it needs no row; a case answer does.
    raw = _general()
    raw["holding_map"]["rows"] = []
    assert Answer.model_validate(raw).holding_map.rows == []


def test_old_records_and_clients_are_case_answers_and_events() -> None:
    """A stored answer, turn or facts event from before task 26b has no type: it is an `olay`
    with no domain."""
    raw = _fixture_answer()
    assert "question_type" not in raw
    assert Answer.model_validate(raw).question_type == "olay"
    facts = {"title": "Olay", "facts": []}
    event = ChatEvent.model_validate({"type": "facts", "facts": facts}).root
    assert isinstance(event, FactsEvent)
    assert (event.question_type, event.domain) == ("olay", None)
    base = {"id": "00000000-0000-4000-8000-000000000000", "created_at": "2026-10-28T00:00:00Z"}
    turn = Turn.model_validate({**base, "role": "assistant", "facts": facts})
    assert (turn.question_type, turn.domain) == ("olay", None)
    typed = FactsEvent(facts=CaseFacts(title="t", facts=[]), question_type="bilgi", domain="karma")
    assert ChatEvent.model_validate(typed.model_dump(mode="json")).root == typed
    with pytest.raises(ValidationError):
        FactsEvent.model_validate({"facts": facts, "domain": "bilinmiyor"})


# Task 29b-2: assumptions, differences, the general answer's empty map.


@pytest.mark.parametrize("path", answer_files(), ids=lambda p: p.name)
def test_an_answer_stored_before_task_29b2_reads_with_no_assumption_and_no_difference(
    path: Path,
) -> None:
    raw = load(path)
    assert "assumptions" not in raw and "differences" not in raw
    answer = Answer.model_validate(raw)
    assert answer.assumptions == [] and answer.differences == []
    # ... and travels in a stored turn as before.
    turn = Turn.model_validate(
        {
            "id": "00000000-0000-4000-8000-000000000001",
            "role": "assistant",
            "created_at": "2026-12-01T00:00:00Z",
            "answer": raw,
        }
    )
    assert turn.answer is not None and turn.answer.assumptions == []


def _definite_with_an_unknown_row(depends_on: list[str] | None) -> dict[str, Any]:
    raw = _fixture_answer("SB-016.answer.json")
    assert raw["status"] == "definite"
    raw["holding_map"]["rows"][0]["result"] = "unknown"
    if depends_on is not None:
        raw["holding_map"]["rows"][0]["depends_on_facts"] = depends_on
    return raw


def _assumption(key: str) -> dict[str, str]:
    return {"key": key, "label": "Yer altı işi", "text": "Yer altı işi değildir."}


def test_a_definite_answer_states_the_assumption_that_closes_an_unknown_row() -> None:
    raw = _definite_with_an_unknown_row(["yer_alti"])
    with pytest.raises(ValidationError, match="unless it states the assumption"):
        Answer.model_validate(raw)
    raw["assumptions"] = [_assumption("yer_alti")]
    answer = Answer.model_validate(raw)
    assert [a.text for a in answer.assumptions] == ["Yer altı işi değildir."]


def test_an_assumption_the_unknown_row_does_not_depend_on_closes_nothing() -> None:
    raw = _definite_with_an_unknown_row(["yer_alti"])
    raw["assumptions"] = [_assumption("baska_olgu")]
    with pytest.raises(ValidationError, match="unless it states the assumption"):
        Answer.model_validate(raw)


def test_a_row_stored_without_its_dependencies_is_closed_by_no_assumption() -> None:
    # A row of an answer stored before `depends_on_facts` has none: the safe side, no assumption
    # excuses its unknown result.
    raw = _definite_with_an_unknown_row(None)
    assert "depends_on_facts" not in raw["holding_map"]["rows"][0]
    raw["assumptions"] = [_assumption("yer_alti")]
    with pytest.raises(ValidationError, match="unless it states the assumption"):
        Answer.model_validate(raw)
    # Read back as a known row, the old record is unchanged.
    old = _fixture_answer("SB-016.answer.json")
    assert Answer.model_validate(old).holding_map.rows[0].depends_on_facts == []


def test_a_branch_list_has_at_most_two_branches() -> None:
    raw = _fixture_answer("SB-001.answer.json")
    assert len(raw["missing_info"]) == 2
    Answer.model_validate(raw)
    raw["missing_info"].append(raw["missing_info"][0])
    with pytest.raises(ValidationError, match="at most 2"):
        Answer.model_validate(raw)


def test_further_unknowns_are_empty_on_an_answer_stored_before_them() -> None:
    raw = _fixture_answer("SB-001.answer.json")
    assert "further_unknowns" not in raw
    assert Answer.model_validate(raw).further_unknowns == []


@pytest.mark.parametrize(
    "assumption",
    [
        {"key": "a", "label": "A", "text": "Birinci satır.\nİkinci satır."},
        {"key": "a", "label": "A", "text": ""},
        {"key": "a", "label": "A", "text": "x" * 241},
    ],
)
def test_an_assumption_is_one_short_line(assumption: dict[str, str]) -> None:
    raw = _fixture_answer("SB-016.answer.json")
    raw["assumptions"] = [assumption]
    with pytest.raises(ValidationError):
        Answer.model_validate(raw)


def test_an_assumption_is_listed_once() -> None:
    raw = _fixture_answer("SB-016.answer.json")
    one = {"key": "a", "label": "A", "text": "Olağan değerdedir."}
    raw["assumptions"] = [one, one]
    with pytest.raises(ValidationError, match="listed once"):
        Answer.model_validate(raw)


def test_differences_belong_to_a_bilgi_answer_and_their_sources_must_be_read() -> None:
    point = _general()["points"][0]
    raw = _general()
    raw["differences"] = [point]
    assert Answer.model_validate(raw).differences
    # md. 25: a difference cites only what was read.
    unread = _general()
    unread["differences"] = [point]
    unread["read_sources"]["items"] = []
    unread["read_sources"].update(statute_articles=0, decisions=0, admin_acts=0)
    unread["points"] = [{"text": "Kural.", "citations": []}]
    unread["short_point_count"] = 1
    unread["holding_map"]["rows"] = []
    unread["holding_map"]["citations"] = []
    with pytest.raises(ValidationError, match="cited but not read"):
        Answer.model_validate(unread)
    case = _fixture_answer("SB-016.answer.json")
    case["differences"] = [point]
    with pytest.raises(ValidationError, match="bilgi answer"):
        Answer.model_validate(case)


def test_a_general_answer_needs_no_holding_map_row_but_a_case_answer_does() -> None:
    raw = _general()
    raw["holding_map"]["rows"] = []
    assert Answer.model_validate(raw).holding_map.rows == []
    case = _fixture_answer("SB-016.answer.json")
    case["holding_map"]["rows"] = []
    with pytest.raises(ValidationError, match="holding map row"):
        Answer.model_validate(case)


def _four_branch_turn() -> dict[str, Any]:
    """An assistant turn as stored before the two-branch limit: four branches, none of the later
    fields (`further_unknowns`, `assumptions`, `depends_on_facts`)."""
    raw = _fixture_answer()
    first, second = raw["missing_info"]
    extra = [
        {**first, "fact_key": "a3", "condition": "Üçüncü durum varsa", "citations": []},
        {**second, "fact_key": "a4", "condition": "Dördüncü durum varsa", "citations": []},
    ]
    raw["missing_info"] = [first, second, *extra]
    for key in ("further_unknowns", "assumptions", "differences"):
        raw.pop(key, None)
    for row in raw["holding_map"]["rows"]:
        row.pop("depends_on_facts", None)
    return {
        "id": "00000000-0000-4000-8000-000000000001",
        "role": "assistant",
        "created_at": "2026-12-01T00:00:00Z",
        "answer": raw,
    }


def test_a_stored_answer_with_four_branches_reads_with_two_and_the_rest_as_unknowns() -> None:
    answer = Turn.model_validate(_four_branch_turn()).answer
    assert answer is not None
    assert [m.fact_key for m in answer.missing_info] == ["yer_alti", "onceki_donem"]
    assert answer.further_unknowns == ["Üçüncü durum varsa", "Dördüncü durum varsa"]


def test_reading_keeps_existing_unknowns_without_repeating_them() -> None:
    turn = _four_branch_turn()
    turn["answer"]["further_unknowns"] = ["Dördüncü durum varsa", "Eski olgu"]
    answer = Turn.model_validate(turn).answer
    assert answer is not None
    assert answer.further_unknowns == ["Dördüncü durum varsa", "Eski olgu", "Üçüncü durum varsa"]


def test_the_limit_stays_strict_in_the_schema() -> None:
    assert Answer.model_json_schema()["properties"]["missing_info"]["maxItems"] == 2


def test_a_new_answer_with_three_branches_is_still_rejected() -> None:
    raw = _four_branch_turn()["answer"]
    with pytest.raises(ValidationError, match="at most 2"):
        Answer.model_validate(raw)


def test_a_calculation_needs_a_need_an_alternative_or_a_summary() -> None:
    """Task 29b-3: an amount computation has a summary and no alternative."""
    assert Calculation(title="t", summary="56.000,00 TL").summary == "56.000,00 TL"
    assert Calculation(title="t", needs=["Brüt ücret"]).needs == ["Brüt ücret"]
    with pytest.raises(ValidationError):
        Calculation(title="t", inputs=["x"])
