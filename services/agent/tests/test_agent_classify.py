"""The question's type and field (`agent.classify`, task 26b): the code signals, the order of the
layers, the facts of earlier turns, the field, and the offline acceptance of the code layer on the
labelled set `eval/question_types.yaml`."""

import pytest

from agent.classify import (
    Aspects,
    Classified,
    asked_aspects,
    classify,
    code_aspects,
    code_signal,
    personal_facts,
    statute_numbers,
    weak_aspects,
)
from agent.eval_types import DEFAULT_FILE, code_layer, evaluate, load_questions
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
        ("İşverenim beni 15.03.2026'da çıkardı, kıdem alır mıyım?", "date"),
        ("İşyerimi 3 Mart 2026'da açtım", "date"),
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


# Offline acceptance of the code layer (docs/tasks/26, 26b item 7).
MIN_CODE_ACCURACY = 0.97
MIN_CODE_SHARE = 0.60


def test_the_code_layer_meets_the_offline_acceptance_on_the_labelled_set() -> None:
    questions = load_questions(DEFAULT_FILE)
    report = evaluate(questions, code_layer)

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
