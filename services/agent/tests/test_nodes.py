"""Nodes (task 25d): the total read cap (priority order, never a silent drop of a must_read) and the
correction of a thin holding map."""

import logging
from collections.abc import Sequence
from datetime import date

import pytest
from agent_fakes import (
    M18_1,
    M18_4,
    FakeKb,
    Script,
    ask,
    hit,
    labour_law_hits,
    only,
    row,
    scripted,
    turn,
    unique_thread,
)
from langgraph.checkpoint.memory import InMemorySaver

from agent import nodes
from agent.api import RunRequest
from agent.graph import build_graph
from agent.llm import Llm, Models
from agent.nodes import TOTAL_READ_CAP, Deps, cap_sources
from agent.plan import Plan
from agent.sources import ReadSource, as_read_source
from agent.topics import SourceRef
from hukuk_models.chat import AnswerEvent

TODAY = date(2026, 10, 28)


def src(ref: str, category: str = "statute") -> ReadSource:
    found = as_read_source(
        hit(f"{category}:{ref}", ref, ref, f"{ref} metni burada", category=category)
    )
    assert found is not None
    return found


def refs(sources: Sequence[ReadSource]) -> list[str]:
    return [s.ref for s in sources]


def test_the_cap_keeps_must_read_then_named_then_parents_then_free_by_type() -> None:
    must = [
        SourceRef(ref="4857 m.18", category="statute"),
        SourceRef(ref="2020/8 m.2.5.1", category="admin_act"),
    ]
    read = [
        src("9. HD E.1/1 K.1/1", "decision"),
        src("2020/8 m.9.9", "admin_act"),
        src("4857 m.99"),
        src("2020/8 m.2.5", "admin_act"),  # parent of the must_read section
        src("2020/8 m.2.5.1", "admin_act"),
        src("4857 m.18"),
    ]
    named = {read[5].source_id}
    free = {read[0].source_id, read[1].source_id, read[2].source_id}

    kept, cut = cap_sources(read, must, named, free, cap=4)

    assert refs(kept) == [r.ref for r in read if r.ref in refs(kept)]  # read order kept
    assert set(refs(kept)) == {"4857 m.18", "2020/8 m.2.5.1", "2020/8 m.2.5", "4857 m.99"}
    assert [(c.ref, t) for c, t in cut] == [("2020/8 m.9.9", 5), ("9. HD E.1/1 K.1/1", 8)]


def test_the_free_sources_are_cut_in_k10_order_with_all_five_types() -> None:
    """Task 27c: within the free sources, statute, regulation, genelge (then the parents of free
    sections), general letter, decision; within a type the read order."""
    read = [
        src("9. HD E.1/1 K.1/1", "decision"),
        src("genel-yazi-2024-11-19-1 b.1", "general_letter"),
        src("2020/8 m.2.5", "admin_act"),  # a parent a free section brought in
        src("2020/8 m.9.9", "admin_act"),
        src("yonetmelik-yillik-ucretli-izin-yonetmeligi m.4", "regulation"),
        src("4857 m.99"),
        src("4857 m.98"),
    ]
    free = {s.source_id for s in read if s.ref != "2020/8 m.2.5"}

    tiers = {c.ref: t for c, t in cap_sources(read, [], set(), free, cap=0)[1]}
    kept, cut = cap_sources(read, [], set(), free, cap=3)

    assert tiers == {
        "4857 m.99": 3,
        "4857 m.98": 3,
        "yonetmelik-yillik-ucretli-izin-yonetmeligi m.4": 4,
        "2020/8 m.9.9": 5,
        "2020/8 m.2.5": 6,
        "genel-yazi-2024-11-19-1 b.1": 7,
        "9. HD E.1/1 K.1/1": 8,
    }
    assert refs(kept) == [
        "yonetmelik-yillik-ucretli-izin-yonetmeligi m.4",
        "4857 m.99",
        "4857 m.98",
    ]
    assert [c.ref for c, _ in cut] == [
        "2020/8 m.9.9",
        "2020/8 m.2.5",
        "genel-yazi-2024-11-19-1 b.1",
        "9. HD E.1/1 K.1/1",
    ]


def test_many_must_reads_never_exceed_the_cap_and_the_rest_are_cut_in_order() -> None:
    must = [SourceRef(ref=f"5510 m.{i}", category="statute") for i in range(1, 41)]
    read = [src(f"5510 m.{i}") for i in range(1, 41)] + [src("2020/8 m.1.1", "admin_act")]

    kept, cut = cap_sources(read, must, set(), set())

    assert len(kept) == TOTAL_READ_CAP == 30
    assert refs(kept) == [f"5510 m.{i}" for i in range(1, 31)]
    assert [c.ref for c, _ in cut][-1] == "2020/8 m.1.1"
    assert len(cut) == 11


def test_a_parent_read_twice_counts_once() -> None:
    parent = src("2020/8 m.2.5", "admin_act")
    read = [src("2020/8 m.2.5.1", "admin_act"), src("2020/8 m.2.5.2", "admin_act"), parent]
    must = [
        SourceRef(ref="2020/8 m.2.5.1", category="admin_act"),
        SourceRef(ref="2020/8 m.2.5.2", category="admin_act"),
    ]

    kept, cut = cap_sources(read, must, set(), set(), cap=3)

    assert len(kept) == 3 and cut == []


def test_the_parts_of_one_unit_count_as_one_source_against_the_cap() -> None:
    key = "yonetmelik-yillik-ucretli-izin-yonetmeligi"
    parts = [src(f"{key} m.4/{n}", "regulation") for n in (1, 2, 3)]
    statutes = [src("4857 m.17"), src("4857 m.18")]
    must = [SourceRef(ref=f"{key} m.4", category="regulation")]

    kept, cut = cap_sources([*parts, *statutes], must, set(), set(), cap=2)

    # The unit (three parts) and one free statute: two sources.
    assert refs(kept) == [*refs(parts), "4857 m.17"]
    assert [(c.ref, t) for c, t in cut] == [("4857 m.18", 3)]
    # A free unit is cut whole, never part of it.
    kept, cut = cap_sources([*statutes, *parts], [], set(), set(), cap=2)
    assert refs(kept) == ["4857 m.17", "4857 m.18"] and refs([c for c, _ in cut]) == refs(parts)


def holdings(*results: str) -> dict:  # type: ignore[type-arg]
    quotes = [M18_1, M18_4, M18_1 + " ", M18_4 + " "]
    return {"rows": [row("statute:4857:m18", quotes[i], r) for i, r in enumerate(results)]}


def build(script: Script) -> tuple:  # type: ignore[type-arg]
    model = scripted(script)
    deps = Deps(llm=Llm(Models(model, model)), kb=FakeKb(), today=lambda: TODAY)
    return build_graph(deps, InMemorySaver()), unique_thread()


async def run(script: Script) -> None:
    graph, thread = build(script)
    await turn(graph, ask(thread))
    only(await turn(graph, RunRequest(thread_id=thread, skip=True)), AnswerEvent)


async def test_a_one_row_not_applicable_draft_is_corrected_once_and_told_the_rows() -> None:
    script = Script(
        holding=holdings("not_applicable"),
        holding_retry={
            "rows": [
                row("statute:4857:m18", M18_1, "met", sub="1"),
                row("statute:4857:m18", M18_4, "unknown", sub="4"),
            ]
        },
    )

    await run(script)

    calls = script.of("holding")
    assert len(calls) == 2
    assert "dar kaldı" in calls[1] and "statute:4857:m18" in calls[1]
    assert "not_applicable dediğin satırlar" in calls[1]


async def test_a_mostly_not_applicable_draft_is_corrected_and_the_union_keeps_the_first_rows() -> (
    None
):
    first = holdings("met", "not_applicable", "not_applicable")
    first["rows"][1]["condition_quote"] = M18_4
    first["rows"][2]["condition_quote"] = " ".join(M18_4.split()[:6])
    script = Script(
        holding=first,
        holding_retry={"rows": [row("statute:4857:m18", M18_4, "met", sub="4")]},
    )
    graph, thread = build(script)
    await turn(graph, ask(thread))
    answer = only(await turn(graph, RunRequest(thread_id=thread, skip=True)), AnswerEvent).answer

    assert len(script.of("holding")) == 2
    quotes = {r.condition_quote for r in answer.holding_map.rows}
    # The first draft's row on M18_1 stays; the correction cannot reduce the rows.
    assert M18_1 in quotes and M18_4 in quotes


def test_a_must_read_that_is_also_named_is_tier_zero_and_a_named_non_must_read_is_tier_one() -> (
    None
):
    must = [SourceRef(ref="4857 m.18", category="statute")]
    read = [src("4857 m.17"), src("4857 m.99"), src("4857 m.18")]
    named = {read[0].source_id, read[2].source_id}  # m.18 must_read and named; m.17 named only

    kept, cut = cap_sources(read, must, named, {read[1].source_id}, cap=1)
    assert refs(kept) == ["4857 m.18"]
    assert [(c.ref, t) for c, t in cut] == [("4857 m.17", 1), ("4857 m.99", 3)]


def test_within_a_tier_the_read_order_stands() -> None:
    read = [src("4857 m.20"), src("4857 m.19")]
    kept, cut = cap_sources(read, [], set(), {s.source_id for s in read}, cap=1)
    assert refs(kept) == ["4857 m.20"]
    assert [c.ref for c, _ in cut] == ["4857 m.19"]


async def test_a_whole_act_must_read_partly_cut_is_missing_as_truncated(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    caplog.set_level(logging.INFO)

    def plan(*args, **kwargs) -> Plan:  # type: ignore[no-untyped-def]
        return Plan(
            as_of=TODAY,
            as_of_assumed=True,
            must_read=[SourceRef(ref="2020/8", category="admin_act")],
            queries=["metni burada"],
        )

    monkeypatch.setattr(nodes, "make_plan", plan)
    monkeypatch.setattr(nodes, "TOTAL_READ_CAP", 1)
    kb = FakeKb(
        [
            hit(f"admin_act:{r}", r, r, f"{r} metni burada", category="admin_act")
            for r in ("2020/8 m.2.5.1", "2020/8 m.2.5.2")
        ]
    )
    model = scripted(Script())
    deps = Deps(llm=Llm(Models(model, model)), kb=kb, today=lambda: TODAY)
    graph, thread = build_graph(deps, InMemorySaver()), unique_thread()
    await turn(graph, ask(thread))
    await turn(graph, RunRequest(thread_id=thread, skip=True))

    records = [r for r in caplog.records if r.name == "agent.trace"]
    out = {r.getMessage(): r.fields["output"] for r in records}["node retrieve"]  # type: ignore[attr-defined]
    assert out["read"] == ["2020/8 m.2.5.1"]
    assert {"ref": "2020/8", "reason": "truncated"} in out["missing_source"]


async def test_one_met_row_is_not_corrected() -> None:
    script = Script(holding=holdings("met"))
    await run(script)
    assert len(script.of("holding")) == 1


async def test_an_empty_draft_with_statutes_read_is_corrected() -> None:
    script = Script(
        holding={"rows": []},
        holding_retry={"rows": [row("statute:4857:m18", M18_1, "met", sub="1")]},
    )
    await run(script)
    assert len(script.of("holding")) == 2


async def test_a_healthy_draft_is_not_corrected() -> None:
    script = Script(holding=holdings("met", "unknown"))

    await run(script)

    assert len(script.of("holding")) == 1


async def test_no_correction_when_no_statute_and_no_must_read_was_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kb = FakeKb([h for h in labour_law_hits() if h.category != "statute"])
    script = Script(holding=holdings("not_applicable"))
    model = scripted(script)
    deps = Deps(llm=Llm(Models(model, model)), kb=kb, today=lambda: TODAY)
    graph = build_graph(deps, InMemorySaver())
    thread = unique_thread()
    await turn(graph, ask(thread))
    await turn(graph, RunRequest(thread_id=thread, skip=True))

    assert len(script.of("holding")) <= 1


async def test_a_must_read_over_the_total_cap_is_missing_as_truncated(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    caplog.set_level(logging.INFO)

    def plan(*args, **kwargs) -> Plan:  # type: ignore[no-untyped-def]
        return Plan(
            as_of=TODAY,
            as_of_assumed=True,
            must_read=[
                SourceRef(ref="4857 m.18", category="statute"),
                SourceRef(ref="4857 m.17", category="statute"),
            ],
            queries=[],
        )

    monkeypatch.setattr(nodes, "make_plan", plan)
    monkeypatch.setattr(nodes, "TOTAL_READ_CAP", 1)
    graph, thread = build(Script())
    await turn(graph, ask(thread))
    await turn(graph, RunRequest(thread_id=thread, skip=True))

    records = [r for r in caplog.records if r.name == "agent.trace"]
    out = {r.getMessage(): r.fields["output"] for r in records}["node retrieve"]  # type: ignore[attr-defined]
    assert out["read"] == ["4857 m.18"]
    assert out["missing_source"] == [{"ref": "4857 m.17", "reason": "truncated"}]
    assert out["read_cap"] == 1 and out["read_by_category"] == {"statute": 1}
    assert [c["ref"] for c in out["over_cap"]] == ["4857 m.17"]
