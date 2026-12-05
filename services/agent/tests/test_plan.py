"""The plan: what the topic requires to be read, and how a free search is asked (task 25c): the
queries in their order, the branch of the template, the field's statutes first (task 26c)."""

from datetime import date

import pytest
from agent_fakes import hit

from agent.kb import KbHit
from agent.plan import make_plan, statute_first
from agent.topics import Topic, get_topic
from hukuk_models.chat import CaseFacts, Fact, QuestionType
from hukuk_models.law_domain import LawDomain

TODAY = date(2026, 11, 29)
EMPTY = CaseFacts(title="Soru", facts=[])


@pytest.mark.parametrize(
    ("topic", "question_type", "question_domain", "decisions", "domain"),
    [
        # A labour template's decisions are searched in labour law (task 26b: every template
        # names its field); a bilgi question reads one decision, as a rule question did.
        ("ise_iade", "olay", None, 2, "is_hukuku"),
        ("ise_iade", "bilgi", None, 1, "is_hukuku"),
        ("olum_yaslilik_aylik", "olay", None, 1, "sosyal_guvenlik"),
        ("sgk_bildirim_prim", "bilgi", None, 1, "sosyal_guvenlik"),
        # A mixed field limits no decision search.
        ("ucret_turu", "olay", None, 2, None),
        # The general template takes the question's field.
        ("genel", "olay", "sosyal_guvenlik", 1, "sosyal_guvenlik"),
        ("genel", "olay", "is_hukuku", 2, "is_hukuku"),
        ("genel", "olay", None, 2, None),
    ],
)
def test_the_decision_quota_is_one_for_a_bilgi_question_and_a_social_security_question(
    topic: str,
    question_type: QuestionType,
    question_domain: LawDomain | None,
    decisions: int,
    domain: str | None,
) -> None:
    plan = make_plan(
        get_topic(topic),
        "soru",
        EMPTY,
        TODAY,
        question_type=question_type,
        domain=question_domain,
    )

    # Task 27c: each document type its own quota; only the decisions narrow. Task 27e: one law
    # added after the core list, three of a law the question names.
    assert plan.quotas == {
        "statute": 3,
        "statute_related": 1,
        "statute_named": 3,
        "regulation": 2,
        "admin_act": 3,
        "general_letter": 1,
        "decision": decisions,
    }
    assert plan.domain == domain


def test_the_death_and_old_age_template_reads_5510_m28() -> None:
    plan = make_plan(get_topic("olum_yaslilik_aylik"), "soru", EMPTY, TODAY)

    assert "5510 m.28" in [r.ref for r in plan.must_read]


def _facts(topic_id: str, **options: str) -> CaseFacts:
    """The facts of the template with the branch facts in `options` known as that option."""
    topic = get_topic(topic_id)
    facts = []
    for tf in topic.facts:
        option = next((o for o in tf.choices if o.value == options.get(tf.key)), None)
        facts.append(
            Fact(key=tf.key, label=tf.label, value=option.label, status="known")
            if option
            else Fact(key=tf.key, label=tf.label, status="unknown")
        )
    return CaseFacts(title="Soru", facts=facts)


def test_the_queries_are_the_question_then_the_model_s_then_the_template_s_each_once() -> None:
    topic = get_topic("ise_iade")
    template = [q.text for q in topic.queries]

    plan = make_plan(
        topic,
        "İşe iade davası açabilir miyim?",
        EMPTY,
        TODAY,
        search_queries=[
            "iş güvencesi kapsamı otuz işçi altı aylık kıdem",
            # The question again, in another case and spacing: no extra search.
            "İŞE İADE  davası açabilir miyim?",
            # A template query: searched once, as the model's.
            f"  {template[0]} ",
        ],
    )

    assert plan.queries == [
        "İşe iade davası açabilir miyim?",
        "iş güvencesi kapsamı otuz işçi altı aylık kıdem",
        f"  {template[0]} ",
        *template[1:],
    ]
    assert plan.model_queries == [
        "iş güvencesi kapsamı otuz işçi altı aylık kıdem",
        f"  {template[0]} ",
    ]


def test_without_model_queries_the_plan_searches_as_before() -> None:
    topic = get_topic("ise_iade")
    plan = make_plan(topic, "soru", EMPTY, TODAY)
    assert plan.queries == ["soru", *(q.text for q in topic.queries)]
    assert plan.model_queries == []


def test_the_template_queries_and_sources_of_another_branch_are_not_searched_or_read() -> None:
    topic = get_topic("kidem_ihbar")

    ihbar = make_plan(topic, "soru", _facts("kidem_ihbar", soru_konusu="ihbar"), TODAY)
    unknown = make_plan(topic, "soru", _facts("kidem_ihbar"), TODAY)

    assert [r.ref for r in ihbar.must_read] == ["4857 m.17", "4857 m.24", "4857 m.25"]
    assert ihbar.queries == [
        "soru",
        "bildirim süresine ilişkin ücret tutarında tazminat bildirim şartına uymayan taraf",
    ]
    # Nothing known of the branch: every branch is read and searched, as before task 26c; a
    # source read on a date the question gives (task 154b) is not, with no date.
    assert {r.ref for r in unknown.must_read} == {
        r.ref for r in topic.must_read if r.when_date is None
    }
    assert unknown.queries == ["soru", *(q.text for q in topic.queries)]


def test_the_seniority_branch_reads_the_just_cause_articles_and_the_retirement_chain() -> None:
    topic = get_topic("kidem_ihbar")
    kidem = make_plan(topic, "soru", _facts("kidem_ihbar", soru_konusu="kidem_hakki"), TODAY)
    dismissed = make_plan(
        topic,
        "soru",
        _facts("kidem_ihbar", soru_konusu="kidem_hakki", fesih_nedeni="isveren"),
        TODAY,
    )

    assert {"1475 m.14", "4857 m.24", "4857 m.25", "5510 m.28", "5510 m.104"} <= {
        r.ref for r in kidem.must_read
    }
    assert "4857 m.17" not in {r.ref for r in kidem.must_read}
    # Terminated by the employer: no retirement chain, no military service source.
    assert {r.ref for r in dismissed.must_read} == {"1475 m.14", "4857 m.24", "4857 m.25"}


def test_the_old_age_branch_reads_the_status_sources_and_no_death_source() -> None:
    topic = get_topic("olum_yaslilik_aylik")
    plan = make_plan(
        topic, "soru", _facts("olum_yaslilik_aylik", talep_turu="yaslilik_ayligi"), TODAY
    )
    refs = {r.ref for r in plan.must_read}

    assert {"5510 m.Geçici 2", "2018/38 m.K3-2", "2018/38 m.K3-2.3", "5510 m.28"} <= refs
    death = {"5510 m.32", "5510 m.34", "5510 m.36", "2018/38 m.K4-B6-1.2"}
    assert refs & death == set()
    assert not any("ölüm" in q or "ana ve baba" in q for q in plan.queries)

    widow = make_plan(topic, "soru", _facts("olum_yaslilik_aylik", talep_turu="olum_ayligi"), TODAY)
    assert death - {"2018/38 m.K4-B6-1.2"} <= {r.ref for r in widow.must_read}
    assert "2018/38 m.K3-2" not in {r.ref for r in widow.must_read}


def test_a_plain_string_query_is_still_valid_and_searched_in_every_branch() -> None:
    topic = Topic.model_validate(
        {
            "id": "t",
            "title": "T",
            "description": "T.",
            "facts": [],
            "queries": ["düz sorgu", {"text": "nesne sorgu"}],
        }
    )
    assert make_plan(topic, "soru", EMPTY, TODAY).queries == ["soru", "düz sorgu", "nesne sorgu"]


@pytest.mark.parametrize(
    ("topic", "statutes"),
    [("ise_iade", 6), ("olum_yaslilik_aylik", 6), ("ucret_turu", 3), ("genel", 3)],
)
def test_a_field_asks_the_search_for_twice_the_statutes_it_reads(topic: str, statutes: int) -> None:
    plan = make_plan(get_topic(topic), "soru", EMPTY, TODAY)
    assert plan.quotas["statute"] == 3
    assert plan.search_quotas()["statute"] == statutes
    assert plan.search_quotas()["admin_act"] == plan.quotas["admin_act"]
    # Task 27c: only the statutes double; the other types keep their own quota.
    for category in ("regulation", "general_letter", "decision"):
        assert plan.search_quotas()[category] == plan.quotas[category]


def _statutes(*refs: str) -> list[KbHit]:
    return [hit(f"s:{r}", r, r, "metin") for r in refs]


def test_the_statutes_of_the_question_s_field_are_read_first_and_the_others_fill() -> None:
    hits = [
        *_statutes("5510 m.80", "6098 m.1", "4857 m.17", "5510 m.102", "1475 m.14", "4857 m.25"),
        hit("a:1", "2020/8 m.3.1", "2020/8 m.3.1", "metin", category="admin_act"),
    ]

    labour = statute_first(hits, "is_hukuku", 3)
    social = statute_first(hits, "sosyal_guvenlik", 3)
    none = statute_first(hits, None, 3)

    assert [h.ref for h in labour] == ["4857 m.17", "1475 m.14", "4857 m.25", "2020/8 m.3.1"]
    # Two of its own laws, then the best of the rest (a law the mapping has not is "other").
    assert [h.ref for h in social] == ["5510 m.80", "5510 m.102", "6098 m.1", "2020/8 m.3.1"]
    assert [h.ref for h in none] == ["5510 m.80", "6098 m.1", "4857 m.17", "2020/8 m.3.1"]


def test_a_statute_already_read_costs_nothing_of_the_read_quota() -> None:
    hits = _statutes("4857 m.17", "4857 m.18", "4857 m.19", "4857 m.20")

    kept = statute_first(hits, "is_hukuku", 2, have={"s:4857 m.17"})

    assert [h.ref for h in kept] == ["4857 m.17", "4857 m.18", "4857 m.19"]


# Task 26d: the required citations of the plan, in the branch the facts are known to be in.


def _fine(fiil: str | None) -> CaseFacts:
    topic = get_topic("idari_para_cezasi")
    fact = topic.fact("fiil")
    assert fact is not None
    label = next((o.label for o in fact.choices if o.value == fiil), None)
    return CaseFacts(
        title="Ceza",
        facts=[
            Fact(key="fiil", label=fact.label, value=label, status="known" if label else "unknown")
        ],
    )


def test_a_required_citation_is_demanded_in_its_known_branch_only() -> None:
    topic = get_topic("idari_para_cezasi")

    known = make_plan(topic, "İşyeri bildirgesi cezası", _fine("isyeri_bildirgesi"), TODAY)
    unknown = make_plan(topic, "İndirim şartları", _fine(None), TODAY)
    other = make_plan(topic, "Bordro cezası", _fine("bordro_gecersiz"), TODAY)

    assert [r.ref for r in known.must_cite] == ["5510 m.102", "5510 m.11"]
    # The branch is unknown: m.11 is read (its `when` lists unknown) but not demanded.
    assert "5510 m.11" in [r.ref for r in unknown.must_read]
    assert [r.ref for r in unknown.must_cite] == ["5510 m.102"]
    # Out of its branch: neither read nor demanded.
    assert "5510 m.11" not in [r.ref for r in other.must_read]
    assert [r.ref for r in other.must_cite] == ["5510 m.102"]


def _subject(value: str | None) -> CaseFacts:
    topic = get_topic("kidem_ihbar")
    fact = topic.fact("soru_konusu")
    assert fact is not None
    label = next((o.label for o in fact.choices if o.value == value), None)
    status = "known" if label else "unknown"
    return CaseFacts(
        title="Kıdem", facts=[Fact(key="soru_konusu", label=fact.label, value=label, status=status)]
    )


def test_a_branch_scoped_citation_is_demanded_in_the_known_cite_when_branch_only() -> None:
    topic = get_topic("kidem_ihbar")

    ihbar = make_plan(topic, "İhbar tazminatı", _subject("ihbar"), TODAY)
    kidem = make_plan(topic, "Kıdem tazminatı", _subject("kidem_hakki"), TODAY)
    unknown = make_plan(topic, "Tazminat", _subject(None), TODAY)

    assert [(r.ref, r.group) for r in ihbar.must_cite] == [
        ("4857 m.24", "fesih_hakli_neden"),
        ("4857 m.25", "fesih_hakli_neden"),
    ]
    # Read in the kıdem branch and while the branch is unknown, but not demanded there (task 26e).
    for plan in (kidem, unknown):
        assert {"4857 m.24", "4857 m.25"} <= {r.ref for r in plan.must_read}
        assert plan.must_cite == []


def test_a_template_without_required_citations_demands_none() -> None:
    assert make_plan(get_topic("ise_iade"), "İşe iade", EMPTY, TODAY).must_cite == []


# Task 27e: the laws added after the core list and the laws the question names.


@pytest.mark.parametrize(
    ("question", "laws"),
    [
        ("Türk Borçlar Kanunu m.438 ve 4857 sayılı İş Kanunu m.17 ihbar", ["6098"]),
        ("Sosyal Sigortalar ve Genel Sağlık Sigortası Kanunu m.28 yaşlılık", []),
        ("506 sayılı Sosyal Sigortalar Kanunu ve Deniz İş Kanunu", ["506", "854"]),
        # The number before the name wins (review of 27e): 5510 is core, no 506 list.
        ("5510 sayılı Sosyal Sigortalar Kanunu m.28", []),
        ("818 sayılı Borçlar Kanunu m.332", ["818"]),
        ("İşten çıkarıldım, tazminat alabilir miyim?", []),
    ],
)
def test_the_plan_names_the_laws_of_the_question_that_are_not_core(
    question: str, laws: list[str]
) -> None:
    plan = make_plan(get_topic("genel"), question, EMPTY, TODAY)

    assert plan.laws == laws
    # Only the core statutes double with a field: a later or a named law keeps its quota.
    doubled = make_plan(get_topic("ise_iade"), question, EMPTY, TODAY).search_quotas()
    assert (doubled["statute"], doubled["statute_related"], doubled["statute_named"]) == (6, 1, 3)


def _grouped(group: str, *refs: str) -> list[KbHit]:
    return [h.model_copy(update={"group": group}) for h in _statutes(*refs)]


def test_each_statute_list_is_cut_to_its_own_quota_after_the_core_ones() -> None:
    hits = [
        *_grouped("statute", "5510 m.80", "4857 m.17", "4857 m.18", "4857 m.25"),
        *_grouped("statute:6098", "6098 m.438", "6098 m.439", "6098 m.440", "6098 m.441"),
        *_grouped("statute_related", "4447 m.48", "6331 m.4"),
        hit("a:1", "2020/8 m.3.1", "2020/8 m.3.1", "metin", category="admin_act"),
    ]

    kept = statute_first(hits, "is_hukuku", 3, have={"s:6331 m.4"}, related=1, named=3)

    assert [h.ref for h in kept] == [
        "4857 m.17",
        "4857 m.18",
        "4857 m.25",
        "6098 m.438",
        "6098 m.439",
        "6098 m.440",
        # One new later-law article; one already read costs nothing.
        "4447 m.48",
        "6331 m.4",
        "2020/8 m.3.1",
    ]


def test_at_most_three_named_laws_are_searched_apart() -> None:
    question = "Borçlar Kanunu, İşsizlik Sigortası Kanunu, Deniz İş Kanunu, Basın İş Kanunu"
    plan = make_plan(get_topic("genel"), question, EMPTY, TODAY)

    assert plan.laws == ["6098", "4447", "854"]
    assert plan.laws_ignored == ["5953"]


LIVE_2005_QUESTION = (
    "2005 yılında iş kazası geçiren bir sigortalıya o tarihte geçici iş göremezlik ödeneği hangi "
    "kanuna göre ve kazadan sonraki kaçıncı günden itibaren ödenirdi?"
)


@pytest.mark.parametrize(
    ("question", "laws", "by_date"),
    [
        # Task 27e2 (live, 03.12): a year before 506's repeal (1.10.2008) brings it in.
        (LIVE_2005_QUESTION, ["506"], ["506"]),
        ("12.03.2005 tarihinde işe girdim, prim gün sayım nedir?", ["506"], ["506"]),
        ("1999-2005 arası çalıştığım süreler", ["506"], ["506"]),
        # After the repeal, or no date: nothing.
        ("2010 yılında iş kazası geçirdim, ödenek ne zaman başlar?", [], []),
        ("01.10.2008 tarihinde iş kazası", [], []),
        ("İş kazasında geçici iş göremezlik ödeneği", [], []),
        # Named and dated: once, as named.
        ("506 sayılı Kanun döneminde, 2005 yılında iş kazası", ["506"], []),
        # Named laws come first; the dated one is within MAX_NAMED_LAWS behind them.
        ("2005'te Borçlar Kanunu ve Deniz İş Kanunu", ["6098", "854", "506"], ["506"]),
    ],
)
def test_a_date_the_question_writes_before_a_repeal_brings_the_repealed_law_in(
    question: str, laws: list[str], by_date: list[str]
) -> None:
    plan = make_plan(get_topic("genel"), question, EMPTY, TODAY)

    assert (plan.laws, plan.laws_by_date) == (laws, by_date)
    # The plan's date is not touched: no event date, today (assumed).
    assert (plan.as_of, plan.as_of_assumed) == (TODAY, True)


def test_a_repealed_law_brought_in_by_date_over_the_limit_is_traced_as_ignored() -> None:
    question = "2005 yılında Borçlar Kanunu, Deniz İş Kanunu ve Basın İş Kanunu"
    plan = make_plan(get_topic("genel"), question, EMPTY, TODAY)

    assert plan.laws == ["6098", "854", "5953"]
    assert (plan.laws_ignored, plan.laws_by_date) == (["506"], ["506"])


def test_with_an_event_date_the_question_s_dates_add_no_law() -> None:
    """The intake's event date is the existing path (task 27e): `as_of` brings 506 in."""
    facts = EMPTY.model_copy(update={"event_date": date(2005, 3, 1)})
    plan = make_plan(get_topic("genel"), LIVE_2005_QUESTION, facts, TODAY)

    assert (plan.laws, plan.laws_by_date) == ([], [])
    assert (plan.as_of, plan.as_of_assumed) == (date(2005, 3, 1), False)


# Task 154b (#154): sources the question brings in.


def _with_date(facts: CaseFacts, key: str, value: str | None) -> CaseFacts:
    """`facts` with the date fact `key` known as `value` (None: unknown)."""
    return facts.model_copy(
        update={
            "facts": [
                f.model_copy(update={"value": value, "status": "known" if value else "unknown"})
                if f.key == key
                else f
                for f in facts.facts
            ]
        }
    )


RETIREMENT = _facts("kidem_ihbar", soru_konusu="kidem_hakki", fesih_nedeni="isci_emeklilik")
OLD_AGE = _facts("olum_yaslilik_aylik", talep_turu="yaslilik_ayligi")


@pytest.mark.parametrize(
    ("topic_id", "facts", "day", "read"),
    [
        # The range is [8.9.1999, 30.4.2008], both days included (5510 Geçici m.9).
        ("kidem_ihbar", RETIREMENT, "03.04.2006", True),
        ("kidem_ihbar", RETIREMENT, "08.09.1999", True),
        ("kidem_ihbar", RETIREMENT, "30.04.2008", True),
        ("kidem_ihbar", RETIREMENT, "07.09.1999", False),
        ("kidem_ihbar", RETIREMENT, "01.05.2008", False),
        # An unknown date never holds: the source is neither read nor unread.
        ("kidem_ihbar", RETIREMENT, None, False),
        ("olum_yaslilik_aylik", OLD_AGE, "2006-04-03", True),
        ("olum_yaslilik_aylik", OLD_AGE, "2016-01-01", False),
        ("olum_yaslilik_aylik", OLD_AGE, None, False),
    ],
)
def test_a_date_conditioned_source_is_read_and_cited_only_with_its_date_in_range(
    topic_id: str, facts: CaseFacts, day: str | None, read: bool
) -> None:
    plan = make_plan(
        get_topic(topic_id), "soru", _with_date(facts, "ilk_sigortalilik_tarihi", day), TODAY
    )

    assert ("5510 m.Geçici 9" in [r.ref for r in plan.must_read]) == read
    assert ("5510 m.Geçici 9" in [r.ref for r in plan.must_cite]) == read


def test_a_date_conditioned_source_keeps_its_branch() -> None:
    """In range, but out of the branch (the employer terminated): not read."""
    dismissed = _facts("kidem_ihbar", soru_konusu="kidem_hakki", fesih_nedeni="isveren")
    plan = make_plan(
        get_topic("kidem_ihbar"),
        "soru",
        _with_date(dismissed, "ilk_sigortalilik_tarihi", "03.04.2006"),
        TODAY,
    )

    assert "5510 m.Geçici 9" not in [r.ref for r in plan.must_read]


def test_the_provisions_the_model_names_are_planned_apart_from_the_must_read() -> None:
    """Not required (never in `must_read` or `must_cite`), each once, a statute as its article;
    one the template or the question already requires is not named again."""
    from agent.topics import SourceRef

    named = [
        SourceRef(ref="5510 m.102/2", category="statute"),
        SourceRef(ref="5510 m.Geçici 112", category="statute"),
        SourceRef(ref="5510 m.Geçici 112", category="statute"),
        SourceRef(ref="2026/8 m.3.3", category="admin_act"),
        SourceRef(ref="4857 m.63", category="statute"),
    ]
    plan = make_plan(
        get_topic("idari_para_cezasi"),
        "4857 sayılı Kanunun 63. maddesi",
        EMPTY,
        TODAY,
        provisions=named,
    )

    assert [(r.ref, r.category) for r in plan.model_named] == [
        ("5510 m.Geçici 112", "statute"),
        ("2026/8 m.3.3", "admin_act"),
    ]
    assert "5510 m.Geçici 112" not in [r.ref for r in plan.must_read]
    assert "5510 m.Geçici 112" not in [r.ref for r in plan.must_cite]
