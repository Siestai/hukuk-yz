"""The question's type and field (`agent.classify`, task 26b): the code signals, the order of the
layers, the facts of earlier turns, the field, and the offline acceptance of the code layer on the
labelled set `eval/question_types.yaml`."""

from datetime import date

import pytest

from agent.classify import (
    Aspects,
    Classified,
    CodeSignal,
    asked_aspects,
    asks_of_its_own,
    asks_when_ahead,
    classify,
    code_aspects,
    code_signal,
    gives_facts_only,
    personal_facts,
    statute_numbers,
    weak_aspects,
)
from agent.eval_types import DEFAULT_FILE, code_layer, evaluate, load_questions
from agent.llm_schemas import ThreadRelation
from agent.topics import get_topic
from hukuk_models.chat import AskedAspect, CaseFacts, Fact, QuestionType
from hukuk_models.law_domain import LawDomain

IB001 = (
    "1.2.2008 tarihinde ssk lı olarak işr başladım. Sonrasında 23.07.2013 tarihinde 4c li olarak "
    "işe başladım ve hala 4c devam ediyorum. 4a günüm 250. Emeklilik şartlarım nedir"
)


@pytest.mark.parametrize(
    ("question", "signal"),
    [
        ("İşverenim beni 15.03.2026'da çıkardı, kıdem alır mıyım?", "first_person_question"),
        ("İşyerimi 3 Mart 2026'da açtım", "first_person_past"),
        (
            "3 yıl çalışan işçiyi bildirimsiz çıkardım, ihbar tazminatı ne kadar",
            "first_person_past",
        ),
        ("İstifa ettim ama haber vermedim. İhbar ödenir mi?", "first_person_past"),
        ("4 yıldır çalıştığım işyerinden ayrılırsam ne olur?", "first_person_participle"),
        ("Kısmi emekli olabilir miyim?", "first_person_question"),
        ("İşe giriş bildirgelerini en geç hangi gün vermeliyim?", "first_person_need"),
        ("Çalışan gelmedi, ne yapmam lazım?", "first_person_need"),
        ("Mart 2025'te 12 işçimizin kazancı eksik bildirilmiş. Ceza nedir?", "own_number"),
    ],
)
def test_a_case_signal_makes_the_question_a_case(question: str, signal: str) -> None:
    found = code_signal(question)

    assert found.question_type == "olay"
    assert signal in found.signals


@pytest.mark.parametrize(
    "question",
    [
        "Kıdem tazminatına hak kazanma koşulları nelerdir",
        "İhbar tazminatına nasıl hak kazanılır",
        "İşyeri bildirgesi cezası ne kadar",
        "Bu cezanın dayanağı hangi madde",
        "4857 kanunda ihbar süresi nedir",
        "Kıdem tazminatı nedir",
        "İstifa eden işçi kıdem tazminatı alabilir mi?",
        "4/b sigortalısı kısmi emeklilik için kaç yaşında olmalı?",
        "1999 öncesi işe girenlerin yaş dışındaki emeklilik şartları nelerdir?",
    ],
)
def test_a_generic_interrogative_with_no_personal_trace_is_a_rule_question(question: str) -> None:
    """Scope words (a status, an entry-year class, a right's name) make no case."""
    assert code_signal(question) == (("bilgi", ("interrogative",)))


@pytest.mark.parametrize(
    ("question", "trace"),
    [
        # A supposition keeps its first-person story from deciding either way.
        ("Diyelim ki 30 gün içinde verdim ama 15 gün içinde ödemedim. İndirim var mı?", "supposed"),
        ("İşveren prime esas kazancı eksik bildirmiş. Ceza nasıl hesaplanır?", "narrative"),
        ("İşçiler greve gitti. Sendika neler yapabilir?", "narrative"),
        ("Denetmen bordro alıyor. Ceza uygulanabilir mi?", "narrative"),
        ("5 ay kıdemli işçi işe iade davası açabilir mi", "number_unit"),
        # A spelled numeral is a number too.
        ("Beş yıldır çalışan işçi kıdem tazminatı alır mı?", "number_unit"),
        # A singular possessive after a number is a trace: nouns end so too.
        ("4/a'da 250 günüm var, ne zaman emekli olurum?", "own_number"),
        ("5 dönem prim ödenmesi şartı nedir?", "own_number"),
        ("Son 2 durumda ne olur?", "own_number"),
        ("Bu durumda denetmen ceza uygulayabilir mi", "deixis"),
        ("Bir çıkarım yapmanı istiyorum. Hangi yaptırım uygulanır?", "first_person"),
        ("Aylık kazancım azaltılmak istenirse nasıl değerlendirilir?", "first_person"),
        ("İşyeri bildirgemizi geç verirsek ne olur?", "first_person"),
    ],
)
def test_a_personal_trace_keeps_code_from_calling_a_question_a_rule_question(
    question: str, trace: str
) -> None:
    found = code_signal(question)

    assert found.question_type is None
    assert trace in found.signals


@pytest.mark.parametrize(
    "question",
    [
        # Task 154a (#154): the date is the scope of the rule (a date from which a rule
        # applies), not the day of the user's case. (The day a general subject began is decided
        # by code since task 154d: see below.)
        "01.01.2026 tarihinden sonra işe giriş bildirgesini süresinde vermeyen işverene hangi "
        "idari para cezası uygulanır?",
        # A date alone, with nothing else of a case.
        "Olay tarihi 01.12.2026",
        "15 Mart 2026 itibarıyla asgari ücret desteği nedir?",
    ],
)
def test_a_date_alone_decides_nothing(question: str) -> None:
    """A full date is a personal trace: it keeps code from calling the question a rule question
    and leaves the type to the model's analysis; it never makes a case by itself."""
    found = code_signal(question)

    assert found.question_type is None
    assert "date" in found.signals


TODAY = date(2026, 12, 5)


@pytest.mark.parametrize(
    "question",
    [
        # The IB-009 / QF-001 / QF-011 shape (task 154d), in other words.
        "5.6.2005 tarihinde işe başlayan kişi yaşlılık aylığı nedeniyle kıdem tazminatını hangi "
        "koşullarla alır",
        "2.3.2007'de işe giren biri emeklilik sebebiyle nasıl kıdem tazminatı alır?",
        "2.3.2007 da ilk kez sigortalı olan bir işçi hangi şartlarla emekli olur?",
        "1.1.2010 tarihinde 4/c'ye geçen memur hangi hükümlere tabidir?",
    ],
)
def test_a_rule_question_whose_only_date_is_a_general_subject_s_beginning_is_bilgi(
    question: str,
) -> None:
    """Task 154d: the day a general subject began ("işe başlayan kişi") is the scope of the
    rule: code decides bilgi, also right after a rule turn whose context made the model say
    otherwise."""
    assert code_signal(question, TODAY) == CodeSignal("bilgi", ("interrogative", "scope_date"))
    kind = classify(
        question,
        model_type="olay",
        model_domain=None,
        topic=get_topic("kidem_ihbar"),
        earlier=CaseFacts(title="t", facts=[]),
        earlier_topic=get_topic("kidem_ihbar"),
        earlier_type="bilgi",
        general=False,
        relation="yeni",
        today=TODAY,
    )
    assert (kind.question_type, kind.decided_by) == ("bilgi", "code_rule")


@pytest.mark.parametrize(
    "question",
    [
        # Someone of one's own, a second date that is an event, the participle of an event, no
        # interrogative: the model decides.
        "2.3.2007'de işe giren babam ne zaman emekli olur?",
        "2.3.2007'de işe giren oğlumun emeklilik şartları nelerdir",
        "2.3.2007'de işe giren kişi 15.11.2026'da işten ayrılırsa kıdem alır mı",
        "15.11.2026'da işten çıkarılan işçi ihbar tazminatına hak kazanır mı",
        "2.3.2007'de işe giren kişi yaşlılık aylığı nedeniyle kıdem tazminatı alır.",
        # 154d review (a): a possessive or a person noun before the date, low vowel or not.
        "Babam 1.2.2006'da işe başlayan bir işçi, ne zaman emekli olabilir?",
        "Annem 1.2.2006'da işe başlayan bir işçi, ne zaman emekli olabilir?",
        "Eşim 2.3.2007'de işe giren bir sigortalı, hangi şartlarla emekli olur?",
        "Ablamın durumu: 2.3.2007'de işe giren bir işçi hangi şartlarla emekli olur?",
        "Kardeşi 2.3.2007'de işe giren biri nasıl emekli olur?",
        # A noun before the date.
        "Emeklilikte 2.3.2007'de işe giren bir işçi hangi şartlara tabidir?",
        # 154d review (b): "geçiren" is an accident, not a transition; "geçen" only after a status.
        "1.1.2026'da kaza geçiren bir kişi ne zaman başvurabilir?",
        "1.1.2016'da kaza geçiren bir kişi ne zaman başvurabilir?",
        "1.1.2016'da emekliliğe geçen bir kişi hangi haklara sahiptir?",
        # 154d review (c): a recent date (within two years of today), or a time limit named.
        "5.10.2026'da işe giren bir işçi deneme süresinde mi?",
        "5.10.2026'da işe giren bir işçi hangi haklara sahiptir?",
        "10.12.2024'te işe giren bir işçi hangi haklara sahiptir?",
        "5.10.2015'te işe giren bir işçi deneme süresinde mi?",
        "5.10.2015'te işe giren bir işçinin ihbar süresi nedir?",
        "5.10.2015'te işe giren bir işçi 30 gün içinde hangi belgeyi verir?",
    ],
)
def test_a_beginning_date_of_one_s_own_or_next_to_an_event_decides_nothing(question: str) -> None:
    assert code_signal(question, TODAY).question_type is None


def test_a_date_older_than_two_years_is_a_scope_date_again() -> None:
    """The age of a scope date counts from `today`: two years and a day ago it may be a scope."""
    question = "4.12.2024'te işe giren bir işçi hangi haklara sahiptir?"
    assert code_signal(question, TODAY).question_type == "bilgi"
    assert code_signal(question, date(2026, 12, 1)).question_type is None


@pytest.mark.parametrize(
    ("question", "ahead"),
    [
        (
            "2.3.2006'da işe girdim, şu an 5800 prim günüm var. Kıdem tazminatımı alıp yaşlılık "
            "aylığı için işten en erken hangi tarihte çıkabilirim?",
            True,
        ),
        ("Hangi tarihte emekli olabilirim?", True),
        ("En geç ne zaman başvurabilir?", True),
        ("Sigortalı olduğum 2.3.2006'dan beri çalışıyorum, ne zaman emekli olabilirim?", False),
        # No "when", or no potential mood after it: the time of the event is not what is asked.
        ("İşverenim beni çıkardı, kıdem tazminatı alabilir miyim?", False),
        ("Kıdem tazminatı ne zaman ödenir?", False),
        ("Kıdem alabilir miyim, ne zaman ödenir?", False),
    ],
)
def test_a_question_asks_when_its_event_can_happen(question: str, ahead: bool) -> None:
    """Task 154d: the date of such an event lies ahead and is what is asked."""
    assert asks_when_ahead(question) is ahead


@pytest.mark.parametrize(
    "question",
    [
        # 154d review: a time limit that runs from a past event; that event's date is needed.
        "İşten çıkarıldım, en geç ne zaman işe iade davası açabilirim?",
        "İşçim 3 gün devamsızlık yaptı, en geç ne zaman fesih yapabilirim?",
        "İşyerinde kaza geçirdim, en geç ne zaman bildirebilirim?",
        "Dün işten çıkarıldım en geç ne zaman dava açabilirim?",
        "İşçi iki gün önce işe gelmedi, ne zaman fesih yapabilirim?",
        "İşveren ücretimi ödememiş, en geç ne zaman haklı fesih yapabilirim?",
        "Çıkardığım işçi en geç ne zaman dava açabilir?",
        "Geçen hafta grev başladı, en geç ne zaman lokavt kararı alınabilir?",
        "10.11.2026 tarihli fesih bildirimine karşı en geç ne zaman dava açabilirim?",
    ],
)
def test_a_deadline_after_a_past_event_keeps_that_event_s_date(question: str) -> None:
    assert asks_when_ahead(question) is False


def test_a_date_with_a_first_person_story_is_still_a_case() -> None:
    found = code_signal("3 yıl çalışan işçiyi 10.10.2026'da bildirimsiz çıkardım")

    assert found.question_type == "olay"
    assert "first_person_past" in found.signals and "date" not in found.signals


def test_a_question_with_no_signal_is_left_to_the_model() -> None:
    assert code_signal("Emekliliği hesaplar mısın") == (None, ())


def _facts(*given: Fact, event: str | None = None) -> CaseFacts:
    from datetime import date

    return CaseFacts(
        title="t", facts=list(given), event_date=date.fromisoformat(event) if event else None
    )


def _run(
    question: str,
    model: QuestionType = "bilgi",
    topic: str = "kidem_ihbar",
    earlier: CaseFacts | None = None,
    model_domain: LawDomain | None = None,
    earlier_type: QuestionType | None = None,
    relation: ThreadRelation | None = None,
) -> Classified:
    template = get_topic(topic)
    return classify(
        question,
        model_type=model,
        model_domain=model_domain,
        topic=template,
        earlier=earlier,
        earlier_topic=template if earlier is not None else None,
        earlier_type=earlier_type,
        general=template.id == "genel",
        relation=relation,
    )


def test_code_decides_before_the_model_and_says_which_layer_decided() -> None:
    assert _run(IB001, model="bilgi", topic="olum_yaslilik_aylik") == (
        "olay",
        "sosyal_guvenlik",
        "code_case",
    )
    assert _run("Kıdem tazminatı koşulları nelerdir", model="olay") == (
        "bilgi",
        "is_hukuku",
        "code_rule",
    )
    assert _run("Bir şey sormak istiyorum", model="bilgi").decided_by == "model"
    assert _run("Bir şey sormak istiyorum", model="olay") == ("olay", "is_hukuku", "model")


def test_a_personal_fact_of_an_earlier_turn_keeps_the_thread_a_case() -> None:
    """A date, a number, a text the user gave is a fact of their case; an option of the template
    (a branch, a status) is the scope of the rule."""
    topic = get_topic("olum_yaslilik_aylik")
    date_fact = Fact(key="ilk_sigortalilik_tarihi", label="x", value="01.02.2008", status="known")
    status = Fact(key="sigortalilik_hali", label="x", value="4/c", status="known")
    assert topic.fact("sigortalilik_hali").choices  # type: ignore[union-attr]
    unknown = Fact(key="ilk_sigortalilik_tarihi", label="x", status="unknown")

    assert personal_facts(topic, _facts(date_fact, status)) == ["ilk_sigortalilik_tarihi"]
    assert personal_facts(topic, _facts(status, unknown)) == []
    assert personal_facts(topic, _facts(status, event="2025-01-01")) == ["event_date"]
    assert personal_facts(topic, None) == []

    question = "Peki şartları nelerdir?"
    assert _run(question, topic=topic.id, earlier=_facts(date_fact)) == (
        "olay",
        "sosyal_guvenlik",
        "code_case",
    )
    assert _run(question, topic=topic.id, earlier=_facts(status)).question_type == "bilgi"


def test_a_former_olay_turn_keeps_code_from_calling_the_follow_up_a_rule_question() -> None:
    """Turn 1 "Ben kadınım, 4/a'lıyım, ne zaman emekli olurum?" gave options only (no personal
    fact); its `olay` type is a trace, so the model, not code, types turn 2 ("Kaç gün gerekir?")."""
    topic = get_topic("olum_yaslilik_aylik")
    status = Fact(key="sigortalilik_hali", label="x", value="4/a", status="known")
    question = "Kaç gün gerekir?"
    assert code_signal(question).question_type == "bilgi"
    assert personal_facts(topic, _facts(status)) == []

    after_case = _run(question, topic=topic.id, earlier=_facts(status), earlier_type="olay")
    assert after_case == ("bilgi", "sosyal_guvenlik", "model")
    assert _run(
        question, model="olay", topic=topic.id, earlier=_facts(status), earlier_type="olay"
    ) == ("olay", "sosyal_guvenlik", "model")
    after_rule = _run(
        question, model="olay", topic=topic.id, earlier=_facts(status), earlier_type="bilgi"
    )
    assert after_rule == ("bilgi", "sosyal_guvenlik", "code_rule")


def test_a_new_question_is_judged_without_the_facts_of_the_former_one() -> None:
    """Task 154a: a personal fact of an earlier turn makes a case of a message that continues
    that turn's question, not of a new question of its own (#154: a penalty question after a
    severance case)."""
    topic = get_topic("olum_yaslilik_aylik")
    date_fact = Fact(key="ilk_sigortalilik_tarihi", label="x", value="01.02.2008", status="known")
    question = "İşyeri bildirgesi vermemenin cezası nedir"

    new = _run(question, topic=topic.id, earlier=_facts(date_fact), relation="yeni")
    going_on = _run(question, topic=topic.id, earlier=_facts(date_fact), relation="devam")
    unknown = _run(question, topic=topic.id, earlier=_facts(date_fact))

    assert (new.question_type, new.decided_by) == ("bilgi", "code_rule")
    assert going_on == unknown == ("olay", "sosyal_guvenlik", "code_case")


def test_a_date_given_to_a_rule_question_does_not_make_its_follow_up_a_case() -> None:
    """QF-014: "Olay tarihi ..." added to a rule question is its applicable date; a follow-up of
    that thread is typed as any other, not made a case by that date."""
    date_fact = Fact(key="olay_tarihi", label="x", value="01.12.2026", status="known")
    question = "Peki çıraklar için koşullar nelerdir?"

    after_rule = _run(
        question, topic="genel", earlier=_facts(date_fact), earlier_type="bilgi", relation="devam"
    )
    after_case = _run(
        question, topic="genel", earlier=_facts(date_fact), earlier_type="olay", relation="devam"
    )

    assert (after_rule.question_type, after_rule.decided_by) == ("bilgi", "code_rule")
    assert (after_case.question_type, after_case.decided_by) == ("olay", "code_case")


def test_a_former_olay_turn_stays_a_trace_unless_the_question_is_new() -> None:
    """The safe side (26b): after a case turn, code does not call a follow-up `bilgi`; the
    model's analysis does. Task 40 changed one case: a question the thread's relation calls
    `yeni` has its own subject, so the earlier case is no trace of it and code says `bilgi`
    (was: left to the model, which turned a rule question into a case)."""
    question = "İşyeri bildirgesi vermemenin cezası nedir"

    assert _run(question, model="bilgi", earlier_type="olay", relation="devam") == (
        "bilgi",
        "is_hukuku",
        "model",
    )
    assert _run(question, model="olay", earlier_type="olay", relation="devam").question_type == (
        "olay"
    )
    assert _run(question, model="olay", earlier_type="olay", relation="yeni") == (
        "bilgi",
        "is_hukuku",
        "code_rule",
    )


@pytest.mark.parametrize(
    "question",
    [
        # Task 40, 30.12 (trace 2456c8de): the person's definition is no case.
        "19 yaşında lise öğrencisi sağlık hizmetlerinden faydalanabilir mi ailesi üzerinde",
        # Task 40, 05.12: the date that scopes the rule is no case.
        "3.4.2006'da işe başlayan kişi emeklilik nedeniyle hangi şartlarda kıdem tazminatına "
        "hak kazanır",
    ],
)
@pytest.mark.parametrize("earlier_type", [None, "bilgi", "olay"])
def test_a_rule_question_is_bilgi_whatever_the_model_scope_says(
    question: str, earlier_type: QuestionType | None
) -> None:
    """Task 40: a person's definition or a scope date is no case; the model's `somut` does not
    turn the question, also a new question after an `olay` turn."""
    got = _run(question, model="olay", earlier_type=earlier_type, relation="yeni")
    if earlier_type is None:
        got = _run(question, model="olay")
    assert (got.question_type, got.decided_by) == ("bilgi", "code_rule")


def test_a_first_person_event_stays_olay_whatever_the_thread() -> None:
    """Task 40 control: a told event is a case, also when the model says `bilgi`."""
    question = (
        "Elden ücret verdiğim tespit edildi, asgari ücret desteği açısından sıkıntı yaşar mıyım"
    )
    for earlier_type in (None, "bilgi", "olay"):
        got = _run(question, model="bilgi", earlier_type=earlier_type, relation="yeni")
        assert (got.question_type, got.decided_by) == ("olay", "code_case")


def test_a_continuing_question_after_a_case_is_still_left_to_the_model() -> None:
    """Task 40 does not touch a follow-up: after an `olay` turn, "devam" keeps the model's type."""
    got = _run("Kaç gün gerekir?", model="olay", earlier_type="olay", relation="devam")
    assert (got.question_type, got.decided_by) == ("olay", "model")


@pytest.mark.parametrize("former", ["bilgi", "olay"])
def test_a_message_that_only_continues_the_former_question_keeps_its_type(
    former: QuestionType,
) -> None:
    """A date added to the former question ("Olay tarihi 01.12.2026") answers it again, as what
    it was, whatever the model's scope says (#154, 02.12)."""
    other: QuestionType = "olay" if former == "bilgi" else "bilgi"
    found = _run(
        "Olay tarihi 01.12.2026",
        model=other,
        topic="genel",
        earlier=_facts(),
        earlier_type=former,
        relation="devam",
    )

    assert (found.question_type, found.decided_by) == (former, "code_thread")


@pytest.mark.parametrize("question", ["İşverenim 2 maaşımı ödemedi", "15 yıl hizmetim var, 4/a"])
@pytest.mark.parametrize("model", ["bilgi", "olay"])
def test_a_continuing_message_with_a_personal_trace_is_left_to_the_model(
    question: str, model: QuestionType
) -> None:
    """Task 154a review: after a rule question, a message that adds a fact of one's own (a
    possessive, a story) may tell a case; code does not keep the former `bilgi`, the model
    decides, as in task 26b."""
    found = _run(question, model=model, earlier=_facts(), earlier_type="bilgi", relation="devam")

    assert (found.question_type, found.decided_by) == (model, "model")


def test_a_continuing_message_that_tells_a_case_is_a_case() -> None:
    """The costly error is never code's: a case told after a rule question is a case."""
    found = _run(
        "10.10.2026'da işten çıkarıldım",
        model="bilgi",
        earlier=_facts(),
        earlier_type="bilgi",
        relation="devam",
    )

    assert (found.question_type, found.decided_by) == ("olay", "code_case")


@pytest.mark.parametrize(
    ("message", "own", "facts_only"),
    [
        ("Olay tarihi 01.12.2026", False, True),
        # A status alone has no date or number with its unit: the model judges the relation.
        ("4/a", False, False),
        ("3 yıl", False, True),
        ("15 yıl hizmetim var, 4/a", False, True),
        # A year or a statute's number names a new question's subject (task 154a review).
        ("2026 asgari ücret tutarı", False, False),
        ("4447 sayılı Kanun ek 2. madde", False, False),
        ("İşverenim 2 maaşımı ödemedi", False, False),
        ("Fesih tarihi 10.10.2026 değil 12.10.2026", False, True),
        ("Soruyu tekrar düzgün algıla", False, False),
        ("Peki 2008 sonrası için koşullar nelerdir", True, False),
        ("2026 yılında ceza ne kadar?", True, False),
        ("Kıdem alabilir miyim 2026", True, False),
        ("Bunu 2026 için açıkla", True, False),
        ("01.12.2026 tarihinde işyerinde 12 işçi çalışmaktaydı ve denetim yapıldı", False, False),
    ],
)
def test_a_message_that_only_gives_facts_asks_nothing_and_is_short(
    message: str, own: bool, facts_only: bool
) -> None:
    assert asks_of_its_own(message) is own
    assert gives_facts_only(message) is facts_only


@pytest.mark.parametrize(
    ("question", "model_domain", "expected"),
    [
        ("5510 102. Maddesine göre ceza nedir", "is_hukuku", "sosyal_guvenlik"),
        ("4857 sayılı Kanunda yıllık izin nedir", None, "is_hukuku"),
        ("1475 m.14 ile 5510 m.28 birlikte nasıl uygulanır", None, "karma"),
        ("Arabuluculuk nasıl işler", "is_hukuku", "is_hukuku"),
        ("Arabuluculuk nasıl işler", None, None),
        # A year or a date is no statute.
        ("2008 yılında ne değişti", None, None),
    ],
)
def test_the_field_of_the_general_template_is_the_statutes_named_else_the_model_label(
    question: str, model_domain: LawDomain | None, expected: LawDomain | None
) -> None:
    assert _run(question, topic="genel", model_domain=model_domain).domain == expected


def test_a_template_with_a_field_keeps_it_whatever_the_question_names() -> None:
    assert _run("5510 m.80 nedir", topic="kidem_ihbar", model_domain="karma").domain == "is_hukuku"


def test_statute_numbers_are_three_or_four_digits_not_part_of_a_date_or_a_section() -> None:
    assert statute_numbers("5510 102. Maddesine göre") == {5510, 102}
    assert statute_numbers("01.02.2008 tarihinde, 2020/8 genelge") == set()


# Offline acceptance of the code layer (docs/tasks/154, 154a): on the questions it decides it is
# always right, never takes a case for a rule question, and decides more than half of the set.
# (26b: accuracy ≥ 97% and share ≥ 60%; a date is no case signal since 154a, which took four
# questions out of the code layer's decisions and its one error.)
MIN_CODE_ACCURACY = 1.0
MIN_CODE_SHARE = 0.55


def test_the_code_layer_meets_the_offline_acceptance_on_the_labelled_set() -> None:
    questions = load_questions(DEFAULT_FILE)
    report = evaluate(questions, code_layer)
    decided = [(q, got) for q in questions if (got := code_layer(q.question)).type is not None]

    assert len(questions) == 103
    assert report.code_decided == len(decided)
    assert [q.id for q, got in decided if got.type != q.type] == []
    assert report.code_olay_to_bilgi == 0
    assert report.code_accuracy is not None and report.code_accuracy >= MIN_CODE_ACCURACY
    assert report.code_share is not None and report.code_share >= MIN_CODE_SHARE


# Task 26d: the asked aspects, code patterns first.

ASPECT_CASES = [
    # The procedure, in several wordings.
    ("İşe iade davası için nasıl başvurulur?", ["usul"]),
    ("Yaşlılık aylığı için nereye başvuru yapılır?", ["usul"]),
    ("İşsizlik ödeneği için hangi belgeler gerekir?", ["usul"]),
    ("Kıdem tazminatı talebi nasıl yapılır?", ["usul"]),
    # The conditions, in several wordings; "nasıl hak kazanılır" is a condition, not a procedure.
    ("Kıdem tazminatına hak kazanma şartları nelerdir?", ["kosul"]),
    ("ihbar tazminatına hak kazanma koşulları nelerdir", ["kosul"]),
    ("İhbar tazminatına nasıl hak kazanılır", ["kosul"]),
    ("Hangi hallerde işçi haklı fesih yapabilir?", ["kosul"]),
    ("Ölüm aylığından kimler yararlanır?", ["kosul"]),
    (IB001, ["kosul"]),
    # Both, in the order asked.
    ("Yaşlılık aylığı şartları nelerdir ve nasıl başvurulur?", ["kosul", "usul"]),
    ("İşe nasıl başvurulur ve şartları nelerdir?", ["usul", "kosul"]),
    # Counter cases: a condition or a period of the application, a contract's scope, a period.
    ("İşe iade başvuru şartları nelerdir?", ["kosul"]),
    ("İşe iade başvuru süresi ne kadar?", ["sure"]),
    ("Kısmi süreli çalışanın yıllık izni nasıl hesaplanır?", ["tutar"]),
    ("İhbar süresi ne kadardır?", ["sure"]),
    # "ne zaman", "ne kadar", "işlem" are weak: the strong patterns alone name nothing here.
    ("İhbar tazminatı ne zaman ödenir?", []),
    ("İhbar tazminatı ne kadar?", []),
    ("İşyeri bildirgesi vermemenin cezası nedir", ["yaptirim"]),
    (
        "5510 102. Maddesine göre işyeri Bildirgesi cezası nedir ve dayanak madde nedir",
        ["yaptirim", "dayanak"],
    ),
    ("Bu bilginin kaynağını gösterir misin?", ["dayanak"]),
    # Review of 26d: a weak word beside a strong one is dropped.
    ("İhbar öneli ne kadar?", ["sure"]),
    ("Hangi işlemler idari para cezası gerektirir?", ["yaptirim"]),
    ("İhbar süresi ne kadar sürer?", ["sure"]),
    ("Emekli olmak için ne kadar prim günü şartı var?", ["kosul"]),
    ("Kıdem tazminatı ne zaman zamanaşımına uğrar?", ["sure"]),
    ("Fazla çalışma ücreti ne kadar, nasıl hesaplanır?", ["tutar"]),
    # A comparison (task 154a); "farklı" alone is no comparison.
    (
        "Çıraklık sigortası ve 4 a sigortalılığı açısından sağlanan hakların farkı nedir",
        ["karsilastirma"],
    ),
    ("4/a ile 4/b arasındaki farklar nelerdir?", ["karsilastirma"]),
    ("İki statüyü karşılaştırır mısın?", ["karsilastirma"]),
    ("Farklı işyerlerinde geçen süreler birleştirilir mi?", ["sure"]),
    # No aspect named: the code leaves it to the model.
    ("Kıdem tazminatı nedir?", []),
    ("Belirli süreli iş sözleşmesi nedir?", []),
]


@pytest.mark.parametrize(("question", "aspects"), ASPECT_CASES)
def test_the_code_patterns_name_the_asked_aspects(question: str, aspects: list[str]) -> None:
    assert code_aspects(question) == aspects


WEAK_ASPECT_CASES = [
    ("Ne zaman emekli olabilirim?", ["sure"]),
    ("Emekli olmak için ne kadar prim günü gerekir?", ["tutar"]),
    ("İhbar tazminatı ne kadar?", ["tutar"]),
    ("İşsizlik ödeneği ne zaman ödenir?", ["sure"]),
    ("Kısa çalışma ne kadar sürer?", ["sure"]),
    ("Ne kadar zaman sonra kıdem alabilirim?", ["sure"]),
    ("İşe giriş işlemi nasıl olur?", ["usul"]),
    ("Kıdem tazminatı nedir?", []),
]


@pytest.mark.parametrize(("question", "aspects"), WEAK_ASPECT_CASES)
def test_the_weak_patterns_name_ambiguous_wordings(question: str, aspects: list[str]) -> None:
    assert weak_aspects(question) == aspects


# The review's four examples and paraphrases: the strong code, else the model, else the weak code.
PRECEDENCE_CASES = [
    # No strong word: the model's reading wins over the weak one.
    ("Ne zaman emekli olabilirim?", ["kosul"], Aspects(["kosul"], "model")),
    ("Hangi yaşta, ne zaman emekli olurum?", ["kosul"], Aspects(["kosul"], "model")),
    (
        "Emekli olmak için ne kadar prim günü gerekir?",
        ["kosul"],
        Aspects(["kosul"], "model"),
    ),
    ("Kaç yıl çalışınca, ne kadar günle emekli olunur?", ["kosul"], Aspects(["kosul"], "model")),
    # No strong word and no model aspect: the weak pattern answers.
    ("Ne zaman emekli olabilirim?", [], Aspects(["sure"], "code_weak")),
    ("İhbar tazminatı ne kadar?", [], Aspects(["tutar"], "code_weak")),
    ("İşe giriş işlemi nasıl olur?", [], Aspects(["usul"], "code_weak")),
    # A strong word decides, and the weak word beside it is dropped, whatever the model says.
    ("İhbar öneli ne kadar?", ["tutar"], Aspects(["sure"], "code")),
    ("İhbar öneli ne kadar?", [], Aspects(["sure"], "code")),
    (
        "Hangi işlemler idari para cezası gerektirir?",
        ["usul", "yaptirim"],
        Aspects(["yaptirim"], "code"),
    ),
    ("Hangi işlemler idari para cezası gerektirir?", [], Aspects(["yaptirim"], "code")),
    # The other direction: a real period or amount question with its strong word stays so.
    ("İşe iade başvuru süresi ne kadar?", ["kosul"], Aspects(["sure"], "code")),
    ("Kıdem tazminatı tutarı ne kadar olur?", ["kosul"], Aspects(["tutar"], "code")),
    ("Yaşlılık aylığı başvurusu nasıl yapılır?", ["kosul"], Aspects(["usul"], "code")),
]


@pytest.mark.parametrize(("question", "model", "expected"), PRECEDENCE_CASES)
def test_weak_words_count_only_without_a_strong_word_or_a_model_aspect(
    question: str, model: list[AskedAspect], expected: Aspects
) -> None:
    assert asked_aspects(question, model) == expected


def test_the_code_aspects_win_and_the_model_fills_where_code_finds_none() -> None:
    assert asked_aspects("İhbar tazminatına nasıl hak kazanılır", ["usul"]) == Aspects(
        ["kosul"], "code"
    )
    assert asked_aspects("Kıdem tazminatı nedir?", ["kosul", "tutar"]) == Aspects(
        ["kosul", "tutar"], "model"
    )
    # Neither: no aspect, and no default (no rule applies).
    assert asked_aspects("Kıdem tazminatı nedir?", []) == Aspects([], "none")
