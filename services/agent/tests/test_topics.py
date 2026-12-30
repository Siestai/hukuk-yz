"""The topic templates: the question set of each topic is the template's, with sources and
without a progressive form; each eval case falls into its template and is asked what it wants."""

import json
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from agent.classify import asked_aspects
from agent.facts import (
    alias_picks,
    build_facts,
    clarification_for,
    critical_unknown,
    follow_up,
    with_aspect_facts,
)
from agent.kunye import kunyes_in_text, manifest_key, mapped
from agent.llm_schemas import IntakeFact, IntakeOutput
from agent.topics import (
    GENERAL,
    TOPICS_DIR,
    StatusRole,
    Topic,
    TopicFact,
    dates_in,
    get_topic,
    load_topics,
    parse_date,
)
from hukuk_models.chat import CaseFacts, QuestionInput
from hukuk_models.formal_turkish import progressive_forms

EXPECTED = {
    "calisma_kosulu_degisikligi",
    "grev_lokavt",
    "hakli_fesih_devamsizlik",
    "hizmet_tespiti",
    "idari_para_cezasi",
    "ise_iade",
    "kidem_ihbar",
    "olum_yaslilik_aylik",
    "sgk_bildirim_prim",
    "tis_sendikal",
    "ucret_turu",
    "yillik_izin",
    GENERAL,
}
EVAL = Path(__file__).parents[3] / "eval"
CASES = {
    case["id"]: case
    for case in (
        yaml.safe_load(p.read_text(encoding="utf-8"))
        for p in sorted((EVAL / "cases").glob("*.yaml"))
    )
}
# The raw intake output of the first real eval run, one file per case (task 19, B5).
INTAKE_RECORDS = EVAL / "fixtures" / "intake"


def test_the_templates_of_the_eval_topics_and_the_general_one_exist() -> None:
    assert set(load_topics()) == EXPECTED


def test_a_topic_without_a_template_gets_the_general_one() -> None:
    assert get_topic("sendika_tis").id == GENERAL
    assert get_topic(None).id == GENERAL
    assert get_topic("ise_iade").id == "ise_iade"


# What a user reads (the question card, the facts panel) or the model takes as a rule; option
# values, keys and search queries are identifiers and words of the sources.
VISIBLE = {"title", "description", "label", "text", "why", "traps", "needs"}


def _visible(node: Any, key: str = "") -> Iterator[str]:
    if isinstance(node, str):
        if key in VISIBLE:
            yield node
    elif isinstance(node, list):
        for item in node:
            yield from _visible(item, key)
    elif isinstance(node, dict):
        for name, value in node.items():
            yield from _visible(value, name)


@pytest.mark.parametrize("path", sorted(TOPICS_DIR.glob("*.yaml")), ids=lambda p: p.stem)
def test_a_template_uses_the_formal_register(path: Path) -> None:
    assert progressive_forms(_visible(yaml.safe_load(path.read_text(encoding="utf-8")))) == []


@pytest.mark.parametrize("topic_id", sorted(EXPECTED))
def test_every_asked_question_is_valid_input_and_every_critical_fact_is_asked(
    topic_id: str,
) -> None:
    for fact in get_topic(topic_id).facts:
        if fact.question is None:
            assert not fact.critical
            continue
        QuestionInput(
            kind=fact.question.kind,
            options=[{"value": o.value, "label": o.label} for o in fact.question.options],
        )
        assert fact.question.why


@pytest.mark.parametrize("topic_id", sorted(EXPECTED - {GENERAL}))
def test_a_topic_names_what_to_read(topic_id: str) -> None:
    topic = get_topic(topic_id)
    assert topic.must_read
    assert topic.queries
    assert topic.traps


def _topic(*facts: dict[str, Any]) -> Topic:
    return Topic.model_validate(
        {"id": "t", "title": "T", "description": "T.", "facts": list(facts)}
    )


BRANCH = {
    "key": "dal",
    "label": "Dal",
    "options": [{"value": "a", "label": "A"}, {"value": "b", "label": "B"}],
}


def _conditional(asked_when: dict[str, list[str]], *, critical: bool = True) -> dict[str, Any]:
    return {
        "key": "olgu",
        "label": "Olgu",
        "critical": critical,
        "asked_when": asked_when,
        "question": {"text": "Olgu?", "why": "Gerekir.", "kind": "text"},
    }


ASKED_BRANCH: dict[str, Any] = {
    "key": "dal",
    "label": "Dal",
    "critical": True,
    "question": {
        "text": "Dal?",
        "why": "Gerekir.",
        "kind": "choice",
        "options": [{"value": "a", "label": "A"}],
    },
}


def test_a_condition_names_a_branch_fact_and_its_options() -> None:
    topic = _topic(BRANCH, _conditional({"dal": ["a", "unknown"]}))
    assert topic.facts[1].asked_when == {"dal": ["a", "unknown"]}
    # A branch fact that is asked while unknown may open its facts on one value only.
    assert _topic(ASKED_BRANCH, _conditional({"dal": ["a"]})).facts[1].asked_when == {"dal": ["a"]}


@pytest.mark.parametrize(
    ("facts", "error"),
    [
        ((BRANCH, _conditional({"yok": ["a"]})), "no fact yok"),
        ((BRANCH, _conditional({"dal": ["c"]})), "not an option of dal"),
        ((BRANCH, _conditional({"dal": []})), "no value"),
        ((BRANCH, _conditional({"dal": ["a"]}, critical=False)), "for a critical fact only"),
        (({"key": "dal", "label": "Dal"}, _conditional({"dal": ["a"]})), "dal has no options"),
        ((_conditional({"olgu": ["a"]}),), "itself"),
        # Never asked and not listing "unknown": the fact would drop silently.
        ((BRANCH, _conditional({"dal": ["a"]})), "never asked"),
        (
            (
                {**ASKED_BRANCH, "key": "ust", "question": {**ASKED_BRANCH["question"]}},
                {**ASKED_BRANCH, "asked_when": {"ust": ["a"]}},
                _conditional({"dal": ["a"]}),
            ),
            "never asked",
        ),
        (
            (
                {"key": "dal", "label": "Dal", "options": [{"value": "unknown", "label": "?"}]},
                _conditional({"dal": ["unknown"]}),
            ),
            "the unknown state",
        ),
        (
            (
                {
                    "key": "dal",
                    "label": "Dal",
                    "options": [{"value": "a", "label": "A"}],
                    "question": {
                        "text": "Dal?",
                        "why": "Gerekir.",
                        "kind": "choice",
                        "options": [{"value": "a", "label": "A"}],
                    },
                },
            ),
            "options of its question",
        ),
    ],
)
def test_a_condition_on_no_such_fact_or_value_is_refused(
    facts: tuple[dict[str, Any], ...], error: str
) -> None:
    with pytest.raises(ValidationError, match=error):
        _topic(*facts)


# What each eval question states of the facts that steer the template, as the intake is to read
# it; the rest of the facts the question leaves unknown.
STATED: dict[str, dict[str, str]] = {
    "SB-001": {"kidem": "5 ay"},
    "SB-002": {"sigortalilik_hali": "4c", "talep_turu": "olum_toptan_odemesi"},
    "SB-003": {"degisiklik_konusu": "ucret"},
    "SB-005": {},
    "SB-006": {},
    "SB-008": {"soru_konusu": "askerlik", "fesih_nedeni": "askerlik"},
    "SB-010": {},
    "SB-012": {"bildirim_konusu": "eksik_gun", "eksik_gun_kodu": "06"},
    "SB-013": {"degisiklik_konusu": "calisma_saati"},
    "SB-014": {"ceza_turu": "bildirge"},
    "SB-016": {"belge_30_gun": "30 gün içinde verildi", "odeme_15_gun": "15 gün içinde ödenmedi"},
    "SB-019": {"fiil": "yalniz_kazanc_eksik"},
    "SB-021": {"fiil": "bordro_gecersiz"},
    "SB-024": {"bildirim_konusu": "ise_giris"},
    "SB-026": {"tespit_yolu": "ilam"},
    "SB-027": {"fesih_sebebi": "devamsizlik", "mazeret_bildirimi": "hayir"},
    "SB-032": {"soru_konusu": "esas_ucret"},
    "SB-035": {"fesih_sebebi": "ucret_odenmemesi"},
    "SB-039": {
        "sendika_uyeligi": "dayanisma_aidati",
        "tis_yururluk": "01.01.2025-31.12.2026, imza 01.10.2025",
    },
    "SB-042": {"talep_turu": "kidem_yazisi"},
    "IB-001": {
        "sigortalilik_hali": "4c",
        "ilk_sigortalilik_tarihi": "01.02.2008",
        "talep_turu": "yaslilik_ayligi",
    },
    "IB-002": {"fiil": "isyeri_bildirgesi"},
    "IB-003": {"soru_konusu": "kidem_hakki"},
    "IB-004": {"soru_konusu": "ihbar"},
    "IB-005": {"soru_konusu": "ihbar"},
    "IB-006": {"fiil": "isyeri_bildirgesi"},
    # The amount of the notice pay ("ne kadar") rests on the wage as well: the branch is not given.
    "IB-007": {"fesih_tarihi": "10.10.2026", "fesih_nedeni": "isveren", "hizmet_suresi": "3 yıl"},
    # Task 154a: the hire declaration found missing at an inspection, given on the employer's own
    # motion before the report: the act and the own-motion fact are stated.
    "IB-008": {"fiil": "ise_giris_gec", "kendiliginden": "kendiliginden"},
    # "emeklilik nedeniyle": the reason of the leaving; the entry date is the rule's scope (the
    # template has no fact of it).
    "IB-009": {"soru_konusu": "kidem_hakki", "fesih_nedeni": "isci_emeklilik"},
    "IB-010": {"soru_konusu": "ihbar"},
    # No template covers the minimum wage support: the general template, nothing stated of it.
    "IB-011": {},
    # Task 29b-0: the bordro fact is in the question; nothing else is stated.
    "IB-012": {"fiil": "bordro_gecersiz"},
    # Task 38: the person is described in the question; the general template, nothing stated.
    "IB-013": {},
}
# Asked beyond the case's must_ask, and why it is not out of place.
ALSO_ASKED: dict[str, set[str]] = {
    # The event date (md. 4) and the full year of service (1475 m.14) hold in the askerlik branch.
    # The askerlik facts: see the bilgi cases below.
    "SB-008": {
        "fesih_tarihi",
        "hizmet_suresi",
        *("sevk_tarihi", "sevk_tehiri", "sonraki_calisma", "ayrilis_gerekcesi"),
    },
    # The question does not say whether the declaration was late or found by an inspection.
    "SB-014": {"fiil", "kendiliginden"},
    # The act the fine is for decides which sub-clause facts follow; the question does not say.
    # The fine type and the own-motion declaration: see the bilgi cases below.
    "SB-016": {"fiil", "ceza_turu", "kendiliginden"},
    # Task 29b-0: the cases below were emptied of `must_ask` (`asks: none`); the template still asks
    # these of a case until the agent changes (29b-1). This test measures the template.
    "SB-001": {
        "isci_sayisi",
        "sozlesme_turu",
        "bildirim_tarihi",
        "onceki_donem",
        "yer_alti",
        "kisaltma",
    },
    "SB-006": {"kanuni_mi", "yasakli_isyeri", "uyelik_ve_katilim", "grev_disi_isci_ilani"},
    "SB-019": {"tespit_sekli", "bildirim_belgesi"},
    "SB-021": {"tutanakla_teslim", "odeme_sekli", "defter_turu"},
    # The six workdays of m.26 run from the day the employer learnt of the absence.
    "SB-027": {
        "olay_tarihi",
        *(
            "devamsizlik_is_gunu",
            "isciye_ulasma",
            "tutanak_tarihi",
            "savunma_talebi_tarihi",
            "fesih_bildirimi_tarihi",
        ),
    },
    "SB-039": {"dayanisma_talep_tarihi", "tis_yararlanma_hukmu", "hak_edis_tarihi"},
    "IB-012": {"tutanakla_teslim", "odeme_sekli", "defter_turu"},
    # Rule questions (`expected.asks: none`, task 26a): the template still asks the facts of a
    # case; with the question type of task 26b nothing is asked. This test measures the template.
    # Task 29b-3: the wage items are asked with the amount (`ucret`, by the aspect `tutar`), no
    # longer in the ihbar branch of a rule question.
    "IB-003": {"fesih_tarihi", "fesih_nedeni", "hizmet_suresi"},
    "IB-004": {"fesih_tarihi", "fesih_nedeni", "hizmet_suresi"},
    "IB-005": {"fesih_tarihi", "fesih_nedeni", "hizmet_suresi"},
    # Task 154a: rule questions too (`asks: none`); the template asks a case these, the question
    # analysis drops them (`needed_facts`), the type asks nothing of a bilgi question.
    "IB-009": {"fesih_tarihi", "hizmet_suresi"},
    "IB-010": {"fesih_tarihi", "fesih_nedeni", "hizmet_suresi"},
    # A case on the template-free path: the general template asks any case its date and status;
    # neither changes this answer, and the question analysis drops both (task 154a).
    "IB-011": {"olay_tarihi", "statu"},
    "IB-013": {"olay_tarihi", "statu"},
    # The same for the bilgi cases whose must_ask task 26b emptied (the facts they asked are now
    # what the answer says varies): the template still asks them of a case.
    "SB-002": {"ilk_sigortalilik_tarihi"},
    "SB-003": {"yazili_bildirim", "yazili_kabul", "dusurulen_kalem", "tis_var_mi"},
    "SB-012": {"calisma_bicimi"},
    "SB-013": {"calisma_saati_kaynagi", "kaymanin_kapsami", "somut_etki", "sure_sinirlari"},
    "SB-024": {"tescil_ve_calistirma_tarihi", "isyeri_kolu"},
    "SB-026": {"hizmet_yillari", "bildirim_durumu"},
    "SB-032": {"yardim_niteligi"},
    "SB-005": {"tis_maddesi", "sendika_uyeligi", "tis_yururluk", "odenmeyen_donem"},
    "SB-035": {"ucret_odeme_durumu", "hizmet_suresi", "fesih_bildirimi_tarihi", "olay_tarihi"},
    "SB-042": {"ilk_sigortalilik_tarihi"},
}


def test_every_case_has_what_its_template_steers_on() -> None:
    assert set(STATED) == set(CASES)


@pytest.mark.parametrize("case_id", sorted(CASES))
def test_a_case_is_asked_its_must_ask_from_its_template_and_nothing_out_of_place(
    case_id: str,
) -> None:
    case = CASES[case_id]
    topic = get_topic(case["expected"]["topic"])
    assert topic.id == case["expected"]["topic"]
    extracted = IntakeOutput(
        topic=topic.id,
        title=case_id,
        facts=[IntakeFact(key=k, value=v, status="known") for k, v in STATED[case_id].items()],
    )
    assert {f.key for f in extracted.facts} <= {f.key for f in topic.facts}
    facts = build_facts(topic, extracted, None, question=case["question"], today=date(2026, 11, 22))
    # What the intake asks: the template's critical facts, and the facts the question's aspect asks
    # for (task 29b-3: the wage of an amount question, which also covers the benefits).
    keys = with_aspect_facts(
        topic, facts, critical_unknown(topic, facts), asked_aspects(case["question"], []).aspects
    )
    clarification = clarification_for(topic, facts, {}, needed=keys)
    asked = {q.fact_key for q in clarification.questions} if clarification else set()

    assert asked == set(case["expected"]["must_ask"]) | ALSO_ASKED.get(case_id, set())


def _nothing_known(topic: Topic) -> CaseFacts:
    extracted = IntakeOutput(topic=topic.id, title=topic.title, facts=[])
    return build_facts(topic, extracted, None, question="", today=date(2026, 11, 22))


@pytest.mark.parametrize("topic_id", sorted(EXPECTED))
def test_with_the_branch_unknown_no_critical_fact_drops_silently(topic_id: str) -> None:
    """Every critical fact is asked at once, or after one answer of the first questions."""
    topic = get_topic(topic_id)
    facts = _nothing_known(topic)
    first = clarification_for(topic, facts, {})
    asked = {q.fact_key for q in first.questions} if first else set()
    for fact in topic.facts:
        # A fact the aspect of the question asks for is asked by it (`test_facts.py`), not here.
        if not fact.critical or fact.key in asked or fact.asked_aspects:
            continue
        assert first is not None and set(fact.asked_when) <= asked, fact.key
        chosen = {
            key: next(o.label for o in branch.choices if o.value in states)
            for key, states in fact.asked_when.items()
            if (branch := topic.fact(key)) is not None
        }
        answered = facts.model_copy(
            update={
                "facts": [
                    f.model_copy(update={"value": chosen[f.key], "status": "known"})
                    if f.key in chosen
                    else f
                    for f in facts.facts
                ]
            }
        )
        more = follow_up(topic, first, answered, {})
        assert more is not None and fact.key in {q.fact_key for q in more.questions}, fact.key


@pytest.mark.parametrize("case_id", sorted(CASES))
def test_a_case_falls_into_its_template_with_the_recorded_intake(case_id: str) -> None:
    """The intake model's recorded output for the case (not a fake), read the way the intake
    node reads it: `eval/fixtures/intake/SB-NNN.json` holds the raw `IntakeOutput` JSON."""
    record = INTAKE_RECORDS / f"{case_id}.json"
    if not record.exists():
        pytest.skip(f"no recorded intake output yet: {record.name} (the first real eval run)")
    out = IntakeOutput.model_validate(json.loads(record.read_text(encoding="utf-8")))

    assert get_topic(out.topic).id == CASES[case_id]["expected"]["topic"]


def test_a_default_is_for_any_fact_and_the_templates_name_theirs() -> None:
    """Task 29b-1: the default is the ordinary value of a fact, assumed and never asked, critical
    or not; the templates' defaults are these (the partners' decisions of 11.12.2026 and the
    ordinary 'no earlier finding' of the penalty template)."""
    base = {"key": "k", "label": "K"}
    plain = TopicFact.model_validate({**base, "default": "Olağan durum."})
    assert plain.default == "Olağan durum." and not plain.critical

    defaults = {
        (t.id, f.key): f.default for t in load_topics().values() for f in t.facts if f.default
    }

    assert set(defaults) == {
        ("ise_iade", "onceki_donem"),
        ("idari_para_cezasi", "tutanakla_teslim"),
        ("idari_para_cezasi", "bildirim_belgesi"),
        ("idari_para_cezasi", "onceki_tespit_tarihi"),
        ("tis_sendikal", "dayanisma_talep_tarihi"),
    }


ASKS_NONE = sorted(c for c, case in CASES.items() if case["expected"].get("asks") == "none")


@pytest.mark.parametrize("case_id", ASKS_NONE)
async def test_a_recorded_intake_of_an_asks_none_case_asks_nothing_under_the_new_rule(
    case_id: str,
) -> None:
    """Task 29b-1: each `asks: none` case's recorded intake (an old schema: no role lists, the
    legacy path) goes through the intake's decision; no question comes out of it."""
    from agent.llm import Llm, Models
    from agent.llm_schemas import AskGuardOutput
    from agent.nodes import Thread, decide_intake

    record = INTAKE_RECORDS / f"{case_id}.json"
    if not record.exists():
        pytest.skip(f"no recorded intake output: {record.name}")
    out = IntakeOutput.model_validate(json.loads(record.read_text(encoding="utf-8")))

    class Recorded(Llm):
        async def run(self, tier, output_type, instructions, prompt):  # type: ignore[no-untyped-def]
            return out if output_type is IntakeOutput else AskGuardOutput(answers=[])

    made = await decide_intake(
        Recorded(Models("r", "r")), CASES[case_id]["question"], Thread(), date(2026, 12, 11)
    )

    assert made.asked == [], case_id


# The words of the question a template's scope must name, for the cases whose recorded intake fell
# into the general template (round 2): what the classifier is given, not what it answered.
SCOPE_WORDS = {
    "SB-008": ["askerlik", "işten ayrılma"],
    "SB-032": ["giydirilmiş ücret", "yemek", "yol", "yemek kartı"],
}


@pytest.mark.parametrize("case_id", sorted(SCOPE_WORDS))
def test_the_intake_is_given_a_scope_that_names_the_subject_of_the_case(case_id: str) -> None:
    from agent.prompts import intake_prompt

    case = CASES[case_id]
    prompt = intake_prompt(case["question"], load_topics(), None)
    listing = json.loads(prompt.split("Konular:\n", 1)[1].split("\n\nSoru:", 1)[0])
    scope = next(t["kapsam"] for t in listing if t["topic"] == case["expected"]["topic"])

    assert [w for w in SCOPE_WORDS[case_id] if w not in scope.lower()] == []


def test_parse_date_reads_iso_and_turkish_dates() -> None:
    assert parse_date("2026-10-03") == parse_date("03.10.2026")
    assert parse_date("dün") is None
    assert parse_date("31.02.2026") is None


@pytest.mark.parametrize(
    "written",
    [
        "1.2.2008",
        "01.02.2008",
        "1/2/2008",
        "1-2-2008",
        "2008-02-01",
        "1 Şubat 2008",
        "01 şubat 2008",
    ],
)
def test_parse_date_reads_the_spellings_turkish_users_write_day_first(written: str) -> None:
    assert parse_date(written) == date(2008, 2, 1)
    assert dates_in(f"İlk sigorta girişim {written} tarihinde oldu.") == [date(2008, 2, 1)]


def test_dates_in_finds_each_distinct_valid_date() -> None:
    text = "1.2.2008 ile 01/02/2008 aynı gün; 3 Mart 2010 ve 32.1.2009 değil, 2011-4-5 de var."

    assert dates_in(text) == [date(2008, 2, 1), date(2010, 3, 3), date(2011, 4, 5)]
    assert dates_in("45 işçi çalışıyor") == []


def test_a_question_basis_names_a_section_of_a_genelge_not_the_whole_act() -> None:
    from agent.topics import Question

    def question(ref: str) -> Question:
        return Question.model_validate(
            {
                "text": "Belge kendiliğinden mi verildi?",
                "why": "Genelge ayrım yapmaktadır.",
                "kind": "text",
                "basis": [{"ref": ref, "category": "admin_act"}],
            }
        )

    assert question("2020/8 m.2.6.2.5").basis[0].ref == "2020/8 m.2.6.2.5"
    with pytest.raises(ValidationError, match="section"):
        question("2020/8")


def _reading(when: dict[str, list[str]], *facts: dict[str, Any]) -> Topic:
    return Topic.model_validate(
        {
            "id": "t",
            "title": "T",
            "description": "T.",
            "facts": list(facts),
            "must_read": [{"ref": "2020/8 m.2.8.1", "category": "admin_act", "when": when}],
        }
    )


def test_a_must_read_may_be_read_only_in_a_branch() -> None:
    assert _reading({"dal": ["a"]}, ASKED_BRANCH).must_read[0].when == {"dal": ["a"]}
    assert _reading({"dal": ["a", "unknown"]}, BRANCH).must_read[0].when == {
        "dal": ["a", "unknown"]
    }


@pytest.mark.parametrize(
    ("when", "facts", "error"),
    [
        ({"yok": ["a"]}, (BRANCH,), "no fact yok"),
        ({"dal": ["c"]}, (BRANCH,), "not an option of dal"),
        ({"dal": []}, (BRANCH,), "no value"),
        ({"dal": ["a"]}, ({"key": "dal", "label": "Dal"},), "dal has no options"),
        # Never asked and not listing "unknown": the source would silently go unread.
        ({"dal": ["a"]}, (BRANCH,), "never asked"),
    ],
)
def test_a_must_read_condition_on_no_such_fact_or_value_is_refused(
    when: dict[str, list[str]], facts: tuple[dict[str, Any], ...], error: str
) -> None:
    with pytest.raises(ValidationError, match=error):
        _reading(when, *facts)


def test_the_fine_template_reads_the_genelge_sections_of_its_branch_not_the_whole_act() -> None:
    topic = get_topic("idari_para_cezasi")
    reading = {r.ref: r.when for r in topic.must_read if r.category == "admin_act"}
    assert reading == {
        "2020/8 m.3.1": {},
        "2020/8 m.3.2": {},
        "2020/8 m.2.1.1": {"fiil": ["ise_giris_gec", "ise_giris_tespit"]},
        # Task 154b: the report's date and time against the moment the declaration was given.
        "2020/8 m.8.2.1": {"fiil": ["ise_giris_gec", "ise_giris_tespit"]},
        "2020/8 m.8.2.2": {"fiil": ["ise_giris_gec", "ise_giris_tespit"]},
        "2020/8 m.2.5": {"fiil": ["isyeri_bildirgesi", "unknown"]},
        "2020/8 m.2.8.1": {"fiil": ["bordro_gecersiz"]},
        "2020/8 m.2.8.3": {"fiil": ["bordro_gecersiz"]},
        "2020/8 m.2.6.2.5": {"fiil": ["yalniz_kazanc_eksik"]},
        # No section is named for these acts: the sections the search finds (at most six).
        "2020/8": {"fiil": ["defter_ibraz", "diger"]},
    }


def test_a_date_question_may_carry_options_and_no_other_non_choice_may() -> None:
    fact: dict[str, Any] = {
        "key": "tarih",
        "label": "Tarih",
        "question": {
            "text": "Hangi tarih?",
            "why": "Gerekir.",
            "kind": "date",
            "options": [{"value": "yok", "label": "Yapılmadı"}],
        },
    }
    assert _topic(fact).facts[0].choices[0].value == "yok"
    for kind in ("text", "number"):
        fact["question"] = {**fact["question"], "kind": kind}
        with pytest.raises(ValidationError, match="a choice has options"):
            _topic(fact)


def test_the_absence_template_asks_each_document_as_a_date_with_a_no_date_answer() -> None:
    topic = get_topic("hakli_fesih_devamsizlik")
    keys = ("tutanak_tarihi", "savunma_talebi_tarihi", "fesih_bildirimi_tarihi")

    assert topic.fact("yazili_belge") is None
    for key in keys:
        fact = topic.fact(key)
        assert fact is not None and fact.critical and fact.question is not None
        assert fact.question.kind == "date"
        assert [o.value for o in fact.question.options] == ["yok"]


# The template audit (task 26a): what a template requires or names is in the knowledge base in a
# readable band, or listed under `not_read` with the reason. The manifest is a snapshot of the live
# KB (`eval/kb_manifest.json`, README "KB manifest").
MANIFEST = json.loads((EVAL / "kb_manifest.json").read_text(encoding="utf-8"))
# The bands a live check found after the manifest's snapshot (task 154b, live KB read only on
# 05.12.2026): 5510 Geçici 9 was approved after the 30.11 snapshot listed it as low. A later
# manifest supersedes this; an entry here never lowers a band to readable without that check.
# TODO(154b): remove this override once `eval/kb_manifest.json` is refreshed from the live KB and
# lists 5510 Geçici 9 in a readable band (then the manifest alone holds).
LIVE_CHECK = {"5510 Geçici 9": "approved"}
BANDS: dict[str, str] = {**MANIFEST["statute"], **MANIFEST["admin_act"], **LIVE_CHECK}
READABLE = set(MANIFEST["readable_bands"])


def _required(topic: Topic) -> dict[str, str]:
    """The manifest künye of each `must_read` and question `basis`, and where it stands; whole
    genelges and decisions have no manifest künye and are left out."""
    found: dict[str, str] = {}
    for source in topic.must_read:
        if (key := manifest_key(source.ref)) is not None:
            found.setdefault(key, "must_read")
    for fact in topic.facts:
        for basis in fact.question.basis if fact.question else []:
            if (key := manifest_key(basis.ref)) is not None:
                found.setdefault(key, f"basis {fact.key}")
    return found


def _named(topic: Topic) -> dict[str, str]:
    """The künye the template's own texts name (`description`, `traps`, question `why`)."""
    texts = [("description", topic.description)] + [("traps", t) for t in topic.traps]
    texts += [(f"why {f.key}", f.question.why) for f in topic.facts if f.question is not None]
    found: dict[str, str] = {}
    for where, text in texts:
        for key in kunyes_in_text(text):
            found.setdefault(key, where)
    return found


def _not_read(topic: Topic) -> set[str]:
    return {manifest_key(r.ref) or r.ref for r in topic.not_read}


def test_the_manifest_lists_bands_by_kunye() -> None:
    assert MANIFEST["readable_bands"] == ["approved", "high", "medium"]
    assert BANDS["4857 m.17"] in READABLE and BANDS["5510 Geçici 2"] in READABLE
    assert BANDS["2018/38 m.K3-2"] in READABLE
    assert set(BANDS.values()) <= READABLE | {"low"}


@pytest.mark.parametrize("topic_id", sorted(EXPECTED))
def test_every_source_a_template_requires_is_readable_in_the_kb_or_not_read(
    topic_id: str,
) -> None:
    topic = get_topic(topic_id)
    unreadable = {
        key: f"{where}: {BANDS.get(key, 'KB-de yok')}"
        for key, where in _required(topic).items()
        if BANDS.get(key) not in READABLE and key not in _not_read(topic)
    }
    assert unreadable == {}


@pytest.mark.parametrize("topic_id", sorted(EXPECTED))
def test_every_kunye_a_template_names_is_read_a_basis_or_not_read(topic_id: str) -> None:
    topic = get_topic(topic_id)
    listed = set(_required(topic)) | _not_read(topic)
    assert {k: where for k, where in _named(topic).items() if k not in listed} == {}


@pytest.mark.parametrize("topic_id", sorted(EXPECTED))
def test_a_not_read_entry_is_a_kunye_the_template_names_or_rests_on(topic_id: str) -> None:
    topic = get_topic(topic_id)
    for entry in topic.not_read:
        key = manifest_key(entry.ref)
        assert key is not None, entry.ref
        assert key in set(_named(topic)) | set(_required(topic)), entry.ref
        # What is readable and not read is a gap the template keeps for task 26c, said so.
        assert BANDS.get(key) not in READABLE or "26c" in entry.reason, entry.ref


def test_a_template_does_not_list_what_it_reads_as_not_read() -> None:
    with pytest.raises(ValidationError, match="not_read names a source the template reads"):
        Topic.model_validate(
            {
                "id": "t",
                "title": "T",
                "description": "T.",
                "facts": [],
                "must_read": [{"ref": "4857 m.17", "category": "statute"}],
                "not_read": [{"ref": "4857 m.17", "reason": "low bant"}],
            }
        )


def test_every_template_but_the_general_one_names_its_field() -> None:
    """Task 26b: a template's field limits its decision search; the general template's field is
    the question's (`agent.classify`)."""
    topics = load_topics()
    assert topics[GENERAL].domain is None
    assert all(t.domain is not None for t in topics.values() if t.id != GENERAL)


# Task 26c: the branch rule and the aliases of a branch.


@pytest.mark.parametrize("topic_id", sorted(EXPECTED))
def test_every_source_and_query_of_a_branched_template_names_its_branch_or_is_common(
    topic_id: str,
) -> None:
    topic = get_topic(topic_id)
    if not topic.branch_facts:
        assert all(not r.common for r in topic.must_read)
        return
    items = [(r.ref, r.when, r.common) for r in topic.must_read]
    items += [(q.text, q.when, q.common) for q in topic.queries]
    assert [name for name, when, common in items if bool(when) == common] == []


def test_the_branch_facts_are_the_unasked_option_facts_and_the_option_facts_a_condition_names() -> (
    None
):
    assert get_topic("kidem_ihbar").branch_facts == {"soru_konusu", "fesih_nedeni"}
    # Task 26d: the first status and several statuses are picked, never asked.
    assert get_topic("olum_yaslilik_aylik").branch_facts == {
        "talep_turu",
        "ilk_sigortalilik_hali",
        "birden_fazla_hal",
    }
    assert get_topic("ise_iade").branch_facts == set()


def _branched(**item: Any) -> dict[str, Any]:
    return {
        "id": "t",
        "title": "T",
        "description": "T.",
        "facts": [BRANCH],
        "must_read": [{"ref": "4857 m.17", "category": "statute", "common": True}],
        "queries": [{"text": "ortak", "common": True}],
        **item,
    }


def test_a_branched_template_leaves_no_source_or_query_unlabelled() -> None:
    assert Topic.model_validate(_branched()).queries[0].common
    with pytest.raises(ValidationError, match="unlabelled: \\['4857 m.18'\\]"):
        Topic.model_validate(_branched(must_read=[{"ref": "4857 m.18", "category": "statute"}]))
    # A plain string is a valid query, but in a branched template it names no branch.
    with pytest.raises(ValidationError, match="unlabelled: \\['düz'\\]"):
        Topic.model_validate(_branched(queries=["düz"]))
    with pytest.raises(ValidationError, match="in a branch \\(when\\) or in every branch"):
        Topic.model_validate(
            _branched(
                queries=[{"text": "ikisi", "common": True, "when": {"dal": ["a", "unknown"]}}]
            )
        )
    with pytest.raises(ValidationError, match="not an option of dal"):
        Topic.model_validate(_branched(queries=[{"text": "yanlış", "when": {"dal": ["c"]}}]))


def test_a_template_may_require_a_regulation_or_a_general_letter() -> None:
    """Task 27c: the schema accepts must_read and basis refs of the new types (no template names
    one yet: that needs an expert)."""
    topic = Topic.model_validate(
        _branched(
            must_read=[
                {
                    "ref": "yonetmelik-yillik-ucretli-izin-yonetmeligi m.4",
                    "category": "regulation",
                    "common": True,
                    "cite": True,
                },
                {
                    "ref": "Yıllık Ücretli İzin Yönetmeliği m.5",
                    "category": "regulation",
                    "common": True,
                },
                {
                    "ref": "genel-yazi-2024-11-19-106354419",
                    "category": "general_letter",
                    "when": {"dal": ["a", "unknown"]},
                },
            ]
        )
    )

    assert [r.category for r in topic.must_read] == ["regulation", "regulation", "general_letter"]
    assert all(mapped(r) for r in topic.must_read)


def _aliased(fact: dict[str, Any]) -> Topic:
    return Topic.model_validate(
        {
            "id": "t",
            "title": "T",
            "description": "T.",
            "facts": [fact],
            "queries": [{"text": "ortak", "common": True}],
        }
    )


def test_aliases_are_for_the_options_of_a_branch_fact_only() -> None:
    aliased = {
        **BRANCH,
        "options": [
            {"value": "a", "label": "A", "aliases": ["ihbar"]},
            {"value": "b", "label": "B", "aliases": ["kıdem tazminat"]},
        ],
    }
    assert _aliased(aliased).facts[0].options[0].aliases == ["ihbar"]
    shared = {
        **aliased,
        "options": [
            {"value": "a", "label": "A", "aliases": ["İhbar"]},
            {"value": "b", "label": "B", "aliases": ["ihbar"]},
        ],
    }
    with pytest.raises(ValidationError, match="an alias names two options"):
        _aliased(shared)
    # An asked choice no condition names is not a branch.
    asked = {**ASKED_BRANCH, "question": {**ASKED_BRANCH["question"]}}
    asked["question"]["options"] = [{"value": "a", "label": "A", "aliases": ["ihbar"]}]
    with pytest.raises(ValidationError, match="for the options of a branch fact"):
        _aliased(asked)
    # The no-date answer of a date question is no branch option.
    dated = {
        "key": "dal",
        "label": "Tarih",
        "question": {
            "text": "Hangi tarih?",
            "why": "Gerekir.",
            "kind": "date",
            "options": [{"value": "yok", "label": "Yapılmadı", "aliases": ["yapılmadı"]}],
        },
    }
    with pytest.raises(ValidationError, match="for the options of a branch fact"):
        _aliased(dated)


@pytest.mark.parametrize("topic_id", sorted(EXPECTED))
def test_only_branch_facts_of_the_templates_carry_aliases(topic_id: str) -> None:
    topic = get_topic(topic_id)
    aliased = {f.key for f in topic.facts if any(o.aliases for o in f.choices)}
    assert aliased <= topic.branch_facts


def _picks(topic_id: str, message: str, **known: str) -> dict[str, str | None]:
    topic = get_topic(topic_id)
    extracted = IntakeOutput(
        topic=topic_id,
        title="T",
        facts=[IntakeFact(key=k, option=v, value=v, status="known") for k, v in known.items()],
    )
    facts = build_facts(topic, extracted, None, question=message, today=date(2026, 11, 22))
    return {p.key: p.option for p in alias_picks(topic, facts, message)}


@pytest.mark.parametrize(
    ("message", "picked"),
    [
        # One option named: it is picked, also inflected and in capitals (Turkish İ / I).
        ("İhbar tazminatına nasıl hak kazanılır?", {"soru_konusu": "ihbar"}),
        ("İHBAR TAZMİNATI ne kadar", {"soru_konusu": "ihbar"}),
        ("Kıdem tazminatına hak kazanma koşulları", {"soru_konusu": "kidem_hakki"}),
        ("KIDEM TAZMİNATI şartları", {"soru_konusu": "kidem_hakki"}),
        # Two options named: the message does not decide the branch.
        ("İhbar ve kıdem tazminatı birlikte istenebilir mi", {}),
        ("Kıdem ve ihbar tazminatı alabilir miyim", {}),
        # A word that describes the person or the past names no branch.
        ("Kıdemli bir işçiyim, ihbar süresi ne kadar", {"soru_konusu": "ihbar"}),
        (
            "Askerliğimi yaptıktan sonra işe girdim, ihbar tazminatı alır mıyım",
            {"soru_konusu": "ihbar"},
        ),
        ("Askere gideceğim, kıdem tazminatı alabilir miyim", {}),
        ("Askere gitmek için işten ayrılırsam ne olur", {"soru_konusu": "askerlik"}),
        # An alias inside another word is not the alias.
        ("Önbildirim süresi ne kadardır", {}),
        ("Tazminat koşulları nelerdir", {}),
    ],
)
def test_a_branch_the_intake_left_unknown_is_filled_by_one_option_s_aliases(
    message: str, picked: dict[str, str]
) -> None:
    assert _picks("kidem_ihbar", message) == picked


def test_an_alias_never_overrides_what_the_intake_picked() -> None:
    assert _picks("kidem_ihbar", "İhbar tazminatı", soru_konusu="esas_ucret") == {}


def test_the_old_age_question_in_everyday_words_falls_into_the_old_age_branch() -> None:
    assert _picks("olum_yaslilik_aylik", "Emeklilik şartlarım nelerdir") == {
        "talep_turu": "yaslilik_ayligi"
    }
    assert _picks("olum_yaslilik_aylik", "Emekliliğim için kaç gün gerekir") == {
        "talep_turu": "yaslilik_ayligi"
    }
    assert _picks("olum_yaslilik_aylik", "Ne zaman emekli olabilirim") == {
        "talep_turu": "yaslilik_ayligi"
    }
    # Retirement and severance pay named together: the branch stays unknown.
    assert _picks("olum_yaslilik_aylik", "Emekli olup kıdem tazminatı alabilir miyim") == {}


@pytest.mark.parametrize(
    ("message", "picked"),
    [
        # "Emekli" describes the deceased, not the benefit asked for.
        ("babam emekliydi öldü annem aylık alır mı", {"talep_turu": "olum_ayligi"}),
        ("Eşim vefat etti, bana aylık bağlanır mı", {"talep_turu": "olum_ayligi"}),
        # A deceased who drew an old-age pension: both options named, the branch stays unknown.
        ("Emekli aylığı alan babam öldü, annem aylık alır mı", {}),
        ("Babamın emekliliği vardı, ölümünden sonra ne alırız", {}),
    ],
)
def test_a_death_question_about_a_retired_person_never_falls_into_the_old_age_branch(
    message: str, picked: dict[str, str]
) -> None:
    assert _picks("olum_yaslilik_aylik", message) == picked


@pytest.mark.parametrize(
    ("message", "picked"),
    [
        ("Maaşım düşürüldü, ne yapabilirim", {"degisiklik_konusu": "ucret"}),
        ("İşveren ücretimi indirdi", {"degisiklik_konusu": "ucret"}),
        # The pay the person earns describes them; it names no change.
        ("Asgari ücretle çalışıyorum, işyerimi başka şehre taşıdılar", {}),
        ("Asgari ücretle çalışıyorum, vardiyam değişti", {"degisiklik_konusu": "calisma_saati"}),
    ],
)
def test_the_pay_of_the_worker_names_no_change_of_pay(message: str, picked: dict[str, str]) -> None:
    assert _picks("calisma_kosulu_degisikligi", message) == picked


# Task 26d: the required citation and the insurance history.

# The sources whose citation the answer must carry, per template: the expert reviews this list
# (PR description); a change to it is a change of this table.
CITED = {
    # Task 154b: the report's date and time decide own motion (one of the two is enough).
    "idari_para_cezasi": {"5510 m.102", "5510 m.11", "2020/8 m.8.2.1", "2020/8 m.8.2.2"},
    # Task 154b: 5510 Geçici 9 when the first insurance falls in 8.9.1999-30.4.2008.
    "kidem_ihbar": {"4857 m.24", "4857 m.25", "5510 m.Geçici 9"},
    "olum_yaslilik_aylik": {"5510 m.Geçici 2", "2018/38 m.K3-2", "5510 m.Geçici 9"},
}


def test_the_required_citations_are_the_reviewed_list() -> None:
    found = {t.id: {r.ref for r in t.must_read if r.cite} for t in load_topics().values()}
    assert {k: v for k, v in found.items() if v} == CITED


@pytest.mark.parametrize("topic_id", sorted(EXPECTED))
def test_a_required_citation_is_a_readable_article_or_section_never_low_band(
    topic_id: str,
) -> None:
    for source in get_topic(topic_id).must_read:
        if not source.cite:
            continue
        key = manifest_key(source.ref)
        assert key is not None, f"{source.ref}: no single article or section"
        assert BANDS.get(key) in READABLE, f"{source.ref}: {BANDS.get(key, 'KB-de yok')}"


def test_cite_is_a_field_of_must_read_only() -> None:
    basis_cited = {
        "key": "olgu",
        "label": "Olgu",
        "question": {
            "text": "Olgu?",
            "why": "Gerekir.",
            "kind": "text",
            "basis": [{"ref": "4857 m.17", "category": "statute", "cite": True}],
        },
    }
    with pytest.raises(ValidationError):
        _topic(basis_cited)
    with pytest.raises(ValidationError):
        Topic.model_validate(
            {
                "id": "t",
                "title": "T",
                "description": "T.",
                "facts": [],
                "not_read": [{"ref": "5510 m.4", "reason": "low", "cite": True}],
            }
        )
    topic = Topic.model_validate(
        {
            "id": "t",
            "title": "T",
            "description": "T.",
            "facts": [],
            "must_read": [{"ref": "4857 m.17", "category": "statute", "cite": True}],
        }
    )
    assert topic.must_read[0].cite


# Task 26e: a required citation scoped to a branch (`cite_when`), alternatives (`cite_group`).


def _cite_topic(**source: Any) -> Topic:
    return Topic.model_validate(
        {
            "id": "t",
            "title": "T",
            "description": "T.",
            "facts": [BRANCH],
            "must_read": [{"ref": "4857 m.24", "category": "statute", "common": True, **source}],
        }
    )


def test_cite_when_and_cite_group_parse_on_a_cited_source() -> None:
    source = _cite_topic(cite=True, cite_when={"dal": ["a"]}, cite_group="g").must_read[0]

    assert (source.cite_when, source.cite_group) == ({"dal": ["a"]}, "g")
    assert _cite_topic(cite=True).must_read[0].cite_when is None
    # Within its when, or a common source (no when): accepted.
    branched = _cite_topic(
        cite=True, common=False, when={"dal": ["a", "unknown"]}, cite_when={"dal": ["a"]}
    )
    assert branched.must_read[0].cite_when == {"dal": ["a"]}


@pytest.mark.parametrize(
    "source",
    [
        {"cite_when": {"dal": ["a"]}},
        {"cite_group": "g"},
        {"cite": True, "cite_when": {"yok": ["a"]}},
        {"cite": True, "cite_when": {"dal": ["c"]}},
        {"cite": True, "cite_when": {"dal": []}},
        {"cite": True, "cite_when": {}},
        # Unknown never demands a citation: it is not listed.
        {"cite": True, "cite_when": {"dal": ["a", "unknown"]}},
        {"cite": True, "cite_group": ""},
        # A value the source's when leaves out could never demand a citation.
        {
            "cite": True,
            "common": False,
            "when": {"dal": ["a", "unknown"]},
            "cite_when": {"dal": ["b"]},
        },
    ],
)
def test_cite_when_and_cite_group_need_cite_and_a_valid_condition(source: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        _cite_topic(**source)


def test_kidem_ihbar_cites_m24_or_m25_in_the_ihbar_branch_only() -> None:
    by_ref = {r.ref: r for r in get_topic("kidem_ihbar").must_read}

    for ref in ("4857 m.24", "4857 m.25"):
        assert by_ref[ref].cite
        assert by_ref[ref].cite_when == {"soru_konusu": ["ihbar"]}
        assert by_ref[ref].cite_group == "fesih_hakli_neden"
    # Besides them only the date-conditioned retirement source (task 154b), outside the ihbar
    # branch.
    assert [r.ref for r in by_ref.values() if r.cite] == [
        "4857 m.24",
        "4857 m.25",
        "5510 m.Geçici 9",
    ]
    assert "ihbar" not in by_ref["5510 m.Geçici 9"].when["soru_konusu"]


STATUSES = [{"value": "a", "label": "4/a"}, {"value": "c", "label": "4/c"}]
SEVERAL = [{"value": "evet", "label": "Birden fazla"}, {"value": "hayir", "label": "Tek"}]


def _history(**override: Any) -> list[dict[str, Any]]:
    facts = {
        "first": {"key": "ilk", "label": "İlk", "status_role": "first_status", "options": STATUSES},
        "last": {"key": "son", "label": "Son", "status_role": "last_status", "options": STATUSES},
        "several": {
            "key": "coklu",
            "label": "Çoklu",
            "status_role": "several_statuses",
            "options": SEVERAL,
        },
    }
    facts.update(override)
    return [f for f in facts.values() if f is not None]


def test_the_insurance_history_is_held_whole() -> None:
    assert {f.status_role for f in _topic(*_history()).facts} == {
        "first_status",
        "last_status",
        "several_statuses",
    }
    with pytest.raises(ValidationError, match="held whole"):
        _topic(*_history(several=None))
    with pytest.raises(ValidationError, match="same options"):
        _topic(*_history(last={**_history()[1], "options": STATUSES[:1]}))
    with pytest.raises(ValidationError, match="evet and hayir"):
        _topic(*_history(several={**_history()[2], "options": STATUSES}))
    with pytest.raises(ValidationError, match="never asked"):
        first = {
            "key": "ilk",
            "label": "İlk",
            "status_role": "first_status",
            "critical": True,
            "question": {"text": "İlk?", "why": "Gerekir.", "kind": "choice", "options": STATUSES},
        }
        _topic(*_history(first=first))
    with pytest.raises(ValidationError, match="needs the first_date"):
        Topic.model_validate(
            {
                "id": "t",
                "title": "T",
                "description": "T.",
                "status_transition": "2008-10-01",
                "facts": _history(),
            }
        )


def _names_a_status(fact: Any) -> bool:
    """A fact whose options are insurance statuses ("4/1-a", "4/a")."""
    return any("4/" in o.label for o in fact.choices)


@pytest.mark.parametrize(
    "topic_id",
    sorted(
        t.id for t in load_topics().values() if t.domain == "sosyal_guvenlik" or t.id == GENERAL
    ),
)
def test_a_social_security_template_holds_the_insurance_history_as_separate_facts(
    topic_id: str,
) -> None:
    topic = get_topic(topic_id)
    statuses = [f for f in topic.facts if _names_a_status(f)]
    # A status is never one fact alone: each is a part of the history, and the history is whole
    # (the template's validator), so the first and the last status are apart.
    assert all(f.status_role in ("first_status", "last_status") for f in statuses)
    if statuses:
        assert topic.status_fact("several_statuses") is not None


def test_the_templates_that_name_a_status_are_the_old_age_and_the_general_one() -> None:
    held = {t.id for t in load_topics().values() if t.status_fact("last_status") is not None}
    assert held == {"olum_yaslilik_aylik", GENERAL}
    old_age = get_topic("olum_yaslilik_aylik")
    first_date = old_age.status_fact("first_date")
    assert first_date is not None and first_date.key == "ilk_sigortalilik_tarihi"
    assert old_age.status_transition == date(2008, 10, 1)
    # The facts of the history that are picked, never asked (no clarification question).
    roles: tuple[StatusRole, ...] = ("first_status", "several_statuses")
    for role in roles:
        for topic in (old_age, get_topic(GENERAL)):
            fact = topic.status_fact(role)
            assert fact is not None and fact.question is None and not fact.critical


def test_the_status_sources_are_read_unless_one_status_is_known() -> None:
    topic = get_topic("olum_yaslilik_aylik")
    deciding = {"5510 m.Geçici 2", "2018/38 m.K3-2", "2018/38 m.K3-2.3"}
    for source in topic.must_read:
        if source.ref in deciding:
            assert source.when["birden_fazla_hal"] == ["evet", "unknown"]


# Task 154b (#154): a must-read conditioned on a date the question gives; the fine template as a
# checklist of the report's date and time.

SCOPE_DATE: dict[str, Any] = {
    "key": "ilk_tarih",
    "label": "İlk tarih",
    "question": {"text": "Hangi tarih?", "why": "Gerekir.", "kind": "date"},
}
EVENT_DATE: dict[str, Any] = {
    "key": "olay",
    "label": "Olay",
    "question": {"text": "Olay tarihi?", "why": "Gerekir.", "kind": "date"},
}


def _dated(when_date: dict[str, Any], *facts: dict[str, Any], **topic: Any) -> Topic:
    return Topic.model_validate(
        {
            "id": "t",
            "title": "T",
            "description": "T.",
            "facts": list(facts) or [SCOPE_DATE],
            "must_read": [{"ref": "5510 m.28", "category": "statute", "when_date": when_date}],
            **topic,
        }
    )


@pytest.mark.parametrize("topic_id", sorted(EXPECTED))
def test_every_date_condition_of_the_templates_is_well_formed(topic_id: str) -> None:
    """Each one names a date fact of its template that is not the event date, with its bounds
    in order; the model validation enforces it, this states it over the real templates."""
    topic = get_topic(topic_id)
    for source in topic.must_read:
        if (condition := source.when_date) is None:
            continue
        fact = topic.fact(condition.fact)
        assert fact is not None and fact.question is not None, source.ref
        assert fact.question.kind == "date" and fact.key != topic.event_date_fact, source.ref
        assert condition.on_or_after is not None or condition.before is not None, source.ref
        if condition.on_or_after is not None and condition.before is not None:
            assert condition.on_or_after < condition.before, source.ref


def test_the_date_conditions_are_the_reviewed_list() -> None:
    found = {
        (t.id, r.ref, r.when_date.fact, r.when_date.on_or_after, r.when_date.before)
        for t in load_topics().values()
        for r in t.must_read
        if r.when_date is not None
    }
    transition = (date(1999, 9, 8), date(2008, 5, 1))
    assert found == {
        ("kidem_ihbar", "5510 m.Geçici 9", "ilk_sigortalilik_tarihi", *transition),
        ("olum_yaslilik_aylik", "5510 m.Geçici 9", "ilk_sigortalilik_tarihi", *transition),
    }


def test_the_date_condition_of_the_old_age_template_is_its_first_insurance_date() -> None:
    """A template that holds the insurance history reuses its first-date fact (task 26d)."""
    topic = get_topic("olum_yaslilik_aylik")
    first = topic.status_fact("first_date")
    assert first is not None
    assert {r.when_date.fact for r in topic.must_read if r.when_date} == {first.key}


def test_the_seniority_template_takes_the_first_insurance_date_from_the_question() -> None:
    """A scope date the intake fills; never asked (not critical)."""
    fact = get_topic("kidem_ihbar").fact("ilk_sigortalilik_tarihi")
    assert fact is not None and fact.question is not None
    assert (fact.question.kind, fact.critical) == ("date", False)


@pytest.mark.parametrize(
    ("when_date", "facts", "error"),
    [
        ({"fact": "ilk_tarih"}, [SCOPE_DATE], "on_or_after, before or both"),
        (
            {"fact": "ilk_tarih", "on_or_after": "2008-05-01", "before": "1999-09-08"},
            [SCOPE_DATE],
            "on_or_after is before before",
        ),
        ({"fact": "yok", "before": "2008-05-01"}, [SCOPE_DATE], "names no date fact yok"),
        ({"fact": "dal", "before": "2008-05-01"}, [BRANCH], "names no date fact dal"),
        ({"fact": "olay", "before": "2008-05-01"}, [EVENT_DATE], "names the event date"),
    ],
)
def test_a_date_condition_on_no_date_fact_or_with_bad_bounds_is_refused(
    when_date: dict[str, Any], facts: list[dict[str, Any]], error: str
) -> None:
    extra = {"event_date_fact": "olay"} if facts == [EVENT_DATE] else {}
    with pytest.raises(ValidationError, match=error):
        _dated(when_date, *facts, **extra)


def test_a_date_condition_with_one_bound_is_accepted() -> None:
    source = _dated({"fact": "ilk_tarih", "before": "2008-05-01"}).must_read[0]
    assert source.when_date is not None
    assert source.when_date.holds(date(2000, 1, 1))
    assert not source.when_date.holds(date(2008, 5, 1))
    assert not source.when_date.holds(None)


@pytest.mark.parametrize(
    ("message", "picked"),
    [
        # The report wording alone picks no hire-declaration branch (review of 154b): the
        # model reads it with the option labels.
        ("Bildirgeyi tutanaktan önce verdik, ceza ne olur", {}),
        ("İşe giriş bildirgesini tutanaktan önce verdik, ceza ne olur", {}),
        # A workplace declaration given before the report is no hire declaration.
        ("İşyeri bildirgesini tutanaktan önce verdik, ceza ne olur", {"fiil": "isyeri_bildirgesi"}),
        # A negated alias names no option.
        ("Bildirge tutanaktan önce değil, sonra verildi", {}),
        ("İşyeri bildirgesi değil, bordro geçersiz sayıldı", {"fiil": "bordro_gecersiz"}),
        ("Bordro geçersiz değildir, işyeri bildirgesi geç verildi", {"fiil": "isyeri_bildirgesi"}),
        ("Bordro geçersiz değil", {}),
    ],
)
def test_the_report_wording_picks_no_hire_declaration_branch_and_negation_picks_nothing(
    message: str, picked: dict[str, str]
) -> None:
    assert _picks("idari_para_cezasi", message) == picked


def test_the_own_motion_hire_declaration_branch_does_not_ask_the_own_motion_fact() -> None:
    """Its label already states own motion (review of 154b)."""
    fact = get_topic("idari_para_cezasi").fact("kendiliginden")
    assert fact is not None
    assert "ise_giris_gec" not in fact.asked_when["fiil"]


def test_the_fine_template_options_name_the_report_s_date_and_time() -> None:
    """The decisive fact of the two hire-declaration branches is in the options the intake
    reads (task 154b): before the report's date and time, or at or after it."""
    topic = get_topic("idari_para_cezasi")
    for key, values in (
        ("fiil", ("ise_giris_gec", "ise_giris_tespit")),
        ("kendiliginden", ("kendiliginden", "tespit")),
    ):
        fact = topic.fact(key)
        assert fact is not None
        labels = {o.value: o.label for o in fact.choices}
        assert all("tutanağın tarih ve saat" in labels[v] for v in values), key
    branch = {"fiil": ["ise_giris_gec", "ise_giris_tespit"]}
    cited = {r.ref: r for r in topic.must_read if r.ref in ("2020/8 m.8.2.1", "2020/8 m.8.2.2")}
    assert {r.when.get("fiil") == branch["fiil"] for r in cited.values()} == {True}
    assert {(r.cite, r.cite_group) for r in cited.values()} == {(True, "tutanak_ani")}
