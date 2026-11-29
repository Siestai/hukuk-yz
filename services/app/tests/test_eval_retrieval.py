"""The retrieval eval's scoring and its question set (task 14); no database."""

import json
import uuid
from datetime import date
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.eval.retrieval import (
    DEFAULT_FILE,
    MISSING,
    NOT_READABLE,
    READABLE,
    build_result,
    category_share,
    collapse,
    expectation_status,
    matches,
    metrics,
    recall,
    reciprocal_rank,
    report,
    summary,
    unreadable,
)
from app.settings import TestBand
from tests.conftest import FakeEmbedder
from tests.test_search import index_all, set_band

STATUTE = {"category": "statute", "ref": "4857 m.18"}
DECISION = {"category": "decision", "chamber": "9. HD", "esas": "2016/28920", "karar": "2017/17860"}
HIT = {"category": "decision", "ref": "Yargıtay 9. HD, E. 2016/28920 K. 2017/17860, 09.11.2017"}


def test_matching() -> None:
    assert matches(STATUTE, {"category": "statute", "ref": "4857 m.18"})
    assert not matches(STATUTE, {"category": "statute", "ref": "4857 m.180"})
    assert not matches(STATUTE, {"category": "decision", "ref": "4857 m.18"})
    assert matches(DECISION, HIT)
    act = {"category": "admin_act", "ref": "2020/8 m.2.5"}
    assert matches(act, {"category": "admin_act", "ref": "2020/8 m.2.5"})
    assert matches(act, {"category": "admin_act", "ref": "2020/8 m.2.5.1.6"})
    assert not matches(act, {"category": "admin_act", "ref": "2020/8 m.2.50"})
    assert not matches(act, {"category": "admin_act", "ref": "2020/8 m.2"})
    assert not matches(act, {"category": "statute", "ref": "2020/8 m.2.5"})
    other = {"category": "decision", "ref": "Yargıtay 9. HD, E. 2016/289200 K. 2017/17860"}
    assert not matches(DECISION, other)
    nineteenth = {"category": "decision", "ref": "Yargıtay 19. HD, E. 2016/28920 K. 2017/17860"}
    assert not matches(DECISION, nineteenth)


def test_recall_counts_the_expected_sources_in_the_first_k() -> None:
    results = [
        {"category": "statute", "ref": "4857 m.5"},
        HIT,
        {"category": "statute", "ref": "4857 m.18"},
    ]
    assert recall([STATUTE, DECISION], results, 2) == 0.5
    assert recall([STATUTE, DECISION], results, 3) == 1.0
    assert recall([], results, 3) == 1.0


def test_report_lists_recall_and_misses() -> None:
    lines = report([{"id": "Q1", "expected": [STATUTE]}], [[]])
    assert lines[0] == "recall@5: 0.000 (1 questions)"
    assert "  Q1: 4857 m.18" in lines


ACT = {"category": "admin_act", "ref": "2020/8 m.2.5"}
ACT_HIT = {"category": "admin_act", "ref": "2020/8 m.2.5.1"}
OTHER = {"category": "statute", "ref": "4857 m.5"}
QUESTIONS = [
    {"id": "Q1", "expected": [STATUTE, ACT, DECISION]},
    {"id": "Q2", "expected": [{"category": "statute", "ref": "5510 m.28"}]},
]


def test_collapse_keeps_the_best_result_of_each_kunye() -> None:
    older = {"category": "statute", "ref": "4857 m.18", "valid_from": "2003-01-01"}
    ranked: list[dict[str, Any]] = [STATUTE, OTHER, older, {**HIT, "score": 1}, HIT]
    assert collapse(ranked) == [STATUTE, OTHER, {**HIT, "score": 1}]
    # the same ref in another category is another source
    assert len(collapse([STATUTE, {"category": "admin_act", "ref": "4857 m.18"}])) == 2


def test_reciprocal_rank() -> None:
    assert reciprocal_rank([STATUTE], [OTHER, STATUTE]) == 0.5
    assert reciprocal_rank([STATUTE, ACT], [OTHER, ACT_HIT, STATUTE]) == 0.5
    assert reciprocal_rank([STATUTE], [OTHER]) == 0.0


def test_metrics_count_a_kunye_once_and_skip_questions_without_expectation() -> None:
    ranked = [[OTHER, STATUTE, STATUTE, ACT_HIT], [OTHER]]
    m = metrics(QUESTIONS, ranked, ks=(2, 3, 4))
    # Q1: 4857 m.18 at 2; the act at 3 once the duplicate collapses; the decision never
    assert m["recall@2"] == 1 / 6 and m["recall@3"] == 1 / 3 and m["recall@4"] == 1 / 3
    assert m["mrr"] == (0.5 + 0.0) / 2
    assert m["questions"] == 2 and m["expected"] == 4
    only_acts = metrics(QUESTIONS, ranked, category="admin_act", ks=(3,))
    assert (
        only_acts["questions"] == 1 and only_acts["recall@3"] == 1.0 and only_acts["mrr"] == 1 / 3
    )
    none = metrics(QUESTIONS, ranked, category="decision", ks=(1,))
    assert none["recall@1"] == 0.0 and none["questions"] == 1
    empty = metrics([{"id": "Q", "expected": []}], [[]], ks=(5,))
    assert empty["recall@5"] is None and empty["mrr"] is None


def test_in_type_metrics_count_only_readable_expectations() -> None:
    status = {("Q1", 0): READABLE, ("Q1", 1): NOT_READABLE, ("Q1", 2): MISSING}
    ranked = [[STATUTE], [OTHER]]
    m = metrics(QUESTIONS, ranked, category="statute", status=status, ks=(1,))
    assert m["questions"] == 1 and m["expected"] == 1 and m["recall@1"] == 1.0
    assert metrics(QUESTIONS, ranked, category="admin_act", status=status)["questions"] == 0


def test_unreadable_lists_missing_and_not_readable_sources() -> None:
    status = {("Q1", 0): READABLE, ("Q1", 1): NOT_READABLE, ("Q2", 0): READABLE}
    bad = unreadable(QUESTIONS, status)
    assert [(b["question"], b["source"], b["why"]) for b in bad] == [
        ("Q1", "2020/8 m.2.5", NOT_READABLE),
        ("Q1", "9. HD E. 2016/28920 K. 2017/17860", MISSING),
    ]


def test_category_share_over_the_first_ten_kunye() -> None:
    ranked = [[STATUTE, ACT, HIT, HIT], [STATUTE]]
    share = category_share(ranked)
    assert share == {"statute": 0.5, "admin_act": 0.25, "decision": 0.25}
    assert category_share(ranked, 1) == {"statute": 1.0, "admin_act": 0.0, "decision": 0.0}
    assert category_share([]) == {}


def test_build_result_and_summary() -> None:
    status = {("Q1", 0): READABLE, ("Q2", 0): READABLE}
    ranked = [[STATUTE], [OTHER]]
    result = build_result(QUESTIONS, ranked, {"statute": ranked}, status, date(2026, 11, 29))
    assert result["as_of"] == "2026-11-29" and result["expected_total"] == 4
    assert result["in_type"]["statute"]["recall@5"] == 0.5
    assert len(result["unreadable"]) == 2
    text = "\n".join(summary(result))
    assert "as of 2026-11-29" in text and "unreadable expectations: 2/4" in text
    json.dumps(result)


def test_the_question_set_is_well_formed() -> None:
    questions = json.loads(DEFAULT_FILE.read_text(encoding="utf-8"))
    assert len(questions) == 18
    assert len({q["id"] for q in questions}) == 18
    for q in questions:
        assert q["question"] and q["expected"]
        for e in q["expected"]:
            assert e["category"] in {"statute", "decision", "admin_act"}
            assert (e["category"] != "decision" and e["ref"]) or e["esas"] and e["karar"]


async def test_expectation_status_follows_the_search_filters(
    kb_factory: async_sessionmaker[AsyncSession],
    statutes_loaded: dict[str, uuid.UUID],
    fake_embedder: FakeEmbedder,
) -> None:
    """Needs a database (skipped without DATABASE_URL, like the other `kb_factory` tests)."""
    await index_all(kb_factory, fake_embedder)
    await set_band(kb_factory, "medium")
    questions = [
        {
            "id": "Q",
            "expected": [
                {"category": "statute", "ref": "4857 m.18"},
                {"category": "statute", "ref": "4857 m.999"},
            ],
        }
    ]

    async def status(bands: tuple[TestBand, ...], day: date) -> list[str]:
        async with kb_factory() as session:
            found = await expectation_status(session, questions, as_of=day, bands=bands)
        return [found[("Q", i)] for i in range(2)]

    today = date(2026, 11, 29)
    assert await status(("high", "medium"), today) == [READABLE, MISSING]
    assert await status(("high",), today) == [NOT_READABLE, MISSING]
    assert await status((), today) == [NOT_READABLE, MISSING]
    assert await status(("high", "medium"), date(1990, 1, 1)) == [NOT_READABLE, MISSING]
