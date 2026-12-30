"""Nodes (task 25d): the total read cap (priority order, never a silent drop of a must_read) and the
correction of a thin holding map."""

import logging
from collections.abc import Sequence
from datetime import date
from typing import Any, cast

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
from agent.llm import Llm, Models, Tier
from agent.llm_schemas import IntakeOutput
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


# Task 154a review: the intake decision (`nodes.decide_intake`) after a rule turn.


class _Intake(Llm):
    """The intake's analysis as given; the ask guard finds nothing stated."""

    def __init__(self, out: IntakeOutput) -> None:
        super().__init__(Models("fake", "fake"))
        self.out = out

    async def run[T](self, tier: Tier, output_type: type[T], instructions: str, prompt: str) -> T:
        from agent.llm_schemas import AskGuardOutput

        if output_type is IntakeOutput:
            return cast(T, self.out)
        assert output_type is AskGuardOutput
        return cast(T, AskGuardOutput(answers=[]))


def _after_a_rule_turn() -> nodes.Thread:
    from agent.facts import build_facts
    from agent.llm_schemas import IntakeFact
    from agent.topics import get_topic

    topic = get_topic("kidem_ihbar")
    first = IntakeOutput(
        topic=topic.id,
        title="Kıdem şartları",
        scope="genel",
        facts=[IntakeFact(key="soru_konusu", option="kidem_hakki", status="known")],
        needed_facts=[],
    )
    return nodes.Thread(
        facts=build_facts(topic, first, None, question="", today=TODAY),
        topic=topic.id,
        question_type="bilgi",
        question="Kıdem tazminatına hak kazanma şartları nelerdir",
        needed_facts=[],
    )


@pytest.mark.parametrize(
    ("message", "relation_by"),
    [("İşverenim 2 maaşımı ödemedi", "model"), ("15 yıl hizmetim var, 4/a", "code")],
)
async def test_a_fact_of_one_s_own_after_a_rule_turn_is_not_decided_bilgi_by_code(
    message: str, relation_by: str
) -> None:
    """A message that adds a fact of the user's own case continues the rule question, but code
    does not keep its `bilgi` type: the model's scope decides (here: a case)."""
    out = IntakeOutput(
        topic="kidem_ihbar", title="t", scope="somut", relation="devam", facts=[], needed_facts=[]
    )

    made = await nodes.decide_intake(_Intake(out), message, _after_a_rule_turn(), TODAY)

    assert (made.relation, made.relation_by) == ("devam", relation_by)
    assert (made.kind.question_type, made.kind.decided_by) == ("olay", "model")


async def test_a_date_alone_after_a_rule_turn_keeps_the_rule_question() -> None:
    out = IntakeOutput(topic="genel", title="t", scope="somut", relation="yeni", facts=[])

    made = await nodes.decide_intake(
        _Intake(out), "Olay tarihi 01.12.2026", _after_a_rule_turn(), TODAY
    )

    assert (made.relation, made.relation_by, made.continues) == ("devam", "code", True)
    assert (made.kind.question_type, made.kind.decided_by) == ("bilgi", "code_thread")
    assert made.asked == []


@pytest.mark.parametrize("message", ["2026 asgari ücret tutarı", "4447 sayılı Kanun ek 2. madde"])
async def test_a_short_new_query_with_a_bare_number_keeps_the_model_s_yeni(message: str) -> None:
    out = IntakeOutput(topic="genel", title="t", scope="genel", relation="yeni", facts=[])

    made = await nodes.decide_intake(_Intake(out), message, _after_a_rule_turn(), TODAY)

    assert (made.relation, made.relation_by, made.continues) == ("yeni", "model", False)
    assert made.asked_question == message


async def test_the_needed_facts_are_the_topic_s_keys_only_and_none_kept_asks_nothing() -> None:
    message = "3 yıl çalıştığım işyerinden 10.10.2026'da çıkarıldım, kıdem alabilir miyim"
    out = IntakeOutput(
        topic="kidem_ihbar",
        title="t",
        scope="somut",
        facts=[],
        needed_facts=["fesih_nedeni", "isci_sayisi", "fesih nedeni"],
    )

    made = await nodes.decide_intake(_Intake(out), message, nodes.Thread(), TODAY)

    # Only the template's key is kept, asked and (via `made.needed`) traced.
    assert made.needed == ["fesih_nedeni"]
    assert made.asked == ["fesih_nedeni"]

    misspelled = out.model_copy(update={"needed_facts": ["fesihnedeni"]})
    made = await nodes.decide_intake(_Intake(misspelled), message, nodes.Thread(), TODAY)

    # No analysis left: nothing is asked, the unknown facts stay branches (task 29b-1).
    assert made.needed is None
    assert made.asked == []


async def test_the_template_free_path_asks_nothing_even_when_the_model_needs_its_facts() -> None:
    """Task 154d (IB-011 live): the general template's date and status are the scope of the rule,
    written as branches or assumptions; the model's `needed_facts` does not make them asked."""
    message = (
        "Bazı çalışanlara maaşı nakit ödediğim müfettiş raporuyla ortaya çıktı. Asgari ücret "
        "desteğini ve SGK teşviklerini kaybeder miyim?"
    )
    out = IntakeOutput(
        topic="genel", title="t", scope="somut", facts=[], needed_facts=["olay_tarihi", "statu"]
    )

    made = await nodes.decide_intake(_Intake(out), message, nodes.Thread(), TODAY)

    assert made.kind.question_type == "olay"
    assert made.needed == ["olay_tarihi", "statu"]
    assert (made.asked, made.guard) == ([], None)


EVENT_AHEAD = (
    "2.3.2006'da işe girdim, şu an 5800 prim günüm var. Kıdem tazminatımı alıp yaşlılık "
    "aylığı için işten en erken hangi tarihte çıkabilirim?"
)


@pytest.mark.parametrize("needed", [["fesih_tarihi"], None])
async def test_the_date_of_an_event_the_question_asks_the_time_of_is_never_needed(
    needed: list[str] | None,
) -> None:
    """Task 154d (QF-005 live): the termination has not happened, its time is what is asked: its
    date is neither asked nor a branch, whatever the model's analysis (or with none)."""
    from agent.llm_schemas import IntakeFact

    out = IntakeOutput(
        topic="kidem_ihbar",
        title="t",
        scope="somut",
        facts=[
            IntakeFact(key="soru_konusu", option="kidem_hakki", status="known"),
            IntakeFact(key="fesih_nedeni", option="isci_emeklilik", status="known"),
        ],
        needed_facts=needed,
    )

    made = await nodes.decide_intake(_Intake(out), EVENT_AHEAD, nodes.Thread(), TODAY)

    assert made.event_ahead
    assert made.kind.question_type == "olay"
    assert made.needed is not None and "fesih_tarihi" not in made.needed
    assert made.asked == []
    if needed is not None:
        assert made.needed == []


@pytest.mark.parametrize(
    ("message", "topic", "event_date"),
    [
        (
            "İşten çıkarıldım, en geç ne zaman işe iade davası açabilirim?",
            "ise_iade",
            "bildirim_tarihi",
        ),
        (
            "İşçim 3 gün devamsızlık yaptı, en geç ne zaman fesih yapabilirim?",
            "hakli_fesih_devamsizlik",
            "olay_tarihi",
        ),
    ],
)
@pytest.mark.parametrize("from_model", [True, False])
async def test_a_deadline_after_a_past_event_still_needs_that_event_s_date(
    message: str, topic: str, event_date: str, from_model: bool
) -> None:
    """154d review: the event happened; the time limit runs from its date, which the guard must
    not drop (the costly error): asked when the model needs it, a branch of the answer when there
    is no analysis (nothing is asked then, task 29b-1)."""
    out = IntakeOutput(
        topic=topic,
        title="t",
        scope="somut",
        facts=[],
        needed_facts=[event_date] if from_model else None,
    )

    made = await nodes.decide_intake(_Intake(out), message, nodes.Thread(), TODAY)

    assert not made.event_ahead
    assert made.kind.question_type == "olay"
    assert made.needed is None or event_date in made.needed
    assert (event_date in made.asked) == from_model


async def test_a_question_that_asks_no_time_still_asks_the_event_date() -> None:
    message = "İşverenim beni çıkardı, kıdem tazminatı alabilir miyim?"
    out = IntakeOutput(
        topic="kidem_ihbar", title="t", scope="somut", facts=[], needed_facts=["fesih_tarihi"]
    )

    made = await nodes.decide_intake(_Intake(out), message, nodes.Thread(), TODAY)

    assert not made.event_ahead
    assert made.asked == ["fesih_tarihi"]


async def test_a_general_conditions_question_after_a_rule_turn_stays_bilgi() -> None:
    """Task 154d (QF-011 turn 2 live): after a rule turn the model took the entry-date question
    for a case and asked the service time; the scope date makes it bilgi in code."""
    message = (
        "5.6.2005 tarihinde işe başlayan kişi yaşlılık aylığı nedeniyle kıdem tazminatını hangi "
        "koşullarla alır"
    )
    out = IntakeOutput(
        topic="kidem_ihbar",
        title="t",
        scope="somut",
        relation="yeni",
        facts=[],
        needed_facts=["hizmet_suresi"],
    )

    made = await nodes.decide_intake(_Intake(out), message, _after_a_rule_turn(), TODAY)

    assert (made.kind.question_type, made.kind.decided_by) == ("bilgi", "code_rule")
    assert made.asked == []


async def test_a_new_question_drops_the_earlier_facts_the_model_copied() -> None:
    from agent.llm_schemas import IntakeFact

    out = IntakeOutput(
        topic="kidem_ihbar",
        title="t",
        scope="genel",
        relation="yeni",
        facts=[
            IntakeFact(key="soru_konusu", option="ihbar", status="known"),
            IntakeFact(key="hizmet_suresi", value="3 yıl", status="known"),
        ],
        needed_facts=[],
    )

    made = await nodes.decide_intake(
        _Intake(out),
        "İhbar tazminatına hak kazanma koşulları nelerdir?",
        _after_a_rule_turn(),
        TODAY,
    )

    given = {f.key for f in made.facts.facts if f.status != "unknown"}
    assert given == {"soru_konusu"}


async def test_a_new_question_keeps_the_option_the_model_picked_from_it() -> None:
    """154b review, QF-011 turn 3: the IB-008 question after kıdem questions. `fiil` is not in
    the earlier facts and its long label is not in the message: the model's pick stays, and
    nothing is asked."""
    from agent.llm_schemas import IntakeFact

    out = IntakeOutput(
        topic="idari_para_cezasi",
        title="t",
        scope="somut",
        relation="yeni",
        facts=[
            IntakeFact(key="fiil", option="ise_giris_gec", status="known"),
            IntakeFact(key="kendiliginden", option="kendiliginden", status="known"),
        ],
    )
    message = (
        "Denetim esnasında 1 kişinin işe giriş bildirgesi olmadığı denetöenler tarafından "
        "farkediliyor. İşveren işçinin işe girişini tutanak saatinden önce kendiliğinden 2 gün "
        "öncesine veriyor. Ceza ne olur"
    )

    made = await nodes.decide_intake(_Intake(out), message, _after_a_rule_turn(), TODAY)

    assert (made.relation, made.kind.question_type) == ("yeni", "olay")
    fiil = next(f for f in made.facts.facts if f.key == "fiil")
    assert fiil.status == "known"
    assert made.asked == []


async def test_a_new_question_drops_an_earlier_option_its_message_does_not_name() -> None:
    """The model gives the option the earlier facts held, the message does not name it: copied,
    dropped. Another option of the same fact the earlier facts did not hold stays."""
    from agent.llm_schemas import IntakeFact

    def made_with(option: str) -> IntakeOutput:
        return IntakeOutput(
            topic="kidem_ihbar",
            title="t",
            scope="genel",
            relation="yeni",
            facts=[IntakeFact(key="soru_konusu", option=option, status="known")],
            needed_facts=[],
        )

    message = "İşten ayrılan işçi hangi hakları alır?"
    copied = await nodes.decide_intake(
        _Intake(made_with("kidem_hakki")), message, _after_a_rule_turn(), TODAY
    )
    picked = await nodes.decide_intake(
        _Intake(made_with("esas_ucret")), message, _after_a_rule_turn(), TODAY
    )

    def state(made: nodes.IntakeDecision) -> str:
        return next(f.status for f in made.facts.facts if f.key == "soru_konusu")

    assert state(copied) == "unknown"
    assert state(picked) == "known"


async def test_a_rule_question_asks_nothing_and_a_case_asks_only_the_ask_role() -> None:
    """Task 29b-1: KURAL asks nothing even when the model lists facts; UYGULAMA asks the facts of
    the role `ask` only, the template defaults are assumed, the branch facts are carried."""
    from agent.llm_schemas import IntakeFact

    facts = [IntakeFact(key="kidem", value="5 ay", status="known")]
    listed = {
        "needed_facts": ["isci_sayisi", "onceki_donem"],
        "branch_facts": ["sozlesme_turu"],
        "assumed_facts": [{"key": "yer_alti", "value": "Yer altı işi değildir."}],
    }
    case = IntakeOutput(
        topic="ise_iade",
        title="t",
        scope="somut",
        facts=facts,
        **listed,
    )
    rule = case.model_copy(update={"scope": "genel"})
    question = "5 ay kıdeme sahip bir işçi işe iade davası açabilir mi?"
    rule_question = "Kıdem tazminatına hak kazanma koşulları nelerdir"

    made = await nodes.decide_intake(_Intake(case), question, nodes.Thread(), TODAY)
    ruled = await nodes.decide_intake(_Intake(rule), rule_question, nodes.Thread(), TODAY)

    assert made.kind.question_type == "olay"
    assert made.asked == ["isci_sayisi"]
    assert made.branch == ["sozlesme_turu"]
    assert [a.key for a in made.assumptions] == ["onceki_donem", "yer_alti"]
    assert ruled.kind.question_type == "bilgi"
    assert ruled.asked == []


def test_a_draft_without_an_analysis_makes_no_branch_of_a_fact_with_a_default() -> None:
    """Task 29b-1 review: `needed_facts` None (an old record) would make every critical unknown
    fact a required branch of the draft, `onceki_donem` too, though it is assumed at its default."""
    from agent.topics import get_topic

    topic = get_topic("ise_iade")

    legacy = nodes.draft_needed(topic, None, [])

    assert "onceki_donem" not in legacy and "isci_sayisi" in legacy
    assert nodes.draft_needed(topic, ["isci_sayisi"], ["kisaltma"]) == ["isci_sayisi", "kisaltma"]


async def test_an_olay_question_with_an_empty_analysis_is_flagged_not_asked() -> None:
    """Task 29b-1 review: no `needed_facts` and no `deciding_fact` on an olay question: no
    question (the rule is unchanged), but the empty analysis is flagged (trace and log)."""
    from agent.llm_schemas import IntakeFact

    facts = [IntakeFact(key="kidem", value="5 ay", status="known")]
    empty = IntakeOutput(topic="ise_iade", title="t", scope="somut", facts=facts, needed_facts=[])
    deciding = empty.model_copy(update={"deciding_fact": "kidem"})
    question = "5 ay kıdeme sahip bir işçi işe iade davası açabilir mi?"

    made = await nodes.decide_intake(_Intake(empty), question, nodes.Thread(), TODAY)

    assert made.asked == [] and made.kind.question_type == "olay"
    assert nodes.empty_analysis(made) is True
    assert (
        nodes.empty_analysis(
            await nodes.decide_intake(_Intake(deciding), question, nodes.Thread(), TODAY)
        )
        is False
    )


async def test_a_date_fact_is_a_branch_where_the_answer_is_a_list_of_steps() -> None:
    """Task 29b-1 review: when the answer is a list of steps (`usul`, no `sure`/`tutar`), the event
    date is a branch, not a question; with a time limit (`sure`), or no aspect at all (a
    condition question: the date picks the law in force), it stays in the role `ask`."""
    from agent.llm_schemas import IntakeFact

    facts = [IntakeFact(key="kidem", value="5 ay", status="known")]
    question = "5 ay kıdemli bir işçi, işten çıkarılınca bu durumda ne yapmalıdır?"

    def intake(aspects: list) -> IntakeOutput:  # type: ignore[type-arg]
        return IntakeOutput(
            topic="ise_iade",
            title="t",
            scope="somut",
            facts=facts,
            asked_aspects=aspects,
            needed_facts=["bildirim_tarihi", "isci_sayisi"],
        )

    steps = await nodes.decide_intake(_Intake(intake(["usul"])), question, nodes.Thread(), TODAY)
    limit = await nodes.decide_intake(_Intake(intake(["sure"])), question, nodes.Thread(), TODAY)

    assert steps.asked == ["isci_sayisi"] and steps.branch == ["bildirim_tarihi"]
    assert steps.needed == ["isci_sayisi"]
    assert "bildirim_tarihi" in limit.asked and limit.branch == []
    plain = await nodes.decide_intake(_Intake(intake([])), question, nodes.Thread(), TODAY)
    assert "bildirim_tarihi" in plain.asked


def _gap_state(rows: list[dict[str, Any]], **state: Any) -> Any:
    return {"rows": rows, "assumed_rows": [], "gap_read": None, **state}


def test_the_gap_read_triggers_on_an_unknown_row_or_no_row() -> None:
    from agent_fakes import M18_1, row

    from agent.nodes import gap_trigger

    def rows(*results: str) -> list[dict[str, Any]]:
        out = []
        for result in results:
            made = row("statute:4857:m18", M18_1, result)
            out.append(
                {
                    "condition": made["condition"],
                    "condition_quote": M18_1,
                    "citation": {
                        "source_id": "statute:4857:m18",
                        "category": "statute",
                        "label": "4857 m.18",
                        "ref": "4857 m.18",
                        "review_status": "approved",
                        "verification": "not_applicable",
                        "quote": M18_1,
                    },
                    "result": result,
                }
            )
        return out

    assert gap_trigger(_gap_state(rows("met", "unknown"))) == "unknown_rows"
    assert gap_trigger(_gap_state([])) == "no_rows"
    assert gap_trigger(_gap_state(rows("met", "not_met"))) is None
    # Once per question; a rule map (bilgi) is `unknown` by code and never triggers.
    assert gap_trigger(_gap_state(rows("unknown"), gap_read={"read": []})) is None
    assert gap_trigger(_gap_state(rows("unknown"), question_type="bilgi")) is None
    # An unknown row that an assumed fact alone causes is no gap.
    state = _gap_state(rows("unknown"), assumed_rows=[["statute:4857:m18", M18_1.casefold()]])
    assert gap_trigger(state) is None
