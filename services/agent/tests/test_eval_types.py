"""The question type eval (`agent.eval_types`, task 26a): the labelled set is well formed and covers
the eval cases, the report counts what a classifier got right and in which direction it erred, and
the baseline is today's pattern."""

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from agent.eval_types import (
    DEFAULT_FILE,
    Classified,
    Labelled,
    baseline,
    counts,
    evaluate,
    load_questions,
    main,
    render,
)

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


def test_the_baseline_is_todays_rule_pattern_and_gives_no_domain() -> None:
    assert baseline("İşyeri bildirgesi vermemenin cezası nedir") == Classified(
        "bilgi", None, "code_rule"
    )
    assert baseline("Kıdem tazminatına hak kazanma koşulları nelerdir") == Classified(
        "olay", None, "default"
    )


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


def test_main_prints_the_baseline_and_writes_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "r.json"

    assert main(["--json", str(out)]) == 0

    printed = capsys.readouterr().out
    assert "taban" in printed and "Alan doğruluğu: -" in printed
    assert "Hata olay→bilgi:" in printed and "Hata bilgi→olay:" in printed
    assert "Çoğunluk sınıfı (hep bilgi)" in printed
    written = json.loads(out.read_text(encoding="utf-8"))
    assert written["classifier"] == "baseline" and written["total"] == len(QUESTIONS)


def test_the_model_classifier_is_not_there_yet(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--llm"]) == 2
    assert "26b" in capsys.readouterr().err
