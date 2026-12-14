"""The question type eval (`agent.eval_types`, task 26a): the labelled set is well formed and covers
the eval cases, the report counts what a classifier got right and in which direction it erred; the
classifier is the code layer of `agent.classify`, and with `--llm` the intake model after it
(task 26b)."""

import asyncio
import json
from datetime import date
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

from agent.eval_types import (
    CODE_DOMAIN_NOTE,
    DEFAULT_FILE,
    AskTurn,
    Classified,
    Labelled,
    asks_layer,
    code_layer,
    counts,
    evaluate,
    load_questions,
    load_turns,
    main,
    model_layer,
    render,
)
from agent.llm import Llm, Models, Tier
from agent.llm_schemas import AskGuardOutput, IntakeOutput

CASES = DEFAULT_FILE.parent / "cases"
QUESTIONS = load_questions()


def _norm(text: str) -> str:
    return " ".join(text.split())


def test_the_set_is_large_and_mixed_enough() -> None:
    assert len(QUESTIONS) >= 80
    assert sum(q.type == "olay" for q in QUESTIONS) >= 30
    assert sum(q.type == "bilgi" for q in QUESTIONS) >= 40
    assert sum(q.domain == "sosyal_guvenlik" for q in QUESTIONS) >= 20
    assert {q.domain for q in QUESTIONS} == {"is_hukuku", "sosyal_guvenlik", "karma"}


def test_every_eval_case_question_is_labelled_as_its_case_says() -> None:
    labelled = {_norm(q.question): q for q in QUESTIONS}
    for path in sorted(CASES.glob("*.yaml")):
        case = yaml.safe_load(path.read_text(encoding="utf-8"))
        q = labelled.get(_norm(case["question"]))
        assert q is not None, path.stem
        assert case["id"] in (q.case, q.source.removeprefix("case:")), path.stem
        expected = case["expected"]
        assert expected.get("question_type", q.type) == q.type, path.stem
        assert expected.get("domain", q.domain) == q.domain, path.stem


def test_every_report_question_has_another_wording_and_the_report_has_counter_cases() -> None:
    report = [q.id for q in QUESTIONS if q.source == "report"]
    assert len(report) == 6
    for qid in report:
        assert any(q.source == f"paraphrase:{qid}" for q in QUESTIONS), qid
    counters = [q for q in QUESTIONS if q.source.startswith("counter:")]
    assert len(counters) >= 6 and all(q.type == "olay" for q in counters)


def _write(tmp_path: Path, *items: dict[str, Any]) -> Path:
    path = tmp_path / "set.yaml"
    path.write_text(yaml.safe_dump({"questions": list(items)}, allow_unicode=True), "utf-8")
    return path


def _item(qid: str = "Q1", **changes: Any) -> dict[str, Any]:
    item = {
        "id": qid,
        "question": f"Soru {qid}?",
        "type": "bilgi",
        "domain": "is_hukuku",
        "source": "report",
    }
    return item | changes


@pytest.mark.parametrize(
    ("items", "error"),
    [
        ((_item(type="kural"),), "type"),
        ((_item(domain="is"),), "domain"),
        ((_item(source="web"),), "source"),
        ((_item(source="paraphrase:Q9"),), "names no question"),
        ((_item(), _item(question="Başka?")), "unique"),
        ((_item(), _item("Q2", question="Soru  Q1?")), "labelled twice"),
        ((_item(label="x"),), "unknown fields"),
    ],
)
def test_a_malformed_set_is_refused(
    tmp_path: Path, items: tuple[dict[str, Any], ...], error: str
) -> None:
    with pytest.raises(ValueError, match=error):
        load_questions(_write(tmp_path, *items))


def test_the_code_layer_decides_by_its_signals_and_leaves_the_rest_untyped() -> None:
    assert code_layer("Kıdem tazminatına hak kazanma koşulları nelerdir") == Classified(
        "bilgi", None, "code_rule"
    )
    assert code_layer("5510 102. Maddesine göre işyeri Bildirgesi cezası nedir") == Classified(
        "bilgi", "sosyal_guvenlik", "code_rule"
    )
    assert code_layer("İşten 10.10.2026'da çıkarıldım") == Classified("olay", None, "code_case")
    assert code_layer("Emekliliği hesaplar mısın") == Classified(None, None, "default")


def _labelled(qid: str, type_: str, domain: str = "is_hukuku") -> Labelled:
    return Labelled(qid, qid, type_, domain, "report")  # type: ignore[arg-type]


def test_the_report_counts_the_confusion_the_directions_the_code_layer_and_the_domain() -> None:
    questions = [
        _labelled("b1", "bilgi"),
        _labelled("b2", "bilgi", "sosyal_guvenlik"),
        _labelled("o1", "olay"),
        _labelled("o2", "olay", "karma"),
        _labelled("o3", "olay"),
    ]
    answers = {
        "b1": Classified("bilgi", "is_hukuku", "code_rule"),
        "b2": Classified("olay", "is_hukuku", "model"),
        "o1": Classified("bilgi", "is_hukuku", "code_rule"),
        "o2": Classified(None, None, "default"),
        "o3": Classified("olay", None, "code_case"),
    }

    report = evaluate(questions, lambda q: answers[q])

    assert report.confusion == {
        "bilgi": {"bilgi": 1, "olay": 1, "-": 0},
        "olay": {"bilgi": 1, "olay": 1, "-": 1},
    }
    assert report.accuracy == 2 / 5
    assert report.errors["olay→bilgi"] == ["o1"]
    assert report.errors["bilgi→olay"] == ["b2"]
    assert report.errors["olay→-"] == ["o2"]
    assert report.code_decided == 3 and report.code_share == 3 / 5
    assert report.code_accuracy == 2 / 3 and report.code_olay_to_bilgi == 1
    assert report.layers == {"code_rule": 2, "model": 1, "default": 1, "code_case": 1}
    assert report.domain_correct == 2 and report.domain_accuracy == 2 / 5
    assert report.by_domain["sosyal_guvenlik"] == {"total": 1, "correct": 0}
    text = render(report, "deneme")
    assert "| olay | 1 | 1 | 1 |" in text
    assert "Hata olay→bilgi: 1 (o1)" in text and "Alan doğruluğu: %40.0" in text
    json.dumps(report.as_json())


def test_the_report_gives_the_majority_class_score_raw_accuracy_must_beat() -> None:
    questions = [_labelled("b1", "bilgi"), _labelled("b2", "bilgi"), _labelled("o1", "olay")]

    report = evaluate(questions, lambda q: Classified("olay", None, "default"))

    assert report.majority == "bilgi" and report.majority_accuracy == 2 / 3
    assert report.as_json()["majority_accuracy"] == 2 / 3
    text = render(report, "deneme")
    assert "Çoğunluk sınıfı (hep bilgi): %66.7 (2/3); hata olay→bilgi 1, bilgi→olay 0" in text


def test_the_counts_table_is_by_type_and_domain() -> None:
    table = counts([_labelled("b1", "bilgi"), _labelled("o1", "olay", "karma")])

    assert table[0] == "| tür | is_hukuku | sosyal_guvenlik | karma | toplam |"
    assert table[2:] == [
        "| bilgi | 1 | 0 | 0 | 1 |",
        "| olay | 0 | 0 | 1 | 1 |",
        "| toplam | 1 | 0 | 1 | 2 |",
    ]


def test_main_prints_the_code_layer_and_writes_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "r.json"

    assert main(["--json", str(out)]) == 0

    printed = capsys.readouterr().out
    assert "kod katmanı (agent.classify)" in printed and "Alan doğruluğu:" in printed
    assert "Hata olay→bilgi: 0" in printed and "Hata bilgi→olay:" in printed
    assert "Çoğunluk sınıfı (hep bilgi)" in printed
    # The code layer's domain accuracy is said not to measure the domain acceptance.
    assert CODE_DOMAIN_NOTE in printed and "--llm" in CODE_DOMAIN_NOTE
    written = json.loads(out.read_text(encoding="utf-8"))
    assert written["classifier"] == "code_layer" and written["total"] == len(QUESTIONS)
    assert written["code_olay_to_bilgi"] == 0
    assert written["domain_note"] == CODE_DOMAIN_NOTE


def _intake_llm(question_type: str, domain: str | None) -> Any:
    from pydantic_ai.messages import ModelMessage, ModelResponse, ToolCallPart
    from pydantic_ai.models.function import AgentInfo, FunctionModel

    from agent.llm import Llm, Models

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        out: dict[str, Any] = {
            "topic": "genel",
            "title": "Soru",
            "question_type": question_type,
            "domain": domain,
            "facts": [],
        }
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, json.dumps(out))])

    model = FunctionModel(respond)
    return Llm(Models(model, model))


async def test_the_model_layer_decides_after_the_code_signals() -> None:
    questions = [
        "Kıdem tazminatı koşulları nelerdir",
        "İşten 10.10.2026'da çıkarıldım",
        "Emekliliği hesaplar mısın",
    ]

    found = await model_layer(questions, _intake_llm("bilgi", "sosyal_guvenlik"))

    assert found == {
        questions[0]: Classified("bilgi", "sosyal_guvenlik", "code_rule"),
        questions[1]: Classified("olay", "sosyal_guvenlik", "code_case"),
        questions[2]: Classified("bilgi", "sosyal_guvenlik", "model"),
    }


def test_main_with_llm_runs_the_intake_model_on_every_question(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from agent import eval_types

    monkeypatch.setattr(eval_types, "live_llm", lambda: _intake_llm("olay", None))
    path = _write(tmp_path, _item("Q1", question="İhbar süresi kaç hafta?"), _item("Q2"))

    assert main(["--file", str(path), "--llm"]) == 0

    printed = capsys.readouterr().out
    assert "giriş modeli" in printed and "Katmanlar: code_rule 1, model 1" in printed


# Task 154a: `--asks`, the intake's decision per turn.
QUESTION_FIRST = DEFAULT_FILE.parent / "question_first.yaml"
ASKS_TODAY = date(2026, 12, 5)


def _a(topic: str, scope: str, *facts: dict[str, str], **more: Any) -> dict[str, Any]:
    """An intake analysis: the template, the scope, the facts the question states."""
    return {"topic": topic, "title": "t", "scope": scope, "facts": list(facts), **more}


def _opt(key: str, option: str) -> dict[str, str]:
    return {"key": key, "option": option, "value": option, "status": "known"}


def _val(key: str, value: str) -> dict[str, str]:
    return {"key": key, "value": value, "status": "known"}


KIDEM_RULE = _a(
    "kidem_ihbar",
    "genel",
    _opt("soru_konusu", "kidem_hakki"),
    _opt("fesih_nedeni", "isci_emeklilik"),
    needed_facts=[],
)
# Task 154b: given before the report's date and time, the declaration is the own-motion branch.
ENTRY_PENALTY = _a(
    "idari_para_cezasi",
    "somut",
    _opt("fiil", "ise_giris_gec"),
    _opt("kendiliginden", "kendiliginden"),
    needed_facts=[],
)
NOTICE_RULE = _a("kidem_ihbar", "genel", _opt("soru_konusu", "ihbar"), needed_facts=[])
SEVERANCE_RULE = _a("kidem_ihbar", "genel", _opt("soru_konusu", "kidem_hakki"), needed_facts=[])
NO_TEMPLATE_RULE = _a("genel", "genel", needed_facts=[])
NO_TEMPLATE_CASE = _a("genel", "somut", needed_facts=[])
# What a correct intake returns for each turn of `eval/question_first.yaml`: the template whose
# scope covers the question (else `genel`), the scope, the relation, the facts the question
# states and the facts that would change this answer and are not given. The code path is then
# measured on them (task 154a acceptance: no question in an `asks: none` turn, no `must_not_ask`).
ANALYSES: dict[str, list[dict[str, Any]]] = {
    "IB-008": [ENTRY_PENALTY],
    "IB-009": [KIDEM_RULE],
    "IB-010": [NOTICE_RULE],
    "IB-011": [NO_TEMPLATE_CASE],
    "IB-003": [SEVERANCE_RULE],
    "QF-001": [KIDEM_RULE],
    "QF-002": [KIDEM_RULE],
    "QF-003": [_a("idari_para_cezasi", "genel", _opt("fiil", "ise_giris_gec"), needed_facts=[])],
    "QF-004": [ENTRY_PENALTY],
    # The day count is given and the question asks when: no fact changes this answer.
    "QF-005": [KIDEM_RULE | {"scope": "somut"}],
    "QF-006": [NO_TEMPLATE_RULE],
    "QF-007": [NO_TEMPLATE_RULE],
    "QF-008": [NO_TEMPLATE_CASE],
    # The amount of the notice pay rests on the wage, which the question does not give: the aspect
    # `tutar` asks it (task 29b-3); the model's `yardim_niteligi` is part of that one question.
    "QF-009": [
        _a(
            "kidem_ihbar",
            "somut",
            _opt("soru_konusu", "ihbar"),
            _val("fesih_tarihi", "10.10.2026"),
            _opt("fesih_nedeni", "isveren"),
            _val("hizmet_suresi", "3 yıl"),
            needed_facts=["yardim_niteligi"],
        )
    ],
    "QF-010": [
        _a(
            "kidem_ihbar",
            "somut",
            _opt("soru_konusu", "kidem_hakki"),
            _opt("fesih_nedeni", "isci_istifa"),
            _val("hizmet_suresi", "4 yıl"),
            needed_facts=["fesih_tarihi"],
        )
    ],
    "QF-011": [
        SEVERANCE_RULE,
        KIDEM_RULE | {"relation": "yeni"},
        ENTRY_PENALTY | {"relation": "yeni"},
    ],
    "QF-012": [
        _a(
            "kidem_ihbar",
            "somut",
            _opt("soru_konusu", "kidem_hakki"),
            _val("fesih_tarihi", "15.03.2026"),
            _opt("fesih_nedeni", "isveren"),
            _val("hizmet_suresi", "2 yıl 3 ay"),
            needed_facts=[],
        ),
        _a(
            "idari_para_cezasi",
            "genel",
            _opt("fiil", "isyeri_bildirgesi"),
            relation="yeni",
            needed_facts=[],
        ),
    ],
    "QF-013": [
        # No analysis of the facts (an intake as before task 154a): the template decides.
        _a("idari_para_cezasi", "somut", _opt("fiil", "isyeri_bildirgesi")),
        NOTICE_RULE | {"relation": "yeni"},
    ],
    "QF-014": [
        NO_TEMPLATE_RULE,
        _a(
            "genel",
            "genel",
            _val("olay_tarihi", "01.12.2026"),
            relation="devam",
            event_date="2026-12-01",
            needed_facts=[],
        ),
    ],
}


class QueuedIntake(Llm):
    """The intake answers in order; the ask guard finds nothing stated."""

    def __init__(self, outputs: list[dict[str, Any]]) -> None:
        super().__init__(Models("queued", "queued"))
        self.outputs = [IntakeOutput.model_validate(o) for o in outputs]

    async def run[T](self, tier: Tier, output_type: type[T], instructions: str, prompt: str) -> T:
        if output_type is AskGuardOutput:
            return cast(T, AskGuardOutput(answers=[]))
        assert output_type is IntakeOutput
        return cast(T, self.outputs.pop(0))


def test_every_case_of_the_question_first_set_has_its_analysis() -> None:
    conversations = load_turns(QUESTION_FIRST)

    assert {c[0].id: len(c) for c in conversations} == {k: len(v) for k, v in ANALYSES.items()}


@pytest.mark.parametrize("turns", load_turns(QUESTION_FIRST), ids=lambda turns: turns[0].id)
async def test_with_a_correct_analysis_no_turn_asks_what_the_set_forbids(
    turns: list[AskTurn],
) -> None:
    """The offline acceptance of task 154a: with the analysis a correct intake returns, an
    `asks: none` turn asks nothing in the code path, a `must_not_ask` fact is never asked, and
    the type is the label."""
    rows = await asks_layer([turns], QueuedIntake(ANALYSES[turns[0].id]), ASKS_TODAY)

    for turn, got in zip(turns, rows, strict=True):
        where = f"{turn.id}/{turn.turn}"
        assert got.type == turn.type, where
        if turn.asks == "none":
            assert got.asked == [], where
        assert not set(turn.must_not_ask) & set(got.asked), where


def test_the_thread_of_a_conversation_is_fed_from_turn_to_turn() -> None:
    by_id = {c[0].id: c for c in load_turns(QUESTION_FIRST)}

    rows = asyncio.run(asks_layer([by_id["QF-014"]], QueuedIntake(ANALYSES["QF-014"]), ASKS_TODAY))

    assert [(r.relation, r.decided_by) for r in rows] == [
        ("-", "code_rule"),
        ("devam (code)", "code_thread"),
    ]
    counter = asyncio.run(
        asks_layer([by_id["QF-009"]], QueuedIntake(ANALYSES["QF-009"]), ASKS_TODAY)
    )
    # The counter case still asks the fact that changes its outcome.
    assert counter[0].asked == ["ucret"]


def test_load_turns_reads_both_sets_and_refuses_a_case_turn_without_its_case(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agent import eval_types

    labelled = load_turns(DEFAULT_FILE)
    first = load_turns(QUESTION_FIRST)

    assert len(labelled) == len(QUESTIONS) and all(len(c) == 1 for c in labelled)
    assert all(c[0].asks is None for c in labelled)
    ib009 = next(c[0] for c in first if c[0].id == "IB-009")
    assert (ib009.type, ib009.asks, ib009.topic) == ("bilgi", "none", "kidem_ihbar")
    copied = tmp_path / "set.yaml"
    copied.write_text(QUESTION_FIRST.read_text(encoding="utf-8"), "utf-8")
    # Copied alone, the repository's cases are found ...
    assert len(load_turns(copied)) == len(first)
    # ... but not in a container, where there are none: `--cases` or `cases/` next to the file.
    monkeypatch.setattr(eval_types, "DEFAULT_CASES", tmp_path / "absent")
    with pytest.raises(ValueError, match="--cases"):
        load_turns(copied)
    assert len(load_turns(copied, CASES)) == len(first)
    (tmp_path / "cases").mkdir()
    for case in CASES.glob("IB-*.yaml"):
        (tmp_path / "cases" / case.name).write_text(case.read_text(encoding="utf-8"), "utf-8")
    assert len(load_turns(copied)) == len(first)


def test_main_asks_prints_the_turns_and_the_totals_and_writes_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "asks.json"

    assert main(["--asks", "--file", str(QUESTION_FIRST), "--json", str(out)]) == 0

    printed = capsys.readouterr().out
    assert "LabelIntake" in printed and "| QF-014 | 2 | bilgi | bilgi | code_thread |" in printed
    assert "- `asks: none` turunda soru soran: 0 /" in printed
    written = json.loads(out.read_text(encoding="utf-8"))
    assert written["classifier"] == "label_intake"
    assert written["totals"]["asks_none_asked"] == []
    assert written["totals"]["must_not_ask_violations"] == []
    assert len(written["turns"]) == sum(len(v) for v in ANALYSES.values())


def test_main_asks_with_llm_uses_the_live_models(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from agent import eval_types

    monkeypatch.setattr(
        eval_types, "live_llm", lambda: QueuedIntake([NO_TEMPLATE_RULE, NO_TEMPLATE_RULE])
    )
    path = _write(tmp_path, _item("Q1", question="İhbar süresi kaç hafta?"), _item("Q2"))

    assert main(["--asks", "--llm", "--file", str(path)]) == 0

    assert "giriş modeli" in capsys.readouterr().out
