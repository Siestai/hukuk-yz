"""The facts and the clarification, from the template: who is asked what, and how an answer fills
the fact."""

from datetime import UTC, date, datetime

import pytest

from agent.facts import (
    GuardResult,
    apply_answers,
    build_facts,
    clarification_for,
    critical_unknown,
    event_date_of,
    fact_roles,
    guard_fill,
    holds,
    holds_known,
    needed_without,
    stated_in,
    status_order,
    today_tr,
)
from agent.llm_schemas import GuardFact, IntakeFact, IntakeOutput
from agent.topics import Topic, get_topic
from hukuk_models.chat import CaseFacts, Clarification, ClarificationAnswer, Fact

TOPIC = get_topic("ise_iade")


def intake(*facts: IntakeFact, event: date | None = None) -> IntakeOutput:
    return IntakeOutput(topic="ise_iade", title="İşe iade", event_date=event, facts=list(facts))


TODAY = date(2026, 10, 28)


def build(
    topic: Topic, extracted: IntakeOutput, previous: CaseFacts | None, question: str = ""
) -> CaseFacts:
    return build_facts(topic, extracted, previous, question=question, today=TODAY)


KIDEM = IntakeFact(key="kidem", value="5 ay", status="known")


def statuses(facts: CaseFacts) -> dict[str, str]:
    return {f.key: f.status for f in facts.facts}


def test_the_facts_are_the_templates_and_what_the_question_does_not_say_is_unknown() -> None:
    facts = build(TOPIC, intake(KIDEM), None)

    assert [f.key for f in facts.facts] == [f.key for f in TOPIC.facts]
    assert statuses(facts)["kidem"] == "known"
    assert statuses(facts)["isci_sayisi"] == "unknown"
    assert facts.title == "İşe iade"


def test_a_long_title_is_cut_at_a_word_boundary_and_an_empty_one_is_the_templates() -> None:
    long = "Kamu görevlisinin ölüm toptan ödemesi, 01.09.2026 tarihinden sonraki ödeme"
    out = IntakeOutput(topic="ise_iade", title=long, facts=[])
    assert build(TOPIC, out, None).title == "Kamu görevlisinin ölüm toptan ödemesi"
    blank = IntakeOutput(topic="ise_iade", title="  ", facts=[])
    assert build(TOPIC, blank, None).title == TOPIC.title


def test_a_fact_the_model_invents_is_left_out() -> None:
    facts = build(TOPIC, intake(IntakeFact(key="maas", value="50.000", status="known")), None)

    assert "maas" not in statuses(facts)


def test_a_value_that_is_an_option_becomes_the_options_label() -> None:
    facts = build(
        TOPIC, intake(IntakeFact(key="sozlesme_turu", value="belirsiz", status="known")), None
    )

    fact = next(f for f in facts.facts if f.key == "sozlesme_turu")
    assert (fact.value, fact.status) == ("Belirsiz süreli", "known")


def test_assumed_never_needs_the_users_word_for_it() -> None:
    said = IntakeFact(key="yer_alti", value="hayir", status="assumed_never")
    silent = IntakeFact(key="onceki_donem", value=None, status="assumed_never")

    facts = build(TOPIC, intake(said, silent), None)

    assert statuses(facts)["yer_alti"] == "assumed_never"
    assert statuses(facts)["onceki_donem"] == "unknown"


def test_earlier_turns_fill_what_this_question_does_not_say() -> None:
    first = build(TOPIC, intake(KIDEM), None)
    again = build(TOPIC, intake(), first)

    assert statuses(again)["kidem"] == "known"


def test_only_unknown_critical_facts_are_asked_in_the_order_of_the_template() -> None:
    facts = build(
        TOPIC, intake(KIDEM, IntakeFact(key="isci_sayisi", value="gte_30", status="known")), None
    )

    assert critical_unknown(TOPIC, facts) == [
        "sozlesme_turu",
        "bildirim_tarihi",
        "onceki_donem",
        "yer_alti",
        "kisaltma",
    ]
    clarification = clarification_for(TOPIC, facts, {})
    assert clarification is not None
    assert [q.id for q in clarification.questions] == ["q1", "q2", "q3", "q4", "q5"]
    assert clarification.questions[0].text == "İş sözleşmesi belirsiz süreli mi?"
    assert clarification.questions[0].input.allow_unknown
    assert clarification.questions[0].source_refs == []


def test_only_the_needed_facts_of_the_question_analysis_are_asked() -> None:
    """Task 154a: the analysis names the facts that change this answer; the template's critical
    unknown facts bound them (a key the template has not, or one that is not critical, adds
    nothing), and the order stays the template's."""
    facts = build(TOPIC, intake(KIDEM), None)
    everything = critical_unknown(TOPIC, facts)

    needed = ["bildirim_tarihi", "isci_sayisi", "maas", "kidem"]
    asked = critical_unknown(TOPIC, facts, needed)

    assert asked == ["isci_sayisi", "bildirim_tarihi"]
    assert set(asked) < set(everything)
    clarification = clarification_for(TOPIC, facts, {}, needed=needed)
    assert clarification is not None
    assert [q.fact_key for q in clarification.questions] == asked


def test_an_empty_analysis_asks_nothing_and_no_analysis_asks_as_before() -> None:
    facts = build(TOPIC, intake(KIDEM), None)

    assert critical_unknown(TOPIC, facts, []) == []
    assert clarification_for(TOPIC, facts, {}, needed=[]) is None
    # No `needed_facts` (an intake recorded before task 154a, an old fake): every critical
    # unknown fact, as before.
    assert critical_unknown(TOPIC, facts, None) == critical_unknown(TOPIC, facts)
    assert IntakeOutput(topic="ise_iade", title="t", facts=[]).needed_facts is None


def test_the_roles_of_the_unknown_facts_follow_the_filters_and_the_template_defaults() -> None:
    """Task 29b-1: ask (S4), branch (S3, at most two), assume (S2). A fact with a template default
    is assumed whatever the model listed; a fact keeps its first role; a given fact has none."""
    facts = build(TOPIC, intake(KIDEM), None)
    out = IntakeOutput(
        topic="ise_iade",
        title="t",
        facts=[],
        needed_facts=["isci_sayisi", "onceki_donem", "no_such_fact"],
        branch_facts=["isci_sayisi", "sozlesme_turu", "yer_alti", "kidem"],
        assumed_facts=[
            {"key": "kisaltma", "value": "Sözleşmeyle kısaltma yoktur."},
            {"key": "yer_alti", "value": "Yer altı işi değildir."},
            {"key": "bildirim_tarihi"},
        ],
    )

    roles = fact_roles(TOPIC, facts, out)

    assert roles.ask == ["isci_sayisi"]
    # The schema cut the branch list to its first two (`isci_sayisi`, `sozlesme_turu`); the first
    # is asked, so only the second is a branch. `yer_alti` is left to the model's assumption.
    assert roles.branch == ["sozlesme_turu"]
    assert [(a.key, a.value) for a in roles.assume] == [
        ("onceki_donem", TOPIC.fact("onceki_donem").default),  # type: ignore[union-attr]
        ("kisaltma", "Sözleşmeyle kısaltma yoktur."),
        ("yer_alti", "Yer altı işi değildir."),
    ]


def test_no_analysis_gives_no_ask_role_and_a_default_is_assumed_only_in_its_branch() -> None:
    topic = get_topic("idari_para_cezasi")
    first = build(topic, IntakeOutput(topic=topic.id, title="t", facts=[]), None)
    legacy = fact_roles(topic, first, IntakeOutput(topic=topic.id, title="t", facts=[]))

    # No analysis: nothing asked, no branch; the template's default (also a non-critical fact's) is
    # still assumed (task 29b-1 review).
    assert legacy.ask is None and legacy.branch == []
    assert [a.key for a in legacy.assume] == ["onceki_tespit_tarihi"]

    invalid = build(
        topic,
        IntakeOutput(
            topic=topic.id,
            title="t",
            facts=[IntakeFact(key="fiil", option="bordro_gecersiz", value="x", status="known")],
        ),
        None,
    )
    out = IntakeOutput(topic=topic.id, title="t", facts=[], needed_facts=["tutanakla_teslim"])
    roles = fact_roles(topic, invalid, out)

    assert roles.ask == []
    assert [a.key for a in roles.assume] == ["onceki_tespit_tarihi", "tutanakla_teslim"]


def test_a_follow_up_with_the_ask_role_asks_only_those_and_never_a_default() -> None:
    from agent.facts import follow_up

    topic = get_topic("idari_para_cezasi")
    facts = build(topic, IntakeOutput(topic=topic.id, title="t", facts=[]), None)
    first = clarification_for(topic, facts, {}, needed=["fiil"])
    assert first is not None
    answered = apply_answers(
        topic,
        first,
        [ClarificationAnswer(question_id="q1", value="bordro_gecersiz")],
        facts,
        today=TODAY,
    )

    def keys(c: Clarification | None) -> list[str]:
        return [q.fact_key for q in c.questions] if c else []

    everything = follow_up(topic, first, answered, {}, previous=facts)
    asked = follow_up(
        topic, first, answered, {}, previous=facts, needed=["tutanakla_teslim", "odeme_sekli"]
    )

    assert {"tutanakla_teslim", "odeme_sekli", "defter_turu"} <= set(keys(everything))
    assert keys(asked) == ["odeme_sekli"]
    assert follow_up(topic, first, answered, {}, previous=facts, needed=[]) is None


def test_a_follow_up_asks_the_facts_its_branch_opens_whatever_the_analysis_named() -> None:
    """Task 154a review: the analysis judged the facts before the user's answer opened the
    branch, so the branch's facts are asked as in task 26c, not filtered by `needed_facts`."""
    from agent.facts import follow_up

    topic = get_topic("kidem_ihbar")
    facts = build(
        topic,
        IntakeOutput(
            topic=topic.id,
            title="Kıdem",
            facts=[IntakeFact(key="soru_konusu", option="kidem_hakki", status="known")],
        ),
        None,
    )
    first = clarification_for(topic, facts, {}, needed=["fesih_nedeni"])
    assert first is not None and [q.fact_key for q in first.questions] == ["fesih_nedeni"]
    answered = apply_answers(
        topic,
        first,
        [ClarificationAnswer(question_id="q1", value="askerlik")],
        facts,
        today=TODAY,
    )

    more = follow_up(topic, first, answered, {}, previous=facts)

    # The facts "askerlik" brings into the branch (none of them named by the analysis); those
    # the analysis left out of the first round (`fesih_tarihi`, ...) stay out.
    opened = [
        tf.key
        for tf in topic.facts
        if tf.critical and "askerlik" in tf.asked_when.get("fesih_nedeni", [])
    ]
    assert "sevk_tarihi" in opened and "fesih_tarihi" not in opened
    assert more is not None and [q.fact_key for q in more.questions] == opened


def test_the_needed_facts_keep_only_the_topic_s_keys_and_none_kept_is_no_analysis() -> None:
    """Task 154a review: a key of another template or a misspelled one is dropped; a non-empty
    list that keeps none counts as no analysis (every critical unknown fact), so a broken
    analysis never silently asks nothing."""
    from agent.facts import needed_of

    assert needed_of(TOPIC, ["bildirim_tarihi", "fesih_tarihi", "bildirim tarihi"]) == [
        "bildirim_tarihi"
    ]
    assert needed_of(TOPIC, ["fesih_tarihi", "bildirimtarihi"]) is None
    assert needed_of(TOPIC, []) == []
    assert needed_of(TOPIC, None) is None
    facts = build(TOPIC, intake(KIDEM), None)
    assert critical_unknown(TOPIC, facts, needed_of(TOPIC, ["yok_boyle"])) == critical_unknown(
        TOPIC, facts
    )


def test_a_fact_taken_out_of_the_needed_facts() -> None:
    """Task 154d: no analysis (None) is every critical fact; the key leaves either list."""

    critical = [f.key for f in TOPIC.facts if f.critical]
    assert needed_without(TOPIC, None, "bildirim_tarihi") == [
        k for k in critical if k != "bildirim_tarihi"
    ]
    assert needed_without(TOPIC, ["bildirim_tarihi", "isci_sayisi"], "bildirim_tarihi") == [
        "isci_sayisi"
    ]
    assert needed_without(TOPIC, ["bildirim_tarihi"], "bildirim_tarihi") == []


def test_a_new_question_keeps_only_the_facts_its_message_says() -> None:
    """Task 154a review: for a `yeni` question the model saw the earlier facts and may copy them;
    a value the message does not say is dropped, an option stays when its aliases or the words of
    its label occur, an unknown fact stays as it is."""
    from agent.facts import said_in_message

    topic = get_topic("kidem_ihbar")
    out = IntakeOutput(
        topic=topic.id,
        title="t",
        facts=[
            IntakeFact(key="soru_konusu", option="kidem_hakki", status="known"),
            IntakeFact(key="fesih_tarihi", value="2026-10-10", status="known"),
            IntakeFact(key="hizmet_suresi", value="3 yıl", status="known"),
            IntakeFact(key="fesih_nedeni", option="isveren", status="known"),
            IntakeFact(key="yardim_niteligi", status="unknown"),
        ],
    )
    message = "10.10.2026 tarihinde kıdem tazminatı şartları nelerdir"

    kept = said_in_message(topic, out, message)

    assert [f.key for f in kept.facts] == ["soru_konusu", "fesih_tarihi", "yardim_niteligi"]
    # The value as the user wrote it, in any case and spacing.
    again = said_in_message(topic, out, "Hizmet  süresi 3 YIL olan için kıdem tazminatı nedir")
    assert "hizmet_suresi" in [f.key for f in again.facts]
    assert "fesih_tarihi" not in [f.key for f in again.facts]


def test_a_new_question_built_without_the_thread_carries_nothing_of_it() -> None:
    """Task 154a: the intake builds a `yeni` question's facts with no previous facts; what an
    earlier turn gave is neither known nor shown."""
    first = build(TOPIC, intake(KIDEM), None)

    carried = build(TOPIC, intake(), first)
    alone = build(TOPIC, intake(), None)

    assert statuses(carried)["kidem"] == "known"
    assert statuses(alone)["kidem"] == "unknown"
    assert [f for f in alone.facts if f.status != "unknown"] == []


def test_the_scope_is_the_one_source_of_the_models_type() -> None:
    """`question_type` of an intake recorded before task 154a is read as the scope it means."""
    legacy = IntakeOutput.model_validate(
        {"topic": "ise_iade", "title": "t", "facts": [], "question_type": "bilgi"}
    )
    unset = IntakeOutput(topic="ise_iade", title="t", facts=[])

    assert (legacy.scope, legacy.question_type) == ("genel", "bilgi")
    assert (unset.scope, unset.question_type) == ("somut", "olay")
    assert "question_type" not in IntakeOutput.model_json_schema()["properties"]
    assert {"scope", "relation", "needed_facts"} <= set(
        IntakeOutput.model_json_schema()["properties"]
    )


def test_nothing_is_asked_when_every_critical_fact_is_known() -> None:
    every = [
        IntakeFact(
            key=f.key,
            value="03.10.2026"
            if f.key == "bildirim_tarihi"
            else (f.choices[0].value if f.choices else "x"),
            status="known",
        )
        for f in TOPIC.facts
    ]
    facts = build(TOPIC, intake(*every), None, "03.10.2026")

    assert clarification_for(TOPIC, facts, {}) is None


def test_answers_fill_the_facts_and_the_date_answer_is_the_event_date() -> None:
    facts = build(TOPIC, intake(KIDEM), None)
    clarification = clarification_for(TOPIC, facts, {})
    assert clarification is not None
    answers = [
        ClarificationAnswer(question_id="q1", value="gte_30"),
        ClarificationAnswer(question_id="q2", value="belirsiz"),
        ClarificationAnswer(question_id="q3", value="2026-10-03"),
        ClarificationAnswer(question_id="q4", value="hayir"),
        ClarificationAnswer(question_id="q5", unknown=True),
    ]

    done = apply_answers(TOPIC, clarification, answers, facts)

    by_key = {f.key: f for f in done.facts}
    assert by_key["isci_sayisi"].value == "30 veya fazla"
    assert by_key["bildirim_tarihi"].value == "03.10.2026"
    assert (by_key["onceki_donem"].value, by_key["onceki_donem"].status) == (
        "Hayır",
        "assumed_never",
    )
    assert by_key["yer_alti"].status == "unknown"
    assert done.event_date == date(2026, 10, 3)
    assert event_date_of(TOPIC, done.facts) == date(2026, 10, 3)


def test_an_answer_that_is_no_option_and_no_date_leaves_the_fact_unknown() -> None:
    facts = build(TOPIC, intake(KIDEM), None)
    clarification = clarification_for(TOPIC, facts, {})
    assert clarification is not None
    answers = [
        ClarificationAnswer(question_id="q1", value="belki"),
        ClarificationAnswer(question_id="q3", value="geçen hafta"),
        ClarificationAnswer(question_id="q99", value="x"),
    ]

    done = apply_answers(TOPIC, clarification, answers, facts)

    assert statuses(done)["isci_sayisi"] == "unknown"
    assert statuses(done)["bildirim_tarihi"] == "unknown"
    assert done.event_date is None


def test_an_event_date_the_question_names_is_kept() -> None:
    facts = build(
        TOPIC, intake(KIDEM, event=date(2026, 10, 3)), None, "Fesih 3 Ekim 2026 günü oldu"
    )

    assert facts.event_date == date(2026, 10, 3)


@pytest.mark.parametrize(
    ("event", "question"),
    [
        (date(2026, 10, 3), "Fesih geçen hafta oldu"),
        (date(2027, 1, 5), "Fesih 05.01.2027 tarihinde olacak"),
        (date(2026, 10, 13), "Fesih 3.10.2026 günü oldu"),
    ],
)
def test_an_event_date_the_question_does_not_name_or_in_the_future_is_unknown(
    event: date, question: str
) -> None:
    assert build(TOPIC, intake(KIDEM, event=event), None, question).event_date is None


@pytest.mark.parametrize(
    "text", ["3.10.2026", "03/10/2026", "2026-10-03", "3 ekim 2026", "03 Ekim 2026"]
)
def test_the_forms_of_a_date_in_a_question(text: str) -> None:
    assert stated_in(date(2026, 10, 3), f"Fesih {text} günüdür")


@pytest.mark.parametrize("value", ["2027-01-05", "2026-10-13", "invalid"])
def test_date_fact_cannot_bypass_the_event_date_grounding(value: str) -> None:
    out = intake(IntakeFact(key="bildirim_tarihi", value=value, status="known"))
    facts = build(TOPIC, out, None, "Bildirim 3.10.2026 günü yapıldı; 05.01.2027 gelecek tarihtir")
    assert facts.event_date is None
    assert statuses(facts)["bildirim_tarihi"] == "unknown"
    assert "bildirim_tarihi" in critical_unknown(TOPIC, facts)


def test_a_future_clarification_date_stays_unknown_and_clears_the_old_event_date() -> None:
    facts = build(TOPIC, intake(), None).model_copy(update={"event_date": date(2020, 1, 1)})
    clarification = clarification_for(TOPIC, facts, {})
    assert clarification is not None
    done = apply_answers(
        TOPIC,
        clarification,
        [ClarificationAnswer(question_id="q3", value="2027-01-05")],
        facts,
        today=TODAY,
    )
    assert done.event_date is None
    assert statuses(done)["bildirim_tarihi"] == "unknown"


@pytest.mark.parametrize(
    ("event", "value", "status", "question", "expected"),
    [
        (
            date(2024, 1, 1),
            None,
            None,
            "Düzeltme: bildirim 2024-01-01 tarihinde ulaştı.",
            date(2024, 1, 1),
        ),
        (
            date(2027, 1, 5),
            "2027-01-05",
            "known",
            "Düzeltme: bildirim tarihi 2027-01-05 olacak.",
            None,
        ),
        (date(2027, 1, 5), None, None, "Düzeltme: bildirim tarihi 2027-01-05 olacak.", None),
        (None, "2024-01-01", "known", "Düzeltme: bildirim 2024-01-01.", date(2024, 1, 1)),
        (None, "2024-01-01", "known", "Düzeltme: bildirim geçen hafta.", None),
        (None, "invalid", "known", "Düzeltme: bildirim tarihi geçersiz.", None),
        (None, None, "unknown", "Düzeltme: bildirim tarihini bilmiyorum.", None),
        (date(2024, 1, 1), "2023-01-01", "known", "Bildirim 2024-01-01 veya 2023-01-01.", None),
        (None, None, None, "İşçi sayısı 45.", date(2020, 1, 1)),
    ],
)
def test_date_corrections_replace_or_invalidate_previous_dates(
    event: date | None, value: str | None, status: str | None, question: str, expected: date | None
) -> None:
    from agent.plan import make_plan

    old = build(
        TOPIC,
        intake(
            IntakeFact(key="bildirim_tarihi", value="2020-01-01", status="known"),
            event=date(2020, 1, 1),
        ),
        None,
        "Bildirim 2020-01-01",
    )
    supplied = (
        []
        if status is None
        else [
            IntakeFact.model_validate({"key": "bildirim_tarihi", "value": value, "status": status})
        ]
    )
    new = build(TOPIC, intake(*supplied, event=event), old, question)
    fact = next(f for f in new.facts if f.key == "bildirim_tarihi")
    assert new.event_date == event_date_of(TOPIC, new.facts) == expected
    assert fact.status == ("unknown" if expected is None else "known")
    if expected is None:
        assert fact.value is None
    clarification = clarification_for(TOPIC, new, {})
    assert clarification is not None
    assert any(q.fact_key == "bildirim_tarihi" for q in clarification.questions) == (
        expected is None
    )
    plan = make_plan(TOPIC, question, new, TODAY)
    assert plan.as_of == (expected or TODAY)
    assert plan.as_of_assumed == (expected is None)


# A branch fact the intake picks from and that is never asked (`dal`: its conditions list
# "unknown"), and a branch fact that is asked (`tur`), with a follow-up asked on one of its values
# (task 19, `asked_when`).
BRANCHED = Topic.model_validate(
    {
        "id": "dal",
        "title": "Dal",
        "description": "Dallı şablon.",
        "facts": [
            {
                "key": "dal",
                "label": "Sorunun konusu",
                "options": [
                    {"value": "a", "label": "A dalı"},
                    {"value": "b", "label": "B dalı"},
                ],
            },
            {
                "key": "tur",
                "label": "Tür",
                "critical": True,
                "question": {
                    "text": "Tür?",
                    "why": "Türe göre değişir.",
                    "kind": "choice",
                    "options": [{"value": "x", "label": "X türü"}, {"value": "y", "label": "Y"}],
                },
            },
            {
                "key": "a_olgu",
                "label": "A olgusu",
                "critical": True,
                "asked_when": {"dal": ["a", "unknown"]},
                "question": {"text": "A?", "why": "A dalında gerekir.", "kind": "text"},
            },
            {
                "key": "b_olgu",
                "label": "B olgusu",
                "critical": True,
                "asked_when": {"dal": ["b", "unknown"]},
                "question": {"text": "B?", "why": "B dalında gerekir.", "kind": "text"},
            },
            {
                "key": "x_olgu",
                "label": "X olgusu",
                "critical": True,
                "asked_when": {"tur": ["x"]},
                "question": {"text": "X?", "why": "X türünde gerekir.", "kind": "text"},
            },
        ],
    }
)


def _branched(*given: IntakeFact) -> CaseFacts:
    return build(BRANCHED, IntakeOutput(topic="dal", title="Dal", facts=list(given)), None)


def _asked(*given: IntakeFact) -> list[str]:
    facts = _branched(*given)
    clarification = clarification_for(BRANCHED, facts, {})
    asked = [q.fact_key for q in clarification.questions] if clarification else []
    assert asked == critical_unknown(BRANCHED, facts)
    return asked


@pytest.mark.parametrize(
    ("given", "asked"),
    [
        ({"dal": "a"}, ["tur", "a_olgu"]),
        ({"dal": "A dalı"}, ["tur", "a_olgu"]),
        ({"dal": "b"}, ["tur", "b_olgu"]),
        # A value that is no option tells no branch: it counts as unknown.
        ({"dal": "başka bir şey"}, ["tur", "a_olgu", "b_olgu"]),
        ({}, ["tur", "a_olgu", "b_olgu"]),
        ({"tur": "x"}, ["a_olgu", "b_olgu", "x_olgu"]),
        # An asked branch fact whose value is no option stays unknown, so it is asked.
        ({"tur": "başka bir şey"}, ["tur", "a_olgu", "b_olgu"]),
    ],
)
def test_a_conditional_fact_is_asked_only_in_its_branch(
    given: dict[str, str], asked: list[str]
) -> None:
    facts = [IntakeFact(key=k, value=v, status="known") for k, v in given.items()]
    assert _asked(*facts) == asked


def test_an_answer_that_opens_a_branch_asks_its_facts_once_more() -> None:
    from agent.facts import follow_up

    facts = _branched()
    first = clarification_for(BRANCHED, facts, {})
    assert first is not None
    tur = next(q.id for q in first.questions if q.fact_key == "tur")

    def after(value: str | None) -> list[str] | None:
        answer = ClarificationAnswer(question_id=tur, value=value, unknown=value is None)
        answered = apply_answers(BRANCHED, first, [answer], facts, today=TODAY)
        more = follow_up(BRANCHED, first, answered, {})
        return [q.fact_key for q in more.questions] if more else None

    assert after("X türü") == ["x_olgu"]
    assert after("y") is None
    assert after(None) is None


def test_free_text_for_any_choice_fact_is_unknown_and_so_asked_in_its_branch() -> None:
    from agent.facts import follow_up

    topic = get_topic("idari_para_cezasi")
    # SB-021 as the intake read it: free text for three choice facts, none an option.
    question = "Bordrolarda bir sigortalının imzası eksik; ceza ne olur?"
    facts = build_facts(
        topic,
        IntakeOutput(
            topic=topic.id,
            title="Bordro",
            facts=[
                IntakeFact(
                    key="fiil", value="Bordrolarda bir sigortalının imzası eksik", status="known"
                ),
                IntakeFact(
                    key="tutanakla_teslim",
                    value="Denetmen resmi tebligat olmaksızın işverenden bordro alıyor",
                    status="known",
                ),
                IntakeFact(key="ceza_turu", value="Bordro geçersizliği", status="known"),
                IntakeFact(key="odeme_sekli", value="Banka kanalıyla", status="known"),
            ],
        ),
        None,
        question=question,
        today=TODAY,
    )

    assert {k: v for k, v in statuses(facts).items() if v == "known"} == {"odeme_sekli": "known"}
    first = clarification_for(topic, facts, {})
    assert first is not None
    assert [q.fact_key for q in first.questions] == ["ceza_turu", "kendiliginden", "fiil"]
    fiil = next(q.id for q in first.questions if q.fact_key == "fiil")
    answered = apply_answers(
        topic,
        first,
        [ClarificationAnswer(question_id=fiil, value="bordro_gecersiz")],
        facts,
        today=TODAY,
    )
    more = follow_up(topic, first, answered, {})
    assert more is not None
    assert [q.fact_key for q in more.questions] == ["tutanakla_teslim", "defter_turu"]


@pytest.mark.parametrize(
    ("fiil", "sections"),
    [
        ("bordro_gecersiz", ["2020/8 m.3.1", "2020/8 m.3.2", "2020/8 m.2.8.1", "2020/8 m.2.8.3"]),
        (
            "ise_giris_tespit",
            ["2020/8 m.3.1", "2020/8 m.2.1.1", "2020/8 m.3.2", "2020/8 m.8.2.1", "2020/8 m.8.2.2"],
        ),
        ("defter_ibraz", ["2020/8 m.3.1", "2020/8 m.3.2", "2020/8"]),
        ("diger", ["2020/8 m.3.1", "2020/8 m.3.2", "2020/8"]),
        # An unknown act (the rule question of IB-002 gives none) reads m.2.5 too (#127).
        (None, ["2020/8 m.3.1", "2020/8 m.3.2", "2020/8 m.2.5"]),
        ("isyeri_bildirgesi", ["2020/8 m.3.1", "2020/8 m.3.2", "2020/8 m.2.5"]),
    ],
)
def test_the_plan_reads_a_must_read_only_in_its_branch(
    fiil: str | None, sections: list[str]
) -> None:
    from agent.plan import make_plan

    topic = get_topic("idari_para_cezasi")
    given = [IntakeFact(key="fiil", value=fiil, status="known")] if fiil else []
    facts = build(topic, IntakeOutput(topic=topic.id, title="Ceza", facts=given), None)

    plan = make_plan(topic, "Ceza?", facts, TODAY)

    assert sorted(r.ref for r in plan.must_read if r.category == "admin_act") == sorted(sections)
    assert "5510 m.102" in [r.ref for r in plan.must_read]


KIDEM_IHBAR = get_topic("kidem_ihbar")


def _kidem_ihbar(fact: IntakeFact) -> CaseFacts:
    out = IntakeOutput(topic="kidem_ihbar", title="Askerlik", event_date=None, facts=[fact])
    return build(KIDEM_IHBAR, out, None)


def _fesih(facts: CaseFacts) -> tuple[str, str | None]:
    f = next(f for f in facts.facts if f.key == "fesih_nedeni")
    return f.status, f.value


def test_a_picked_option_binds_the_users_words_to_it_and_opens_the_branch() -> None:
    # Round 4 SB-008 / SB-039: the intake wrote only free text; the fact stayed unknown and the
    # user was asked again what the question had said.
    said = "İşçi muvazzaf askerlik nedeniyle ayrılacaktır"
    facts = _kidem_ihbar(
        IntakeFact(key="fesih_nedeni", value=said, option="askerlik", status="known")
    )

    assert _fesih(facts) == ("known", "İşçi muvazzaf askerlik nedeniyle ayrıldı")
    assert "fesih_nedeni" not in critical_unknown(KIDEM_IHBAR, facts)
    assert "sevk_tarihi" in critical_unknown(KIDEM_IHBAR, facts)


def test_free_text_without_an_option_stays_unknown_and_is_asked() -> None:
    said = "İşçi muvazzaf askerlik nedeniyle ayrılacaktır"
    facts = _kidem_ihbar(IntakeFact(key="fesih_nedeni", value=said, status="known"))

    assert _fesih(facts)[0] == "unknown"
    assert "fesih_nedeni" in critical_unknown(KIDEM_IHBAR, facts)


def test_an_option_the_template_has_not_is_no_pick() -> None:
    facts = _kidem_ihbar(
        IntakeFact(key="fesih_nedeni", value="askere gidiyor", option="askere", status="known")
    )

    assert _fesih(facts)[0] == "unknown"


def test_an_option_on_a_fact_without_options_is_ignored() -> None:
    facts = build(
        TOPIC, intake(IntakeFact(key="kidem", value="5 ay", option="x", status="known")), None
    )

    assert next(f for f in facts.facts if f.key == "kidem").value == "5 ay"


# A date fact with a no-date answer next to the picker (hakli_fesih_devamsizlik, #105).
DATED = Topic.model_validate(
    {
        "id": "tarihli",
        "title": "Tarihli",
        "description": "Tarih ve tarihsiz cevap.",
        "facts": [
            {
                "key": "tutanak_tarihi",
                "label": "Devamsızlık tutanağı",
                "critical": True,
                "question": {
                    "text": "Tutanak hangi tarihte tutuldu?",
                    "why": "Gerekir.",
                    "kind": "date",
                    "options": [{"value": "yok", "label": "Tutanak tutulmadı"}],
                },
            }
        ],
    }
)


def _dated(*given: IntakeFact, question: str = "") -> CaseFacts:
    out = IntakeOutput(topic="tarihli", title="Tarihli", facts=list(given))
    return build(DATED, out, None, question)


def test_a_date_question_carries_its_no_date_option() -> None:
    clarification = clarification_for(DATED, _dated(), {})

    assert clarification is not None
    assert [o.value for o in clarification.questions[0].input.options] == ["yok"]
    assert clarification.questions[0].input.kind == "date"


def test_a_date_fact_is_answered_by_a_date_or_by_its_no_date_option() -> None:
    facts = _dated()
    clarification = clarification_for(DATED, facts, {})
    assert clarification is not None
    day = apply_answers(
        DATED, clarification, [ClarificationAnswer(question_id="q1", value="2026-10-03")], facts
    )
    none = apply_answers(
        DATED, clarification, [ClarificationAnswer(question_id="q1", value="yok")], facts
    )
    other = apply_answers(
        DATED, clarification, [ClarificationAnswer(question_id="q1", value="belki")], facts
    )

    assert (day.facts[0].value, day.facts[0].status) == ("03.10.2026", "known")
    assert (none.facts[0].value, none.facts[0].status) == ("Tutanak tutulmadı", "known")
    assert other.facts[0].status == "unknown"
    assert critical_unknown(DATED, none) == []


def test_a_stated_date_binds_a_date_fact_and_so_does_a_stated_no_date_option() -> None:
    stated = _dated(
        IntakeFact(key="tutanak_tarihi", value="03.10.2026", status="known"),
        question="Tutanak 03.10.2026 tarihinde tutuldu.",
    )
    escaped = _dated(
        IntakeFact(key="tutanak_tarihi", value="tutanak yok", option="yok", status="known"),
        question="Tutanak tutulmadı.",
    )
    invented = _dated(
        IntakeFact(key="tutanak_tarihi", value="03.10.2026", status="known"),
        question="Tutanak tutuldu.",
    )

    assert stated.facts[0].value == "03.10.2026"
    assert (escaped.facts[0].value, escaped.facts[0].status) == ("Tutanak tutulmadı", "known")
    assert invented.facts[0].status == "unknown"


def _dated_topic(allow_future: bool) -> Topic:
    return Topic.model_validate(
        {
            "id": "sevkli",
            "title": "Sevkli",
            "description": "İleri tarih olabilen olgu.",
            "facts": [
                {
                    "key": "sevk_tarihi",
                    "label": "Sevk tarihi",
                    "critical": True,
                    "allow_future": allow_future,
                    "question": {"text": "Sevk tarihi?", "why": "Gerekir.", "kind": "date"},
                }
            ],
        }
    )


FUTURE = date(2027, 1, 15)


@pytest.mark.parametrize(("allow_future", "kept"), [(True, True), (False, False)])
def test_a_future_clarification_date_is_kept_only_for_a_fact_that_allows_it(
    allow_future: bool, kept: bool
) -> None:
    topic = _dated_topic(allow_future)
    facts = build(topic, IntakeOutput(topic="sevkli", title="Sevkli", facts=[]), None)
    clarification = clarification_for(topic, facts, {}, today=TODAY)
    assert clarification is not None
    done = apply_answers(
        topic,
        clarification,
        [ClarificationAnswer(question_id="q1", value=FUTURE.isoformat())],
        facts,
        today=TODAY,
    )
    assert (statuses(done)["sevk_tarihi"], done.facts[0].value) == (
        ("known", "15.01.2027") if kept else ("unknown", None)
    )


@pytest.mark.parametrize(("allow_future", "kept"), [(True, True), (False, False)])
def test_a_future_date_named_in_the_question_is_kept_only_for_a_fact_that_allows_it(
    allow_future: bool, kept: bool
) -> None:
    out = IntakeOutput(
        topic="sevkli",
        title="Sevkli",
        facts=[IntakeFact(key="sevk_tarihi", value="15.01.2027", status="known")],
    )
    facts = build(_dated_topic(allow_future), out, None, "Sevk tarihi 15.01.2027.")
    assert statuses(facts)["sevk_tarihi"] == ("known" if kept else "unknown")


def test_the_date_input_carries_today_as_its_bound_unless_the_fact_allows_the_future() -> None:
    def max_date(allow_future: bool) -> date | None:
        topic = _dated_topic(allow_future)
        facts = build(topic, IntakeOutput(topic="sevkli", title="Sevkli", facts=[]), None)
        clarification = clarification_for(topic, facts, {}, today=TODAY)
        assert clarification is not None
        return clarification.questions[0].input.max_date

    assert max_date(False) == TODAY
    assert max_date(True) is None


def test_allow_future_is_for_a_date_fact_only() -> None:
    with pytest.raises(ValueError, match="allow_future"):
        Topic.model_validate(
            {
                "id": "x",
                "title": "X",
                "description": "X",
                "facts": [{"key": "k", "label": "K", "allow_future": True}],
            }
        )


def test_the_askerlik_sevk_date_of_kidem_ihbar_may_be_in_the_future() -> None:
    fact = get_topic("kidem_ihbar").fact("sevk_tarihi")
    assert fact is not None and fact.allow_future


def test_today_is_the_turkish_calendar_day_not_the_servers() -> None:
    # 22:30 UTC on the 27th is already 01:30 on the 28th in Türkiye (UTC+3).
    assert today_tr(datetime(2026, 11, 27, 22, 30, tzinfo=UTC)) == date(2026, 11, 28)
    assert today_tr(datetime(2026, 11, 27, 20, 59, tzinfo=UTC)) == date(2026, 11, 27)
    assert today_tr(datetime(2026, 11, 27, 21, 0, tzinfo=UTC)) == date(2026, 11, 28)
    assert today_tr() == today_tr(datetime.now(UTC))


# --- #127: the event date is the event's own date; what a user gave stays given -----------------

PENSION = get_topic("olum_yaslilik_aylik")
Q_IB001 = (
    "1.2.2008 tarihinde ssk lı olarak işr başladım. Sonrasında 23.07.2013 tarihinde 4c li olarak "
    "işe başladım ve hala 4c devam ediyorum. 4a günüm 250. Emeklilik şartlarım nedir"
)


def pension(*facts: IntakeFact, event: date | None = None) -> IntakeOutput:
    return IntakeOutput(
        topic=PENSION.id, title="Yaşlılık aylığı", event_date=event, facts=list(facts)
    )


def known(key: str, value: str, option: str | None = None) -> IntakeFact:
    return IntakeFact(key=key, value=value, option=option, status="known")


@pytest.mark.parametrize(
    ("question", "event", "expected"),
    [
        # The day a job, an insurance or a status began or changed is no event date, whatever the
        # model wrote (the code decides, not the prompt).
        ("23.07.2013 tarihinde işe başladım. Emeklilik şartlarım nedir", date(2013, 7, 23), None),
        ("Kıdemim 5 yıl, 23.07.2013 tarihinde işe girdim.", date(2013, 7, 23), None),
        ("23.07.2013 tarihinde 4/c statüsüne geçtim, şartlarım nedir", date(2013, 7, 23), None),
        ("İlk sigortalılığım 23 Temmuz 2013, şartlarım nedir", date(2013, 7, 23), None),
        # The event's own date is kept: termination, death.
        (
            "İş sözleşmem 15.03.2024 tarihinde feshedildi, kıdem hakkım var mı",
            date(2024, 3, 15),
            date(2024, 3, 15),
        ),
        (
            "Sigortalı 03.05.2020 tarihinde öldü, hak sahibi kimdir",
            date(2020, 5, 3),
            date(2020, 5, 3),
        ),
        # Both in one question: a start date is dropped only when it is the one named as the event.
        (
            "2013 yılında işe başladım, 15.03.2024 tarihinde işten çıkarıldım",
            date(2024, 3, 15),
            date(2024, 3, 15),
        ),
        (
            "Işe 01.01.2013 tarihinde girdim, 15.03.2024 tarihinde işten çıkarıldım",
            date(2013, 1, 1),
            None,
        ),
    ],
)
def test_a_hire_or_status_change_date_is_never_the_event_date(
    question: str, event: date, expected: date | None
) -> None:
    facts = build(PENSION, pension(event=event), None, question)

    assert facts.event_date == expected
    assert event_date_of(PENSION, facts.facts) == expected


@pytest.mark.parametrize(
    ("question", "event", "expected"),
    [
        # The hire declaration names a beginning, though it is a "bildirge".
        (
            "01.03.2020 tarihli işe giriş bildirgesi var, şartlarım nedir",
            date(2020, 3, 1),
            None,
        ),
        # An event word wins over a beginning word near a date.
        (
            "Sigortalı 03.05.2020 tarihinde öldü, süre geçti mi",
            date(2020, 5, 3),
            date(2020, 5, 3),
        ),
        ("Dava 10.02.2024 tarihinde açıldı", date(2024, 2, 10), date(2024, 2, 10)),
        ("Karar 10.02.2024 tarihinde verildi", date(2024, 2, 10), date(2024, 2, 10)),
        # A keyword inside another word is no keyword: "davalı" is not "dava".
        (
            "Davalı işyerinde 23.07.2013 tarihinde işe girdim, şartlarım nedir",
            date(2013, 7, 23),
            None,
        ),
        ("Kazancım düşük, 23.07.2013 tarihinde işe girdim", date(2013, 7, 23), None),
    ],
)
def test_the_event_keywords_are_whole_words_in_borderline_phrasings(
    question: str, event: date, expected: date | None
) -> None:
    facts = build(PENSION, pension(event=event), None, question)

    assert facts.event_date == expected


def test_a_start_date_the_model_wrote_as_the_event_date_fact_is_no_event_date_either() -> None:
    out = pension(known("olay_tarihi", "23.07.2013"))

    facts = build(PENSION, out, None, "23.07.2013 tarihinde 4c li olarak işe başladım")

    assert facts.event_date is None
    assert statuses(facts)["olay_tarihi"] == "unknown"


def test_a_date_given_as_another_template_fact_is_never_copied_into_the_event_date() -> None:
    # No word near the date says it began anything: the other fact decides.
    question = "Sigortalılığım 01.02.2008, şartlarım nedir"
    out = pension(known("ilk_sigortalilik_tarihi", "01.02.2008"), event=date(2008, 2, 1))

    facts = build(PENSION, out, None, question)

    assert facts.event_date is None
    assert next(f for f in facts.facts if f.key == "ilk_sigortalilik_tarihi").value == "01.02.2008"


def test_a_wrong_event_date_in_a_later_turn_leaves_the_earlier_one() -> None:
    first = build(PENSION, pension(event=date(2020, 5, 3)), None, "03.05.2020 tarihinde öldü")
    assert first.event_date == date(2020, 5, 3)

    again = build(
        PENSION, pension(event=date(2013, 7, 23)), first, "23.07.2013 tarihinde işe başladım"
    )

    assert again.event_date == date(2020, 5, 3)


def test_an_entitlement_question_without_an_event_date_applies_todays_law() -> None:
    from agent.plan import make_plan

    out = pension(known("ilk_sigortalilik_tarihi", "01.02.2008"), event=date(2013, 7, 23))
    facts = build(PENSION, out, None, Q_IB001)

    plan = make_plan(PENSION, Q_IB001, facts, TODAY)

    assert (plan.as_of, plan.as_of_assumed) == (TODAY, True)


T1_IB001 = pension(
    known("sigortalilik_hali", "4c", option="4c"),
    known("ilk_sigortalilik_tarihi", "01.02.2008"),
    event=date(2013, 7, 23),  # the live mistake of 2 runs in 3
)
# "Soruyu tekrar düzgün algıla": the model drifts to the death lump sum, reads nothing else, and
# writes the date of the first turn as unknown.
T2_IB001 = pension(
    known("talep_turu", "ölüm toptan ödemesi", option="olum_toptan_odemesi"),
    IntakeFact(key="ilk_sigortalilik_tarihi", status="unknown"),
)
# "Doğrusu yaşlılık aylığı": only the corrected fact.
T3_IB001 = pension(known("talep_turu", "yaşlılık aylığı", option="yaslilik_ayligi"))


def _values(facts: CaseFacts) -> dict[str, str | None]:
    return {f.key: f.value for f in facts.facts if f.status != "unknown"}


def test_the_three_turns_of_ib_001_keep_what_the_first_question_gave() -> None:
    first = build(PENSION, T1_IB001, None, Q_IB001)
    second = build(PENSION, T2_IB001, first, "Soruyu tekrar düzgün algıla")
    third = build(PENSION, T3_IB001, second, "Doğrusu yaşlılık aylığı")

    # Turn 1: the status-change date is no event date; the first insurance date is kept.
    assert first.event_date is None
    assert _values(first)["ilk_sigortalilik_tarihi"] == "01.02.2008"
    # Turn 2: the drifted topic is the model's, the facts of turn 1 stay.
    assert _values(second)["talep_turu"] == "Ölüm toptan ödemesi"
    assert _values(second)["ilk_sigortalilik_tarihi"] == "01.02.2008"
    assert _values(second)["sigortalilik_hali"] == _values(first)["sigortalilik_hali"]
    # Turn 3: only the corrected fact changed.
    assert _values(third)["talep_turu"] == "Yaşlılık aylığı"
    assert {k: v for k, v in _values(third).items() if k != "talep_turu"} == {
        k: v for k, v in _values(second).items() if k != "talep_turu"
    }
    assert third.event_date is None
    # A known fact is never asked again, in any turn.
    for facts in (first, second, third):
        clarification = clarification_for(PENSION, facts, {})
        asked = {q.fact_key for q in clarification.questions} if clarification else set()
        assert not asked & {"ilk_sigortalilik_tarihi", "sigortalilik_hali"}


def test_a_denied_date_is_still_unknown_but_a_silent_unknown_is_no_denial() -> None:
    first = build(PENSION, T1_IB001, None, Q_IB001)
    unknown = pension(IntakeFact(key="ilk_sigortalilik_tarihi", status="unknown"))

    silent = build(PENSION, unknown, first, "Soruyu tekrar düzgün algıla")
    denied = build(PENSION, unknown, first, "İlk sigortalılık tarihimi bilmiyorum")

    assert _values(silent)["ilk_sigortalilik_tarihi"] == "01.02.2008"
    assert "ilk_sigortalilik_tarihi" not in _values(denied)


def test_a_yok_elsewhere_in_the_message_does_not_wipe_a_given_date() -> None:
    first = build(PENSION, T1_IB001, None, Q_IB001)
    unknown = pension(IntakeFact(key="ilk_sigortalilik_tarihi", status="unknown"))

    kept = build(PENSION, unknown, first, "İhbar öneli yok, şartlarım nedir")
    denied = build(PENSION, unknown, first, "İlk sigortalılık tarihi yok")

    assert _values(kept)["ilk_sigortalilik_tarihi"] == "01.02.2008"
    assert "ilk_sigortalilik_tarihi" not in _values(denied)


def test_facts_move_by_key_into_the_template_a_correction_changes_the_topic_to() -> None:
    genel = get_topic("genel")
    fesih = get_topic("hakli_fesih_devamsizlik")
    first = build(
        genel,
        IntakeOutput(topic="genel", title="Genel", facts=[known("olay_tarihi", "03.05.2024")]),
        None,
        "03.05.2024 tarihinde işten çıkarıldım",
    )
    assert first.event_date == date(2024, 5, 3)

    moved = build(
        fesih,
        IntakeOutput(topic=fesih.id, title="Fesih", facts=[]),
        first,
        "Soruyu tekrar düzgün algıla",
    )

    assert moved.event_date == date(2024, 5, 3)
    assert _values(moved)["olay_tarihi"] == "03.05.2024"
    assert {f.key for f in moved.facts} == {f.key for f in fesih.facts}


# The ask guard (task 26c): a fact about to be asked is filled from the message only with a quote
# found in it word for word and a value that fits the fact; `build_facts`' date rules hold.


def _guard(message: str, *answers: GuardFact, asked: tuple[str, ...] = ()) -> GuardResult:
    extracted = intake()
    facts = build(TOPIC, extracted, None, message)
    keys = list(asked) or critical_unknown(TOPIC, facts)
    return guard_fill(TOPIC, extracted, facts, None, answers, keys, question=message, today=TODAY)


def stated(key: str, value: str | None, quote: str | None) -> GuardFact:
    return GuardFact(key=key, status="stated", value=value, quote=quote)


def test_the_guard_fills_a_fact_the_message_states_with_a_verbatim_quote() -> None:
    message = "İşyerimizde 45 işçi  çalışıyor. İşe iade davası açılabilir mi?"

    result = _guard(message, stated("isci_sayisi", "gte_30", "45 işçi çalışıyor"))

    assert statuses(result.facts)["isci_sayisi"] == "known"
    assert next(f for f in result.facts.facts if f.key == "isci_sayisi").value == "30 veya fazla"
    assert result.filled == [
        {
            "key": "isci_sayisi",
            "value": "30 veya fazla",
            "quote": "45 işçi çalışıyor",
            "from": "model",
        }
    ]
    assert result.rejected == []
    assert "isci_sayisi" not in critical_unknown(TOPIC, result.facts)


def test_the_guard_fills_a_date_and_it_becomes_the_event_date() -> None:
    message = "Fesih bildirimi 3.10.2026 tarihinde elime ulaştı, dava açabilir miyim?"

    result = _guard(message, stated("bildirim_tarihi", "2026-10-03", "3.10.2026 tarihinde"))

    assert result.facts.event_date == date(2026, 10, 3)
    assert [f["key"] for f in result.filled] == ["bildirim_tarihi"]


@pytest.mark.parametrize(
    ("answer", "rejected"),
    [
        (
            stated("isci_sayisi", "gte_30", "50 işçi çalışıyor"),
            {"reason": "quote_not_in_message"},
        ),
        (stated("isci_sayisi", "gte_30", None), {"reason": "no_quote"}),
        (stated("isci_sayisi", "gte_30", "  "), {"reason": "no_quote"}),
        (stated("isci_sayisi", None, "45 işçi"), {"reason": "no_value"}),
        (stated("isci_sayisi", "çok", "45 işçi"), {"reason": "not_an_option"}),
        (
            stated("bildirim_tarihi", "geçen ay", "45 işçi"),
            {"reason": "not_a_date", "value_shape": "a a"},
        ),
        # A date fact without a value and without a date in its quote has nothing to fill.
        (stated("bildirim_tarihi", None, "45 işçi"), {"reason": "no_value"}),
        (stated("bildirim_tarihi", None, None), {"reason": "no_value"}),
        # A fact that was not about to be asked is not the guard's to fill.
        (stated("kidem", "5 ay", "45 işçi"), {"reason": "not_asked"}),
    ],
)
def test_the_guard_fills_nothing_without_a_quote_in_the_message_or_a_fitting_value(
    answer: GuardFact, rejected: dict[str, str]
) -> None:
    message = "İşyerimizde 45 işçi çalışıyor. İşe iade davası açılabilir mi?"

    result = _guard(message, answer)

    assert result.filled == []
    assert result.rejected == [{"key": answer.key, **rejected}]
    assert critical_unknown(TOPIC, result.facts) == critical_unknown(
        TOPIC, build(TOPIC, intake(), None, message)
    )


def test_a_date_fact_without_a_model_value_takes_its_date_from_the_quote() -> None:
    message = "Fesih bildirimi 3.10.2026 tarihinde elime ulaştı, dava açabilir miyim?"

    result = _guard(message, stated("bildirim_tarihi", None, "3.10.2026 tarihinde"))
    blank = _guard(message, stated("bildirim_tarihi", "  ", "3.10.2026 tarihinde"))

    for guarded in (result, blank):
        assert guarded.rejected == []
        assert [(f["key"], f["from"]) for f in guarded.filled] == [("bildirim_tarihi", "quote")]
        assert guarded.facts.event_date == date(2026, 10, 3)


def test_the_guard_never_takes_a_start_date_or_a_future_date_as_the_event_date() -> None:
    message = "İşçi 1.3.2026 tarihinde işe başladı; 5.11.2026 günü çıkarılacak, dava açabilir mi?"

    result = _guard(
        message,
        stated("bildirim_tarihi", "2026-03-01", "1.3.2026 tarihinde işe başladı"),
    )
    future = _guard(message, stated("bildirim_tarihi", "2026-11-05", "5.11.2026 günü"))

    for guarded in (result, future):
        assert guarded.filled == []
        assert [r["reason"] for r in guarded.rejected] == ["date_rule"]
        assert guarded.rejected[0]["value_shape"] == "yyyy-mm-dd"
        assert guarded.rejected[0]["from"] == "quote"
        assert guarded.facts.event_date is None
        assert "bildirim_tarihi" in critical_unknown(TOPIC, guarded.facts)


def test_what_the_guard_does_not_find_stated_is_still_asked() -> None:
    message = "İşyerimizde 45 işçi çalışıyor. İşe iade davası açılabilir mi?"

    result = _guard(
        message,
        stated("isci_sayisi", "gte_30", "45 işçi çalışıyor"),
        GuardFact(key="sozlesme_turu", status="not_stated"),
    )

    left = critical_unknown(TOPIC, result.facts)
    assert "sozlesme_turu" in left and "isci_sayisi" not in left
    clarification = clarification_for(TOPIC, result.facts, {})
    assert clarification is not None
    assert "isci_sayisi" not in {q.fact_key for q in clarification.questions}


# Task 26e: a date fact takes its date from the verbatim quote, not from the model's value.

DATE_MESSAGE = "Fesih bildirimi {} tarihinde elime ulaştı, dava açabilir miyim?"


def test_the_quote_s_date_wins_over_a_model_value_with_day_and_month_swapped() -> None:
    message = DATE_MESSAGE.format("3.10.2026")

    result = _guard(message, stated("bildirim_tarihi", "2026-03-10", "3.10.2026 tarihinde"))

    assert result.facts.event_date == date(2026, 10, 3)
    assert result.filled == [
        {
            "key": "bildirim_tarihi",
            "value": "2026-10-03",
            "quote": "3.10.2026 tarihinde",
            "from": "quote",
        }
    ]
    assert result.rejected == []
    assert "bildirim_tarihi" not in critical_unknown(TOPIC, result.facts)


@pytest.mark.parametrize(
    "written",
    [
        "3.10.2026",
        "03.10.2026",
        "3/10/2026",
        "3-10-2026",
        "2026-10-03",
        "3 Ekim 2026",
        "03 ekim 2026",
    ],
)
def test_the_quote_s_date_is_read_in_each_spelling_users_write(written: str) -> None:
    message = DATE_MESSAGE.format(written)

    result = _guard(message, stated("bildirim_tarihi", "10.03.2026", f"{written} tarihinde"))

    assert result.facts.event_date == date(2026, 10, 3)
    assert [(f["key"], f["from"]) for f in result.filled] == [("bildirim_tarihi", "quote")]


def test_a_quote_without_a_date_keeps_the_model_value_and_its_rules() -> None:
    message = "Fesih bildirimi 3.10.2026 günü, işyerinde elden verildi; dava açabilir miyim?"

    kept = _guard(message, stated("bildirim_tarihi", "2026-10-03", "işyerinde elden verildi"))
    swapped = _guard(message, stated("bildirim_tarihi", "2026-03-10", "işyerinde elden verildi"))

    assert kept.facts.event_date == date(2026, 10, 3)
    assert [(f["key"], f["from"]) for f in kept.filled] == [("bildirim_tarihi", "model")]
    # Without a date in the quote the model's value is checked as before: not in the message.
    assert swapped.filled == []
    assert swapped.rejected == [
        {
            "key": "bildirim_tarihi",
            "reason": "date_rule",
            "from": "model",
            "value_shape": "yyyy-mm-dd",
        }
    ]


def test_a_quote_with_two_dates_is_not_guessed_between() -> None:
    message = "İşe 1.3.2020 tarihinde girdim, 3.10.2026 tarihinde fesih bildirimi geldi."

    result = _guard(
        message,
        stated("bildirim_tarihi", "2026-10-03", "1.3.2020 tarihinde girdim, 3.10.2026 tarihinde"),
    )

    assert result.filled == []
    assert result.rejected == [
        {"key": "bildirim_tarihi", "reason": "ambiguous_quote_date", "value_shape": "yyyy-mm-dd"}
    ]
    assert result.facts.event_date is None


def test_a_quote_s_date_counts_only_when_the_quote_is_in_the_message() -> None:
    message = DATE_MESSAGE.format("3.10.2026")

    result = _guard(message, stated("bildirim_tarihi", "2026-10-03", "4.10.2026 tarihinde"))

    assert result.filled == []
    assert [r["reason"] for r in result.rejected] == ["quote_not_in_message"]


def test_a_future_date_in_the_quote_is_still_refused_by_the_date_rule() -> None:
    message = DATE_MESSAGE.format("5.11.2026")

    result = _guard(message, stated("bildirim_tarihi", "2026-05-11", "5.11.2026 tarihinde"))

    assert result.filled == []
    assert [(r["reason"], r["from"]) for r in result.rejected] == [("date_rule", "quote")]
    assert result.facts.event_date is None


def test_a_refused_date_is_traced_by_its_form_never_its_digits() -> None:
    message = "İşyerimizde 45 işçi çalışıyor. İşe iade davası açılabilir mi?"

    result = _guard(
        message,
        stated("bildirim_tarihi", "15.07.2026", "45 işçi"),
        stated("bildirim_tarihi", "2026-07-15", "45 işçi çalışıyor"),
    )

    shapes = [r["value_shape"] for r in result.rejected]
    assert shapes == ["dd.mm.yyyy", "yyyy-mm-dd"]
    assert not any(ch.isdigit() for r in result.rejected for v in r.values() for ch in v)


def test_the_first_insurance_date_is_taken_from_the_quote_not_the_swapped_value() -> None:
    asked = ["ilk_sigortalilik_tarihi"]
    facts = old_age()
    result = guard_fill(
        OLD_AGE,
        IntakeOutput(topic=OLD_AGE.id, title="Emeklilik", facts=[]),
        facts,
        None,
        [stated("ilk_sigortalilik_tarihi", "2008-01-02", "1.2.2008 tarihinde ssk lı olarak")],
        asked,
        question=IB001_TEXT,
        today=TODAY,
    )

    assert value(result.facts, "ilk_sigortalilik_tarihi") == "2008-02-01"
    assert [f["from"] for f in result.filled] == ["quote"]


# Task 26d: the insurance history and the status determination.

OLD_AGE = get_topic("olum_yaslilik_aylik")
IB001_TEXT = (
    "1.2.2008 tarihinde ssk lı olarak işr başladım. Sonrasında 23.07.2013 tarihinde 4c li olarak "
    "işe başladım ve hala 4c devam ediyorum. 4a günüm 250. Emeklilik şartlarım nedir"
)


def old_age(*facts: IntakeFact, question: str = IB001_TEXT) -> CaseFacts:
    extracted = IntakeOutput(topic=OLD_AGE.id, title="Emeklilik", facts=list(facts))
    return build(OLD_AGE, extracted, None, question)


def picked(key: str, option: str) -> IntakeFact:
    return IntakeFact(key=key, value=option, option=option, status="known")


def value(facts: CaseFacts, key: str) -> str | None:
    return next(f.value for f in facts.facts if f.key == key)


def test_a_first_and_a_last_status_that_differ_make_several_statuses_known() -> None:
    facts = old_age(picked("ilk_sigortalilik_hali", "4a"), picked("sigortalilik_hali", "4c"))

    assert value(facts, "birden_fazla_hal") == "Birden fazla sigortalılık haline tabi olunmuştur"
    assert status_order(OLD_AGE, facts) == ["several_statuses", "status_changed"]


def test_two_different_statuses_override_a_no_on_several_statuses() -> None:
    """The "no" is the intake model's reading; the first and last status are the stronger
    evidence (review of 26d)."""
    facts = old_age(
        picked("ilk_sigortalilik_hali", "4a"),
        picked("sigortalilik_hali", "4c"),
        picked("birden_fazla_hal", "hayir"),
    )

    assert value(facts, "birden_fazla_hal") == "Birden fazla sigortalılık haline tabi olunmuştur"
    assert status_order(OLD_AGE, facts) == ["several_statuses", "status_changed"]


def test_a_no_on_several_statuses_stands_when_the_statuses_do_not_contradict_it() -> None:
    same = old_age(
        picked("ilk_sigortalilik_hali", "4a"),
        picked("sigortalilik_hali", "4a"),
        picked("birden_fazla_hal", "hayir"),
    )
    half = old_age(picked("sigortalilik_hali", "4c"), picked("birden_fazla_hal", "hayir"))

    assert value(same, "birden_fazla_hal") == "Tek bir sigortalılık haline tabi olunmuştur"
    assert value(half, "birden_fazla_hal") == "Tek bir sigortalılık haline tabi olunmuştur"


def test_one_status_or_an_unknown_one_derives_nothing() -> None:
    same = old_age(picked("ilk_sigortalilik_hali", "4a"), picked("sigortalilik_hali", "4a"))
    half = old_age(picked("sigortalilik_hali", "4c"))

    assert value(same, "birden_fazla_hal") is None and status_order(OLD_AGE, same) == []
    assert value(half, "birden_fazla_hal") is None and status_order(OLD_AGE, half) == []


def test_a_first_insurance_before_the_transition_date_calls_for_the_order() -> None:
    before = old_age(IntakeFact(key="ilk_sigortalilik_tarihi", value="01.02.2008", status="known"))
    after = old_age(
        IntakeFact(key="ilk_sigortalilik_tarihi", value="01.02.2009", status="known"),
        question="İlk sigortalılığım 1.2.2009 tarihinde başladı, emeklilik şartlarım nedir?",
    )

    assert status_order(OLD_AGE, before) == ["first_before_transition"]
    assert status_order(OLD_AGE, after) == []


def test_a_template_without_the_history_has_no_status_order() -> None:
    facts = build(TOPIC, intake(KIDEM), None)

    assert status_order(TOPIC, facts) == []


def test_an_answer_that_gives_the_last_status_completes_the_history() -> None:
    facts = old_age(picked("ilk_sigortalilik_hali", "4a"), picked("talep_turu", "yaslilik_ayligi"))
    clarification = clarification_for(OLD_AGE, facts, {}, today=TODAY)
    assert clarification is not None
    asked = {q.fact_key: q.id for q in clarification.questions}
    assert "ilk_sigortalilik_hali" not in asked and "birden_fazla_hal" not in asked

    answered = apply_answers(
        OLD_AGE,
        clarification,
        [ClarificationAnswer(question_id=asked["sigortalilik_hali"], value="4c")],
        facts,
        today=TODAY,
    )

    assert value(answered, "birden_fazla_hal") == "Birden fazla sigortalılık haline tabi olunmuştur"


def test_holds_known_counts_a_branch_only_when_its_facts_are_known() -> None:
    condition = {"talep_turu": ["yaslilik_ayligi", "unknown"]}
    unknown = old_age()
    known = old_age(picked("talep_turu", "yaslilik_ayligi"))

    assert holds(OLD_AGE, unknown, condition) and not holds_known(OLD_AGE, unknown, condition)
    assert holds_known(OLD_AGE, known, condition)
    assert holds_known(OLD_AGE, unknown, {})


def test_a_fact_stored_with_a_former_option_label_keeps_its_option() -> None:
    """A conversation open across the label change of 154b keeps `fiil` and `kendiliginden`: the
    former label names the option for one release (review of 154b) and reads as the label now."""
    topic = get_topic("idari_para_cezasi")
    earlier = CaseFacts(
        title="T",
        facts=[
            Fact(
                key="fiil",
                label="Fiil",
                value="İşe giriş bildirgesi süresinden sonra verildi",
                status="known",
            ),
            Fact(key="kendiliginden", label="K", value="Kendiliğinden verildi", status="known"),
        ],
    )
    facts = build(topic, IntakeOutput(topic=topic.id, title="T", facts=[]), earlier)
    by_key = {f.key: f for f in facts.facts}
    fiil, own = topic.fact("fiil"), topic.fact("kendiliginden")
    assert fiil is not None and own is not None
    now = {o.value: o.label for o in [*fiil.choices, *own.choices]}
    assert (by_key["fiil"].status, by_key["fiil"].value) == ("known", now["ise_giris_gec"])
    assert by_key["kendiliginden"].value == now["kendiliginden"]
    # A label no option ever had stays no option.
    other = CaseFacts(
        title="T", facts=[Fact(key="fiil", label="F", value="Başka bir şey", status="known")]
    )
    unknown = build(topic, IntakeOutput(topic=topic.id, title="T", facts=[]), other)
    assert next(f for f in unknown.facts if f.key == "fiil").status == "unknown"


def test_a_deciding_fact_empties_the_roles_and_a_default_needs_no_critical_fact() -> None:
    """Task 29b-1 review: a given fact that decides the outcome alone (S1) leaves ask, branch and
    assume empty; one that is unknown, or no fact of the template, changes nothing. A non-critical
    fact with a default is assumed (never asked, never a branch)."""
    facts = build(TOPIC, intake(KIDEM), None)
    listed = {
        "needed_facts": ["isci_sayisi"],
        "branch_facts": ["sozlesme_turu"],
        "assumed_facts": [{"key": "yer_alti", "value": "Yer altı işi değildir."}],
    }
    base = IntakeOutput(topic="ise_iade", title="t", facts=[], **listed)

    decided = fact_roles(TOPIC, facts, base.model_copy(update={"deciding_fact": "kidem"}))
    unknown = fact_roles(TOPIC, facts, base.model_copy(update={"deciding_fact": "isci_sayisi"}))
    foreign = fact_roles(TOPIC, facts, base.model_copy(update={"deciding_fact": "nope"}))

    assert (decided.ask, decided.branch, decided.assume) == ([], [], [])
    assert unknown.ask == ["isci_sayisi"] and foreign.ask == ["isci_sayisi"]
    assert IntakeOutput(topic="ise_iade", title="t", facts=[]).deciding_fact is None

    topic = get_topic("idari_para_cezasi")
    found = build(topic, IntakeOutput(topic=topic.id, title="t", facts=[]), None)
    out = IntakeOutput(topic=topic.id, title="t", facts=[], needed_facts=["onceki_tespit_tarihi"])
    roles = fact_roles(topic, found, out)

    assert not topic.fact("onceki_tespit_tarihi").critical  # type: ignore[union-attr]
    assert roles.ask == [] and roles.branch == []
    assert [a.key for a in roles.assume] == ["onceki_tespit_tarihi"]


def test_a_fact_asked_by_an_aspect_is_asked_exactly_when_the_question_asks_it() -> None:
    """Task 29b-3: the wage is asked of an amount question (aspect `tutar`) and of no other, and
    its question covers the benefits' (`also_asks`)."""
    from agent.facts import with_aspect_facts

    topic = get_topic("kidem_ihbar")
    facts = build_facts(
        topic,
        IntakeOutput(
            topic=topic.id,
            title="t",
            facts=[IntakeFact(key="soru_konusu", option="ihbar", status="known")],
        ),
        None,
        question="q",
        today=date(2026, 12, 14),
    )

    assert with_aspect_facts(topic, facts, ["fesih_tarihi"], ["tutar"]) == ["fesih_tarihi", "ucret"]
    assert with_aspect_facts(topic, facts, ["ucret", "fesih_tarihi"], ["kosul"]) == ["fesih_tarihi"]
    assert with_aspect_facts(topic, facts, ["yardim_niteligi"], ["tutar"]) == ["ucret"]
    # No analysis stays no analysis unless the aspect asks something.
    assert with_aspect_facts(topic, facts, None, ["kosul"]) is None
    assert with_aspect_facts(topic, facts, None, ["tutar"]) == ["ucret"]
    # A wage that is given is not asked again.
    given = facts.model_copy(
        update={
            "facts": [
                Fact(key=f.key, label=f.label, value="40.000 TL", status="known")
                if f.key == "ucret"
                else f
                for f in facts.facts
            ]
        }
    )
    assert with_aspect_facts(topic, given, [], ["tutar"]) == []
    # A bilgi question ("kıdem tazminatı tavanı ne kadar") asks the rule, not a fact of a case:
    # the aspect `tutar` does not ask the wage.
    assert with_aspect_facts(topic, facts, ["fesih_tarihi"], ["tutar"], "bilgi") == ["fesih_tarihi"]
    assert with_aspect_facts(topic, facts, None, ["tutar"], "bilgi") is None


def test_the_wage_is_critical_only_for_a_question_that_asks_it() -> None:
    topic = get_topic("kidem_ihbar")
    facts = build_facts(
        topic,
        IntakeOutput(topic=topic.id, title="t", facts=[]),
        None,
        question="q",
        today=date(2026, 12, 14),
    )

    assert "ucret" not in critical_unknown(topic, facts)
    assert "ucret" in critical_unknown(topic, facts, ["ucret"])
