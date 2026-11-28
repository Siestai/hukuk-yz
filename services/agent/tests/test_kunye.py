"""Künye strings of the topic templates: which knowledge base record each one names."""

import pytest

from agent.kunye import (
    AdminActSection,
    DecisionKunye,
    StatuteArticle,
    admin_act_section,
    decision_kunye,
    mapped,
    named_in_question,
    parent_section,
    statute_article,
)
from agent.topics import SourceRef, load_topics


def test_a_statute_kunye_names_the_statute_and_the_article() -> None:
    assert statute_article("4857 m.18") == StatuteArticle("4857", "18")
    assert statute_article("4857 m.18/A") == StatuteArticle("4857", "18/A")
    assert statute_article("5510 m.Geçici 4") == StatuteArticle("5510", "Geçici 4")
    assert statute_article("İş Kanunu 18") is None
    assert statute_article("4857") is None


def test_an_admin_act_kunye_names_the_act_and_its_section_if_any() -> None:
    assert admin_act_section("2020/8") == AdminActSection("2020/8", None)
    assert admin_act_section("2020/8 m.2.6.2.5") == AdminActSection("2020/8", "2.6.2.5")
    assert admin_act_section("2018/38 m.K2-B3-2.1.1") == AdminActSection("2018/38", "K2-B3-2.1.1")
    assert admin_act_section("2018/38 Giriş") == AdminActSection("2018/38", "Giriş")
    assert admin_act_section("İPC Genelgesi") is None
    assert admin_act_section("2020/8 bölüm iki") is None


@pytest.mark.parametrize(
    ("ref", "category", "expected"),
    [
        ("4857 m.18", "statute", True),
        ("4857 m.18/1", "statute", True),
        ("2020/8", "admin_act", True),
        ("2020/8 m.2.6.2.5", "admin_act", True),
        ("9. HD E.2016/28920 K.2017/17860", "decision", True),
        ("İş Kanunu'nun on sekizinci maddesi", "statute", False),
        ("2020/8", "statute", False),
        ("9. HD 2017 tarihli karar", "decision", False),
        ("SGK genelgesi", "admin_act", False),
        ("Süzek, İş Hukuku", "doctrine", False),
    ],
)
def test_a_kunye_maps_only_in_the_form_of_its_category(
    ref: str, category: str, expected: bool
) -> None:
    assert mapped(SourceRef.model_validate({"ref": ref, "category": category})) is expected


def test_every_kunye_of_the_templates_maps() -> None:
    refs = [
        ref
        for topic in load_topics().values()
        for ref in [
            *topic.must_read,
            *(b for f in topic.facts if f.question for b in f.question.basis),
        ]
    ]

    assert refs
    assert [r.ref for r in refs if not mapped(r)] == []


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("5510 102. madde ne diyor?", ["5510 m.102"]),
        ("5510 sayılı Kanunun 102. maddesi", ["5510 m.102"]),
        (
            "5510 sayılı Sosyal Sigortalar ve Genel Sağlık Sigortası Kanunu'nun 11. maddesi",
            ["5510 m.11"],
        ),
        ("5510 s. K. m.102", ["5510 m.102"]),
        ("4857 m.18", ["4857 m.18"]),
        ("4857 sayılı Kanun md. 25/II", ["4857 m.25"]),
        ("4857 sayılı İş Kanununun 18/A maddesi", ["4857 m.18/A"]),
        ("İş Kanunu 25/II uyarınca", ["4857 m.25"]),
        ("İş Kanunu'nun 17. maddesi", ["4857 m.17"]),
        ("Sosyal Sigortalar ve Genel Sağlık Sigortası Kanunu m.11", ["5510 m.11"]),
        ("2020/8 sayılı genelge", ["2020/8"]),
        ("2018/38 genelgesi", ["2018/38"]),
        ("4857 sayılı Kanun md. 18/A", ["4857 m.18/A"]),
        ("2020/8 m.2.5 ne diyor", ["2020/8 m.2.5"]),
        ("2020/8 sayılı genelgenin 2.5 maddesi", ["2020/8 m.2.5"]),
        ("2020/8 sayılı genelge m.2.5.1.6", ["2020/8 m.2.5.1.6"]),
        ("genelge 2020/8 madde 2.5", ["2020/8 m.2.5"]),
        ("2020/8 sayılı genelge 2.5 kat", ["2020/8"]),
        ("2020/8 sayılı genelge ve 4857 m.18", ["2020/8", "4857 m.18"]),
        ("SGK genelgesi 2020/8 gereği", ["2020/8"]),
        ("5510 m.102 ve 2020/8 sayılı SGK genelgesi", ["5510 m.102", "2020/8"]),
        ("5510 m.102 ve 5510 sayılı Kanunun 102. maddesi", ["5510 m.102"]),
        # Not a künye, or not one that is read by künye: left to the search.
        ("Basın İş Kanunu 5. madde", []),
        ("İş Kanunu 2020 yılında", []),
        ("İş Kanunu kaç gün izin verir", []),
        ("Sosyal güvenlik kanunu 102. madde", []),
        ("2008 18. madde", []),
        ("01.02.2008 tarihli genelge", []),
        ("9. HD 2008/26536 esas sayılı karar genelge değil", []),
        ("E. 2008/26 K. 2009/15 sayılı karar", []),
        ("2020/8 sayılı karar", []),
        ("12.2020/8 genelge", []),
        ("genelge 2020/8123", []),
    ],
)
def test_a_kunye_named_in_the_question_is_found_and_nothing_else(
    question: str, expected: list[str]
) -> None:
    assert [r.ref for r in named_in_question(question)] == expected


def test_the_named_kunye_has_the_category_of_its_form() -> None:
    found = named_in_question("4857 m.18 ve 2018/38 genelgesi")

    assert [(r.ref, r.category) for r in found] == [
        ("4857 m.18", "statute"),
        ("2018/38", "admin_act"),
    ]


@pytest.mark.parametrize(
    ("ref", "parent"),
    [
        ("2020/8 m.2.5.1.6", "2020/8 m.2.5"),
        ("2020/8 m.2.5.1", "2020/8 m.2.5"),
        ("2020/8 İPC Genelgesi m.2.5.1.6", "2020/8 m.2.5"),
        ("2018/38 m.K2-B3-2.1.3", "2018/38 m.K2-B3-2.1"),
        ("2020/8 m.2.5", None),
        ("2020/8 m.3", None),
        ("2020/8 Giriş", None),
        ("2020/8", None),
        ("4857 m.18", None),
    ],
)
def test_a_genelge_section_has_its_two_level_section_as_parent(
    ref: str, parent: str | None
) -> None:
    assert parent_section(ref) == parent


@pytest.mark.parametrize(
    ("ref", "expected"),
    [
        ("9. HD E.2016/28920 K.2017/17860", DecisionKunye("9hd", "2016/28920", "2017/17860")),
        (
            "Yargıtay 9. HD, E. 2016/28920 K. 2017/17860, 12.03.2017",
            DecisionKunye("9hd", "2016/28920", "2017/17860"),
        ),
        (
            "YARGITAY 9.HD E. 2016/28920 K. 2017/17860",
            DecisionKunye("9hd", "2016/28920", "2017/17860"),
        ),
        ("HGK E. 2019/1 K. 2020/2", DecisionKunye("hgk", "2019/1", "2020/2")),
        (
            "Yargıtay 9. Hukuk Dairesi E. 2016/28920 K. 2017/17860",
            DecisionKunye("9hd", "2016/28920", "2017/17860"),
        ),
        (
            "Hukuk Genel Kurulu E. 2019/1 K. 2020/2",
            DecisionKunye("hgk", "2019/1", "2020/2"),
        ),
        ("Yargıtay HGK, E. 2019/1 K. 2020/2, 01.02.2020", DecisionKunye("hgk", "2019/1", "2020/2")),
        ("İBK E. 2019/1 K. 2020/2", DecisionKunye("ibk", "2019/1", "2020/2")),
        (
            "İstanbul BAM 3. HD, E. 2019/1 K. 2020/2",
            DecisionKunye("istanbulbam3hd", "2019/1", "2020/2"),
        ),
        ("E. 2019/1 K. 2020/2", None),
        ("4857 m.18", None),
        ("9. HD E.2016/28920", None),
        ("9. HD E.2016/28920 K.2017/17860/1", None),
    ],
)
def test_a_decision_kunye_is_its_court_esas_and_karar_in_any_writing(
    ref: str, expected: DecisionKunye | None
) -> None:
    assert decision_kunye(ref) == expected
