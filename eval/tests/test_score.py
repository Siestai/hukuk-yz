"""The eval set and its scorer (`eval/score.py`, tasks 15 and 19): the cases are well formed, the
hand-made fixtures score full marks, and the acceptance table of a run says PASS or FAIL and why."""

import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest
import yaml

EVAL = Path(__file__).parents[1]
FIXTURES = EVAL / "fixtures"
CASES = EVAL / "cases"
# Task 29b-0: SB-001 left this list: it asks nothing now (`asks: none`, `definite`), so its fixture
# answer (conditional, six questions asked) is no longer a flow of its case. The fixtures stay as
# plain answers (the contract and chat tests read them).
IDS = ["SB-016", "SB-026"]
# The scenarios are the case flow of task 15 (a clarification, then the answer). A case that is a
# bilgi question (task 26b) asks nothing and is answered `general`: its fixture is the
# `<id>.general.answer.json`, scored with no question asked.
NO_QUESTIONS: dict[str, Any] = {"questions": []}
# The optional expectations of task 26a: question_type, domain, must_read, asks.
NEW_KEYS = ("question_type", "domain", "must_read", "asks")

spec = importlib.util.spec_from_file_location("eval_score", EVAL / "score.py")
assert spec and spec.loader
score_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(score_module)


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _fixture_answer(name: str) -> dict[str, Any]:
    return load(FIXTURES / name)  # type: ignore[no-any-return]


def test_cases_are_well_formed() -> None:
    paths = sorted(CASES.glob("*.yaml"))
    assert len(paths) == 32
    for path in paths:
        case = score_module.load_case(path)
        assert case["id"] == path.stem
        assert case["question"].strip()
        expected = case["expected"]
        assert expected["status"] in ("definite", "conditional", "general")
        # A bilgi question is answered with the rule (task 26b).
        assert (expected["status"] == "general") == (expected.get("question_type") == "bilgi")
        assert expected["topic"]
        assert expected["headline_contains"] and expected["must_cite"]
        assert case["tags"]


def _candidates() -> list[dict[str, Any]]:
    loaded = yaml.safe_load((EVAL / "candidates" / "unverified-decisions.yaml").read_text("utf-8"))
    return loaded["decisions"]  # type: ignore[no-any-return]


def test_the_candidate_decisions_are_well_formed() -> None:
    for d in _candidates():
        assert d["chamber"] and d["esas"] and d["karar"] and d["journal_issue"]
        assert d["karararama"] in ("unverified", "verified", "not_found")
        assert d["cases"] and all((CASES / f"{c['case']}.yaml").exists() for c in d["cases"])


def test_no_case_names_a_decision_karararama_has_not_verified() -> None:
    # md. 25: a künye not verified on karararama stays on the candidate list, out of the cases
    # (in must_cite, must_not, traps or anywhere else).
    pending = [d for d in _candidates() if d["karararama"] != "verified"]
    for path in sorted(CASES.glob("*.yaml")):
        text = path.read_text(encoding="utf-8")
        for d in pending:
            for number in (d["esas"], d["karar"]):
                assert number not in text, f"{path.stem}: {d['chamber']} {number} is unverified"


@pytest.mark.parametrize(
    ("case", "error"),
    [
        ({"id": "SB-1", "question": "?", "expected": {"status": "definite"}}, "topic"),
        (
            {
                "id": "SB-1",
                "question": "?",
                "expected": {"topic": "ise_iade", "status": "definite"},
                "missing_in_kb": ["4857 m.18"],
            },
            "missing_in_kb",
        ),
        (
            {
                "id": "SB-1",
                "question": "?",
                "expected": {"topic": "ise_iade", "status": "definite", "missing_in_kb": "x"},
            },
            "missing_in_kb",
        ),
        # An unquoted law number is an int in YAML; a künye is always text.
        (
            {
                "id": "SB-1",
                "question": "?",
                "expected": {"topic": "ise_iade", "status": "definite", "must_cite": [5434]},
            },
            "must_cite",
        ),
        (
            {
                "id": "SB-1",
                "question": "?",
                "expected": {"topic": "ise_iade", "status": "definite", "missing_in_kb": [6772]},
            },
            "missing_in_kb",
        ),
    ],
)
def test_a_case_without_its_topic_or_with_missing_in_kb_outside_expected_is_refused(
    tmp_path: Path, case: dict[str, Any], error: str
) -> None:
    path = tmp_path / "SB-1.yaml"
    path.write_text(yaml.safe_dump(case, allow_unicode=True), encoding="utf-8")

    with pytest.raises(ValueError, match=error):
        score_module.load_case(path)


@pytest.mark.parametrize("path", sorted(CASES.glob("*.yaml")), ids=lambda p: p.stem)
def test_every_case_scores_an_answer_without_failing(path: Path) -> None:
    case = score_module.load_case(path)
    answer = _fixture_answer("SB-001.answer.json")
    questions = [{"fact_key": key} for key in case["expected"].get("must_ask", [])[:1]]

    metrics = score_module.score(answer, case, {"questions": questions})

    assert {m.name for m in metrics} >= {"must_cite", "must_ask", "must_not", "formal_mode"}
    assert isinstance(score_module.must_cite_metric({}, case).detail, str)
    score_module.must_not_found(answer, case)
    score_module.unread_citations(answer, set())


def test_the_users_own_words_in_the_source_gap_are_not_scanned() -> None:
    case = {"expected": {"must_not": ["düşürüyor"]}}
    words = "İşveren ücretimi düşürüyor"
    answer = {
        "headline": "Kaynak yetersizdir.",
        "source_gap": {"given_facts": [{"key": "olay", "label": "Olay", "value": words}]},
    }

    assert score_module.progressive_found(answer) == []
    assert score_module.must_not_found(answer, case) == []
    # The label is the harness's wording and is still scanned.
    answer["source_gap"]["given_facts"][0]["label"] = words
    assert score_module.must_not_found(answer, case) == ["düşürüyor"]


@pytest.mark.parametrize("case_id", IDS)
def test_every_fixture_answer_gets_full_marks(case_id: str) -> None:
    case = score_module.load_case(CASES / f"{case_id}.yaml")
    # The labels of task 26a need the run's classification and read sources, which a fixture
    # lacks; `asks` is measured against the clarification given.
    for answer, clarification, flow in _fixture_answers(case_id):
        metrics = score_module.score(answer, case, clarification)
        assert {m.name for m in metrics if m.value is None} <= set(NEW_KEYS)
        # In the case flow `status` is the expected one only for one of the two answers.
        measured = [m for m in metrics if m.value is not None and (m.name != "status" or not flow)]
        assert all(m.value == 1.0 for m in measured), score_module.render(case_id, metrics)


def _bilgi(case_id: str) -> bool:
    case = score_module.load_case(CASES / f"{case_id}.yaml")
    return bool(case["expected"].get("question_type") == "bilgi")


def _fixture_answers(case_id: str) -> list[tuple[dict[str, Any], dict[str, Any], bool]]:
    """The fixture answers of a case, each with the clarification it followed and whether it is
    one of a case-flow scenario: the two answers of the scenario for a case; the general answer,
    after no question, for a bilgi question."""
    if _bilgi(case_id):
        return [(_fixture_answer(f"{case_id}.general.answer.json"), NO_QUESTIONS, False)]
    scenario = load(FIXTURES / f"{case_id}.scenario.json")
    clarification = score_module.load_clarification(FIXTURES / f"{case_id}.scenario.json")
    return [
        (_fixture_answer(n), clarification, True)
        for n in (scenario["on_skip"], scenario["on_complete"])
    ]


@pytest.mark.parametrize("case_id", IDS)
def test_one_fixture_answer_has_the_expected_status(case_id: str) -> None:
    case = score_module.load_case(CASES / f"{case_id}.yaml")
    statuses = [answer["status"] for answer, _, _ in _fixture_answers(case_id)]
    assert case["expected"]["status"] in statuses


def test_scorer_catches_what_it_should() -> None:
    case = score_module.load_case(CASES / "SB-016.yaml")
    clarification = score_module.load_clarification(FIXTURES / "SB-016.scenario.json")
    raw = _fixture_answer("SB-016.answer.json")
    raw["headline"] = "Cevap verilmiyor."
    raw["points"][0]["text"] += " SSİY m.102"
    for point in raw["points"]:
        for citation in point["citations"]:
            citation["ref"] = "9999 m.1"
    for row in raw["holding_map"]["rows"]:
        row["citation"]["ref"] = "9999 m.1"
    for citation in raw["holding_map"]["citations"]:
        citation["ref"] = "9999 m.1"
    raw["disclaimer"] = ""
    by_name = {m.name: m for m in score_module.score(raw, case, clarification)}
    assert by_name["headline"].value == 0.0
    assert by_name["must_not"].value < 1.0
    assert by_name["formal_mode"].value == 0.0
    assert by_name["must_cite"].value < 1.0
    assert by_name["disclaimer"].value == 0.0
    assert by_name["schema"].value == 0.0
    # must_ask cannot be measured without the clarification (SB-016 asks nothing since task 26b)
    # (IB-007 keeps a `must_ask`, now `ucret` since 29b-3; SB-001's list is empty since 29b-0.)
    asking = score_module.load_case(CASES / "IB-007.yaml")
    none = {m.name: m for m in score_module.score(_fixture_answer("SB-001.answer.json"), asking)}
    assert none["must_ask"].value is None


def test_a_headline_item_is_met_by_any_of_its_alternatives() -> None:
    case = {"expected": {"status": "definite", "headline_contains": ["toplu iş sözleşmesi|TİS"]}}

    def headline(text: str) -> float | None:
        metrics = {m.name: m for m in score_module.score({"headline": text}, case)}
        return metrics["headline"].value

    assert headline("TİS'ten doğan alacak") == 1.0
    assert headline("Toplu iş sözleşmesinden doğan alacak") == 1.0
    assert headline("Sözleşmeden doğan alacak") == 0.0
    # An alternative is matched from the start of a word, never inside one ("istisna").
    assert headline("Bu hâlde istisna uygulanmaz") == 0.0


def test_the_sb027_headline_is_met_by_the_softened_stem() -> None:
    # Round 4 wrote "devamsızlığın" (k -> ğ before a vowel); "devamsız" alone would be looser.
    case = score_module.load_case(CASES / "SB-027.yaml")
    r4 = "Devamsızlığın işveren tarafından öğrenildiği tarih bilinmediğinden kesin cevap verilemez."
    metrics = {m.name: m for m in score_module.score({"headline": r4}, case)}
    assert metrics["headline"].value == 1.0


def test_the_source_gap_answer_earns_no_status_or_headline() -> None:
    case = {"expected": {"status": "conditional", "headline_contains": ["verilemedi"]}}
    gap = {"topic": "T", "missing_sources": [], "given_facts": [], "next_step": "-"}
    answer = {"status": "conditional", "headline": "Cevap verilemedi.", "source_gap": gap}

    metrics = {m.name: m for m in score_module.score(answer, case)}

    assert metrics["status"].value == 0.0 and metrics["headline"].value == 0.0
    assert "source_gap" in metrics["status"].detail
    plain = {m.name: m for m in score_module.score({**answer, "source_gap": None}, case)}
    assert plain["status"].value == plain["headline"].value == 1.0


def cited(*refs: tuple[str, str]) -> dict[str, Any]:
    """An answer whose one point cites (ref, source_id) pairs."""
    return {"points": [{"citations": [{"ref": r, "source_id": s} for r, s in refs]}]}


def test_must_cite_leaves_the_sources_missing_in_the_kb_out_of_the_denominator() -> None:
    case = {
        "expected": {
            "must_cite": ["4857 m.18", "4857 m.17", "HMK m.92/2"],
            "missing_in_kb": ["HMK m.92/2"],
        }
    }

    metric = score_module.must_cite_metric(cited(("4857 m.18/1", "a")), case)

    assert metric.value == 0.5
    assert "4857 m.17" in metric.detail and "HMK" not in metric.detail
    # Nothing left to cite once every wanted source is missing: not measurable.
    case["expected"]["missing_in_kb"] = case["expected"]["must_cite"]
    assert score_module.must_cite_metric(cited(), case).value is None


def test_a_citation_of_a_source_the_run_did_not_read_is_found() -> None:
    answer = cited(("4857 m.18", "statute:4857:m18"), ("4857 m.25", "statute:4857:m25"))

    assert score_module.unread_citations(answer, {"statute:4857:m18"}) == ["4857 m.25"]
    assert score_module.unread_citations(answer, {"statute:4857:m18", "statute:4857:m25"}) == []


def run_row(case_id: str = "SB-001", **changes: Any) -> dict[str, Any]:
    """A case row of a run that meets every threshold."""
    row: dict[str, Any] = {
        "case_id": case_id,
        "expected_topic": "ise_iade",
        "topic": "ise_iade",
        "must_ask": 1.0,
        "must_cite": 1.0,
        "missing_in_kb": [],
        "must_not": [],
        "headline": 1.0,
        "mode": [],
        "unread": [],
        "drops": {"rows": 0, "points": 0, "branches": 0, "sentences": 0, "citations": 0},
        "issue_counts": {},
        "rounds": 1,
        "fallback": False,
        "substantive": True,
        "input_tokens": 1000,
        "output_tokens": 100,
        "cost": 0.1,
        "seconds": 2.0,
        "error": None,
    }
    return row | changes


def twenty(**changes_of: dict[str, Any]) -> list[dict[str, Any]]:
    """Twenty passing rows; `changes_of["SB-003"] = {...}` changes one of them."""
    ids = [f"SB-{n:03d}" for n in range(1, 21)]
    return [run_row(i, **changes_of.get(i.replace("-", "_"), {})) for i in ids]


def test_a_run_that_meets_every_threshold_passes() -> None:
    rows = twenty(SB_001={"must_ask": 0.6, "must_cite": None}, SB_002={"must_cite": 0.4})
    rows[12:] = [r | {"substantive": False, "fallback": True} for r in rows[12:]]

    assert score_module.acceptance(rows) == (True, [])


@pytest.mark.parametrize(
    ("rows", "reason"),
    [
        ([run_row(f"SB-{n:03d}", must_ask=0.7) for n in range(1, 21)], "must_ask ortalaması"),
        (twenty(SB_003={"must_ask": 0.4}), "SB-003"),
        ([run_row(f"SB-{n:03d}", must_cite=0.6) for n in range(1, 21)], "must_cite"),
        (twenty(SB_004={"must_not": ["kesin"]}), "must_not"),
        (twenty(SB_005={"mode": ["ediyor"]}), "kip"),
        (twenty(SB_006={"unread": ["4857 m.25"]}), "md.25"),
        ([run_row(f"SB-{n:03d}", substantive=n <= 11) for n in range(1, 21)], "esaslı"),
    ],
)
def test_a_run_below_a_threshold_fails_and_says_which(
    rows: list[dict[str, Any]], reason: str
) -> None:
    passed, reasons = score_module.acceptance(rows)

    assert not passed
    assert any(reason in r for r in reasons), reasons


def test_a_case_that_ended_in_an_error_is_its_own_reason() -> None:
    passed, reasons = score_module.acceptance(twenty(SB_007={"error": "kb_unavailable"}))

    assert not passed
    assert any("hata" in r and "SB-007" in r for r in reasons)


def test_a_run_stopped_by_the_budget_fails_with_the_cases_it_did_not_run() -> None:
    passed, reasons = score_module.acceptance(twenty()[:15], not_run=["SB-016", "SB-017"])

    assert not passed
    assert any("SB-016" in r and "SB-017" in r for r in reasons)


def test_the_substantive_threshold_scales_with_the_cases_run() -> None:
    rows = [run_row(f"SB-{n:03d}", substantive=n <= 3) for n in range(1, 6)]

    assert score_module.acceptance(rows) == (True, [])
    assert not score_module.acceptance(rows[:2] + [run_row("SB-009", substantive=False)] * 3)[0]


def test_the_table_has_a_row_per_case_a_total_and_the_verdict() -> None:
    rows = [
        run_row("SB-001"),
        run_row(
            "SB-003",
            expected_topic="calisma_kosulu_degisikligi",
            topic="genel",
            must_cite=None,
            missing_in_kb=["HMK m.92/2"],
            mode=["ediyor"],
            drops={"rows": 1, "points": 2, "branches": 0, "sentences": 3, "citations": 0},
            issue_counts={"progressive": 2},
            rounds=2,
            fallback=True,
            substantive=False,
            cost=None,
        ),
        run_row("SB-005", error="kb_unavailable", substantive=False, must_cite=0.0),
    ]

    table = score_module.render_table(rows, *score_module.acceptance(rows))
    lines = table.splitlines()

    assert lines[0].startswith("| vaka | şablon | must_ask | must_cite | kaynak eksik |")
    sb003 = next(line for line in lines if line.startswith("| SB-003"))
    assert "genel (beklenen calisma_kosulu_degisikligi)" in sb003
    assert "| 1/2/0/3/0 |" in sb003 and "progressive×2" in sb003
    assert "kaynak yetersiz" in sb003 and sb003.endswith("| 2 |")
    assert "hata: kb_unavailable" in next(line for line in lines if line.startswith("| SB-005"))
    total = next(line for line in lines if line.startswith("| toplam"))
    assert "2/3" in total  # templates matched
    assert "esaslı 1/3" in total
    assert "$0.20" in total
    # must_cite over every case (an error is 0) and over the answered ones only.
    assert "| %50 (cevaplı %100) |" in total
    assert "**FAIL**" in table and "kip" in table


def _without_new_keys(case: dict[str, Any]) -> dict[str, Any]:
    return case | {"expected": {k: v for k, v in case["expected"].items() if k not in NEW_KEYS}}


@pytest.mark.parametrize("path", sorted(CASES.glob("*.yaml")), ids=lambda p: p.stem)
def test_the_new_expectations_leave_the_old_metrics_and_score_as_they_were(path: Path) -> None:
    case = score_module.load_case(path)
    answer = _fixture_answer("SB-001.answer.json")
    clarification = {"questions": [{"fact_key": k} for k in case["expected"].get("must_ask", [])]}

    for given in (None, clarification):
        new = score_module.score(answer, case, given)
        old = score_module.score(answer, _without_new_keys(case), given)
        # A case without `asks` (every case before task 26a) keeps its score exactly.
        if "asks" not in case["expected"] or given is None:
            assert score_module.total(new) == score_module.total(old)
        assert [m for m in new if m.name not in NEW_KEYS] == [
            m for m in old if m.name not in NEW_KEYS
        ]
        # Without the run's labels and read sources, only `asks` can be measured.
        assert {m.name for m in new if m.name in NEW_KEYS and m.value is not None} <= {"asks"}


@pytest.mark.parametrize("case_id", IDS)
def test_the_fixture_answers_keep_their_score_with_the_labels_of_their_cases(case_id: str) -> None:
    case = score_module.load_case(CASES / f"{case_id}.yaml")
    assert "question_type" in case["expected"]
    for answer, clarification, _ in _fixture_answers(case_id):
        new = score_module.score(answer, case, clarification)
        old = score_module.score(answer, _without_new_keys(case), clarification)
        assert score_module.total(new) == score_module.total(old)


def test_must_read_is_the_share_of_the_wanted_sources_read() -> None:
    case = {"expected": {"must_read": ["4857 m.17", "4857 m.25", "2020/8 m.2.5"]}}

    metric = score_module.must_read_metric(case, ["4857 m.17", "2020/8 m.2.5", "5510 m.80"])

    assert metric.value == 2 / 3 and metric.detail == "4857 m.25"
    assert score_module.must_read_metric(case, None).value is None
    assert score_module.must_read_metric({"expected": {}}, ["4857 m.17"]).value is None
    # A source read covers a paragraph wanted of it, as must_cite does.
    paragraph = {"expected": {"must_read": ["4857 m.17/2"]}}
    assert score_module.must_read_metric(paragraph, ["4857 m.17"]).value == 0.0
    assert score_module.must_read_metric(paragraph, ["4857 m.17/2"]).value == 1.0


def test_the_labels_are_scored_from_the_classification_or_the_answer() -> None:
    case = {"expected": {"status": "definite", "question_type": "bilgi", "domain": "is_hukuku"}}

    def metrics(answer: dict[str, Any], classified: dict[str, Any] | None) -> dict[str, Any]:
        found = score_module.score(answer, case, classified=classified)
        return {m.name: m.value for m in found}

    assert metrics({}, None)["question_type"] is None
    assert metrics({}, {"question_type": "bilgi", "domain": "karma"})["question_type"] == 1.0
    assert metrics({}, {"question_type": "bilgi", "domain": "karma"})["domain"] == 0.0
    assert metrics({"question_type": "olay"}, None)["question_type"] == 0.0
    assert metrics({"question_type": "olay"}, None)["domain"] is None
    assert metrics({}, {"question_type": "olay"})["domain"] is None


@pytest.mark.parametrize(
    ("asks", "questions", "value"),
    [("none", 0, 1.0), ("none", 2, 0.0), ("some", 1, 1.0), ("some", 0, 0.0)],
)
def test_asks_says_whether_a_clarification_was_due(asks: str, questions: int, value: float) -> None:
    case = {"expected": {"asks": asks}}
    clarification = {"questions": [{"fact_key": f"k{i}"} for i in range(questions)]}

    assert score_module.asks_metric(case, clarification).value == value
    assert score_module.asks_metric(case, None).value is None
    assert score_module.asks_metric({"expected": {}}, clarification).value is None


@pytest.mark.parametrize(
    ("key", "value"),
    [("question_type", "kural"), ("domain", "is"), ("asks", "hepsi"), ("must_read", [4857])],
)
def test_a_case_with_an_unknown_label_is_refused(tmp_path: Path, key: str, value: Any) -> None:
    expected = {"topic": "kidem_ihbar", "status": "definite", key: value}
    path = tmp_path / "IB-9.yaml"
    path.write_text(
        yaml.safe_dump({"id": "IB-9", "question": "?", "expected": expected}), encoding="utf-8"
    )

    with pytest.raises(ValueError, match=key):
        score_module.load_case(path)


def test_every_source_a_case_must_read_is_readable_in_the_kb() -> None:
    manifest = load(EVAL / "kb_manifest.json")
    bands = manifest["statute"] | manifest["admin_act"]
    for path in sorted(CASES.glob("*.yaml")):
        case = score_module.load_case(path)
        for ref in case["expected"].get("must_read", []):
            assert bands.get(ref) in manifest["readable_bands"], f"{path.stem}: {ref}"


def test_the_new_cases_of_the_report_carry_their_labels() -> None:
    labels = {
        p.stem: (c["expected"]["question_type"], c["expected"]["asks"])
        for p in sorted(CASES.glob("IB-00[3-7].yaml"))
        if (c := score_module.load_case(p))
    }
    assert labels == {
        "IB-003": ("bilgi", "none"),
        "IB-004": ("bilgi", "none"),
        "IB-005": ("bilgi", "none"),
        "IB-006": ("bilgi", "none"),
        "IB-007": ("olay", "some"),
    }


# The question-first set (task 154a).
QUESTION_FIRST = EVAL / "question_first.yaml"


def test_the_question_first_set_loads_and_its_case_turns_take_the_case() -> None:
    cases = score_module.load_question_first(QUESTION_FIRST)
    by_id = {c["id"]: c for c in cases}

    assert len(cases) == 19
    assert sum(len(c["turns"]) > 1 for c in cases) == 4
    ib009 = by_id["IB-009"]["turns"][0]
    case = score_module.load_case(CASES / "IB-009.yaml")
    assert ib009["question"] == case["question"]
    assert ib009["must_cite"] == ["1475 m.14", "5510 Geçici 9"]
    assert "9000 gün" in ib009["must_not"]
    assert ib009["headline_contains"] == case["expected"]["headline_contains"]
    # The turn's own expectations win over its case's.
    assert (ib009["type"], ib009["asks"]) == ("bilgi", "none")
    assert ib009["must_not_ask"] == ["fesih_tarihi", "hizmet_suresi", "sevk_tarihi", "ucret"]
    follow_up = by_id["QF-014"]["turns"][1]
    assert (follow_up["question"], follow_up["no_fallback"]) == ("Olay tarihi 01.12.2026", True)
    for c in cases:
        for t in c["turns"]:
            assert t["type"] in ("bilgi", "olay") and t["asks"] in ("none", "any"), c["id"]


@pytest.mark.parametrize(
    ("turn", "error"),
    [
        ({"question": "q", "case": "IB-009", "type": "bilgi", "asks": "none"}, "one of them"),
        ({"question": "q", "type": "bilgi"}, "asks is one of"),
        ({"question": "q", "type": "x", "asks": "none"}, "type is one of"),
        ({"question": "q", "type": "olay", "asks": "some"}, "asks is one of"),
        ({"question": "q", "type": "olay", "asks": "any", "must_cite": "5510"}, "list of text"),
        ({"question": "q", "type": "olay", "asks": "any", "extra": 1}, "unknown keys"),
        ({"question": " ", "type": "olay", "asks": "any"}, "empty question"),
    ],
)
def test_a_malformed_turn_is_refused(tmp_path: Path, turn: dict[str, Any], error: str) -> None:
    path = tmp_path / "set.yaml"
    path.write_text(yaml.safe_dump({"cases": [{"id": "X", "turns": [turn]}]}), "utf-8")

    with pytest.raises(ValueError, match=error):
        score_module.load_question_first(path, CASES)


def _turn(**given: Any) -> dict[str, Any]:
    base = {
        "question": "q",
        "case": None,
        "type": "bilgi",
        "asks": "none",
        "must_not_ask": [],
        "must_cite": [],
        "must_not": [],
        "must_contain": [],
        "headline_contains": [],
        "no_fallback": False,
    }
    return base | given


def _metrics(turn: dict[str, Any], record: dict[str, Any]) -> dict[str, float | None]:
    return {m.name: m.value for m in score_module.score_turn(turn, record)}


def test_a_turn_is_scored_on_its_type_what_it_asked_and_its_answer() -> None:
    answer = {
        "headline": "Bir asgari ücret tutarında ceza uygulanır.",
        "points": [
            {
                "text": "Kendiliğinden verilmiş sayılır.",
                "citations": [{"ref": "2020/8 m.8.2.1", "quote": "9000 gün"}],
            }
        ],
        "source_gap": None,
    }
    turn = _turn(
        type="olay",
        must_not_ask=["defter_turu", "fiil"],
        must_cite=["2020/8 m.8.2.1", "5510 m.102"],
        must_not=["9000 gün"],
        must_contain=["kendiliğinden|tutanaktan önce", "iki asgari ücret"],
        headline_contains=["bir asgari ücret|1 asgari ücret"],
        no_fallback=True,
    )

    got = _metrics(turn, {"question_type": "olay", "asked": ["fiil"], "answer": answer})

    assert got == {
        "type": 1.0,
        "asks": 0.0,
        "must_not_ask": 0.5,
        "must_cite": 0.5,
        # A quote is the source's wording, not the answer's.
        "must_not": 1.0,
        "must_contain": 0.5,
        "headline_contains": 1.0,
        "no_fallback": 1.0,
    }


def test_a_turn_with_no_answer_or_a_fallback_fails_what_it_expects_of_the_answer() -> None:
    turn = _turn(asks="any", must_cite=["5510 m.102"], no_fallback=True)
    fallback = {"headline": "x", "points": [], "source_gap": {"missing_sources": []}}

    none = _metrics(turn, {"question_type": "olay", "asked": ["statu"], "answer": None})
    fell = _metrics(turn, {"question_type": "bilgi", "asked": [], "answer": fallback})

    assert (none["type"], none["asks"], none["must_cite"], none["no_fallback"]) == (
        0.0,
        None,
        0.0,
        0.0,
    )
    assert (fell["type"], fell["no_fallback"], fell["must_not"]) == (1.0, 0.0, None)


def test_the_turn_table_counts_what_the_154_acceptance_counts() -> None:
    rows = [
        {
            "case_id": "A",
            "turn": 1,
            "question_type": "bilgi",
            "asked": ["statu"],
            "metrics": {"type": 1.0, "asks": 0.0, "must_not_ask": 0.0, "no_fallback": None},
        },
        {
            "case_id": "A",
            "turn": 2,
            "question_type": "olay",
            "asked": [],
            "metrics": {"type": 0.0, "asks": 1.0, "must_not_ask": None, "no_fallback": 0.0},
        },
    ]

    totals = score_module.turn_totals(rows)
    table = score_module.render_turns(rows)

    assert totals["type_accuracy"] == 0.5
    assert (totals["asks_none_turns"], totals["asks_none_violations"]) == (2, 1)
    assert (totals["must_not_ask_violations"], totals["fallbacks"]) == (1, 1)
    assert "| A | 1 | bilgi | statu |" in table
    assert "`asks: none` turunda soru sorulan: 1/2" in table
