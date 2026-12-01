"""The retrieval eval (tasks 14, 25a): pure scoring and the question set, plus the database tests
of `expectation_status` and the `_run` plumbing (skipped without DATABASE_URL)."""

import json
import re
import uuid
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.eval.retrieval import (
    DEFAULT_FILE,
    MISSING,
    NOT_READABLE,
    READABLE,
    _run,
    _search_all,
    build_result,
    category_share,
    collapse,
    expectation_status,
    label,
    main,
    matches,
    metrics,
    recall,
    reciprocal_rank,
    report,
    summary,
    unreadable,
)
from app.models.chunk import Chunk
from app.search import GROUP_CATEGORIES
from app.settings import TestBand, get_settings
from tests.conftest import FakeEmbedder
from tests.test_chunk_index import load_decision
from tests.test_loaders_admin_acts import load_acts
from tests.test_loaders_documents import LOW_SHA, REG_SHA, low_regulation, regulation
from tests.test_loaders_documents import load as load_documents
from tests.test_search import _index_sections, index_all, set_band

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
    none = {"regulation": 0.0, "general_letter": 0.0}  # task 27c: every type is listed
    assert share == {"statute": 0.5, "admin_act": 0.25, "decision": 0.25, **none}
    assert category_share(ranked, 1) == {
        "statute": 1.0,
        "admin_act": 0.0,
        "decision": 0.0,
        **none,
    }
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
    # The 18 questions of tasks 14 and 24 stay first and are marked "t14"; task 26a adds its own
    # after them ("t26"), so a later measurement slices the old set by position or by `set`.
    assert [q["set"] for q in questions[:18]] == ["t14"] * 18
    assert len(questions) - 18 >= 14
    assert all(q["set"] == "t26" for q in questions[18:])
    assert len({q["id"] for q in questions}) == len(questions)
    # A new expectation is readable in the knowledge base (`eval/kb_manifest.json`).
    manifest = json.loads((DEFAULT_FILE.parents[1] / "kb_manifest.json").read_text("utf-8"))
    bands = manifest["statute"] | manifest["admin_act"]
    for q in questions[18:]:
        for e in q["expected"]:
            assert bands.get(e["ref"]) in manifest["readable_bands"], (q["id"], e["ref"])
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


def test_the_scoring_ignores_the_set_mark_of_a_question() -> None:
    marked = [{**q, "set": "t26"} for q in QUESTIONS]
    ranked = [[STATUTE], [OTHER]]
    status = {("Q1", 0): READABLE, ("Q2", 0): READABLE}

    assert metrics(marked, ranked) == metrics(QUESTIONS, ranked)
    assert build_result(marked, ranked, {}, status, date(2026, 11, 30)) == build_result(
        QUESTIONS, ranked, {}, status, date(2026, 11, 30)
    )


def test_collapse_keeps_every_result_without_a_ref() -> None:
    bare = {"category": "statute", "ref": None}
    assert len(collapse([bare, dict(bare), {"category": "statute"}, STATUTE, STATUTE])) == 4


def test_report_is_safe_for_an_empty_question_list() -> None:
    assert report([], [])[0] == "recall@5: 0.000 (0 questions)"


def test_main_rejects_a_limit_below_twenty(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--limit", "19"])
    assert exc.value.code == 2
    assert "--limit must be at least 20" in capsys.readouterr().err


async def test_expectation_status_for_a_genelge_section(
    kb_factory: async_sessionmaker[AsyncSession], fake_embedder: FakeEmbedder
) -> None:
    await load_acts(kb_factory)
    await _index_sections(kb_factory, fake_embedder)
    act = {"category": "admin_act", "ref": "2020/8 m.1"}
    questions = [
        {
            "id": "Q",
            "expected": [
                act,  # indexed in the high band
                {"category": "admin_act", "ref": "2020/8 m.1.4"},  # low band: indexed, unreadable
                {"category": "admin_act", "ref": "2020/8 m.7"},  # no such section
            ],
        }
    ]
    async with kb_factory() as session:
        found = await expectation_status(
            session, questions, as_of=date(2026, 11, 29), bands=("high", "medium")
        )
    assert [found[("Q", i)] for i in range(3)] == [READABLE, NOT_READABLE, MISSING]


async def test_expectation_status_for_a_decision(
    kb_factory: async_sessionmaker[AsyncSession], fake_embedder: FakeEmbedder
) -> None:
    await load_decision(kb_factory)
    await index_all(kb_factory, fake_embedder, articles=False)
    async with kb_factory() as session:
        ref = (
            await session.execute(select(Chunk.ref).where(Chunk.ref.is_not(None)).limit(1))
        ).scalar_one() or ""
    esas = re.search(r"E\. (\S+),? ", ref)
    karar = re.search(r"K\. ([^\s,]+)", ref)
    chamber = re.match(r"(?:Yargıtay )?(\d+\. HD)", ref)
    assert esas and karar and chamber, ref
    known = {
        "category": "decision",
        "chamber": chamber.group(1),
        "esas": esas.group(1).rstrip(","),
        "karar": karar.group(1),
    }
    unknown = {**known, "esas": "1999/1", "karar": "1999/2"}
    questions = [{"id": "Q", "expected": [known, unknown]}]

    async def status(bands: tuple[TestBand, ...]) -> list[str]:
        async with kb_factory() as session:
            found = await expectation_status(
                session, questions, as_of=date(2026, 11, 29), bands=bands
            )
        return [found[("Q", i)] for i in range(2)]

    await set_band(kb_factory, "medium")
    assert await status(("high", "medium")) == [READABLE, MISSING]
    assert await status(("high",)) == [NOT_READABLE, MISSING]


async def test_run_plumbs_category_and_per_category(
    kb_factory: async_sessionmaker[AsyncSession],
    statutes_loaded: dict[str, uuid.UUID],
    fake_embedder: FakeEmbedder,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    await index_all(kb_factory, fake_embedder)
    await set_band(kb_factory, "medium")
    questions = [
        {
            "id": "Q1",
            "question": "işçiyi haklı neden olmadan çıkarma",
            "expected": [{"category": "statute", "ref": "4857 m.18"}],
        },
        {
            "id": "Q2",
            "question": "karar sorusu",
            "expected": [DECISION],
        },
    ]
    file = tmp_path / "q.json"
    file.write_text(json.dumps(questions), encoding="utf-8")
    settings = get_settings().model_copy(update={"kb_test_source_bands": ("high", "medium")})
    monkeypatch.setattr("app.eval.retrieval.get_settings", lambda: settings)
    monkeypatch.setattr("app.eval.retrieval.make_embedder", lambda _s: fake_embedder)

    out = tmp_path / "out.json"
    ns = main_args(file, out, "--per-category")
    assert await _run(ns) == 0
    result = json.loads(out.read_text(encoding="utf-8"))
    assert set(result["in_type"]) == set(GROUP_CATEGORIES)
    assert result["questions"] == 2

    out2 = tmp_path / "out2.json"
    assert await _run(main_args(file, out2, "--category", "statute")) == 0
    only = json.loads(out2.read_text(encoding="utf-8"))
    assert only["questions"] == 1 and set(only["in_type"]) == {"statute"}
    assert only["overall"]["expected"] == 1

    # a category no question expects leaves nothing to run: message and a non-zero code
    file.write_text(json.dumps(questions[:1]), encoding="utf-8")
    assert await _run(main_args(file, out2, "--category", "decision")) == 2
    assert "no question left to run for --category decision" in capsys.readouterr().out


async def test_search_all_limits_to_the_categories(
    kb_factory: async_sessionmaker[AsyncSession],
    statutes_loaded: dict[str, uuid.UUID],
    fake_embedder: FakeEmbedder,
) -> None:
    await index_all(kb_factory, fake_embedder)
    await set_band(kb_factory, "medium")
    qs = [{"id": "Q", "question": "işçiyi haklı neden olmadan çıkarma"}]

    async def cats(categories: list[str] | None) -> set[str]:
        ranked = await _search_all(
            kb_factory,
            fake_embedder,
            qs,
            categories=categories,
            as_of=date(2026, 11, 29),
            bands=("high", "medium"),
            limit=20,
        )
        return {r["category"] for r in ranked[0]}

    assert await cats(["statute"]) == {"statute"}
    assert await cats(["decision"]) == set()


def main_args(file: Path, out: Path, *extra: str) -> Any:
    import argparse

    ns = argparse.Namespace(
        file=str(file),
        limit=20,
        as_of="2026-11-29",
        per_category=False,
        category=None,
        json=str(out),
    )
    for flag in extra:
        if flag == "--per-category":
            ns.per_category = True
        elif flag in ("statute", "admin_act", "decision"):
            ns.category = flag
    return ns


def test_a_document_expectation_matches_its_file_and_unit() -> None:
    """Task 27b: `{"category", "file_sha256", "unit"}`; a part or a subsection of the unit
    stands for it, and no unit means any unit of the document."""
    sha = "a" * 64
    hit = {"category": "regulation", "ref": "yonetmelik-x m.4/2", "file_sha256": sha}
    assert matches(
        {"category": "regulation", "file_sha256": sha, "unit": "m.4"}, {**hit, "unit": "m.4/2"}
    )
    assert matches(
        {"category": "regulation", "file_sha256": sha, "unit": None}, {**hit, "unit": "m.9"}
    )
    assert matches(
        {"category": "admin_act", "file_sha256": sha, "unit": "m.2.5"},
        {**hit, "category": "admin_act", "unit": "m.2.5.1"},
    )
    assert not matches(
        {"category": "regulation", "file_sha256": sha, "unit": "m.4"}, {**hit, "unit": "m.40"}
    )
    assert not matches(
        {"category": "regulation", "file_sha256": "b" * 64, "unit": None}, {**hit, "unit": "m.4"}
    )
    assert not matches(
        {"category": "general_letter", "file_sha256": sha, "unit": None}, {**hit, "unit": "m.4"}
    )
    assert label({"category": "regulation", "file_sha256": sha, "unit": None}) == (
        "regulation aaaaaaaaaaaa (any unit)"
    )


async def test_expectation_status_for_a_document(
    kb_factory: async_sessionmaker[AsyncSession],
) -> None:
    await load_documents(kb_factory, regulation(), low_regulation())
    questions = [
        {
            "id": "Q",
            "expected": [
                {"category": "regulation", "file_sha256": REG_SHA, "unit": "m.4"},
                {"category": "regulation", "file_sha256": REG_SHA, "unit": None},
                {"category": "regulation", "file_sha256": LOW_SHA, "unit": "m.1"},  # low band
                {"category": "regulation", "file_sha256": REG_SHA, "unit": "m.99"},
            ],
        }
    ]
    async with kb_factory() as session:
        found = await expectation_status(
            session, questions, as_of=date(2026, 11, 29), bands=("high", "medium")
        )
    assert [found[("Q", i)] for i in range(4)] == [READABLE, READABLE, NOT_READABLE, MISSING]
