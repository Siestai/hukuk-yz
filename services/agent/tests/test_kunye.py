"""Künye strings of the topic templates: which knowledge base record each one names."""

import pytest

from agent.kunye import (
    AdminActSection,
    DecisionKunye,
    NamedDocument,
    StatuteArticle,
    admin_act_section,
    decision_kunye,
    document_keys,
    document_match,
    kunyes_in_text,
    manifest_key,
    mapped,
    named_document,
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
    # Task 27b/27c: a window, and a talimat without a number named by its key.
    assert admin_act_section("2011/13 b.4") == AdminActSection("2011/13", "b.4")
    assert admin_act_section("talimat-calisma-talimati b.4") == AdminActSection(
        "talimat-calisma-talimati", "b.4"
    )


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
        # Task 27c: the units of a yönetmelik, tebliğ or genel yazı, each in its own category.
        ("yonetmelik-yillik-ucretli-izin-yonetmeligi m.4", "regulation", True),
        ("yonetmelik-yillik-ucretli-izin-yonetmeligi", "regulation", True),
        ("teblig-kisa-calisma-tebligi m.2/2", "regulation", True),
        ("Yıllık Ücretli İzin Yönetmeliği m.4", "regulation", True),
        ("genel-yazi-2024-11-19-106354419 b.1", "general_letter", True),
        ("genel-yazi-2024-11-19-106354419 b.1", "regulation", False),
        ("yonetmelik-yillik-ucretli-izin-yonetmeligi m.4", "general_letter", False),
        ("Yıllık Ücretli İzin Yönetmeliği", "regulation", False),
        ("SGK genel yazısı", "general_letter", False),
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
        # Task 27c: a part has the parent of its section; a window has none, nor its part.
        ("2020/8 m.2.5.1.6/2", "2020/8 m.2.5"),
        ("2011/13 b.4", None),
        ("2011/13 b.4/2", None),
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


@pytest.mark.parametrize(
    ("ref", "key"),
    [
        ("4857 m.18", "4857 m.18"),
        ("4857 m.18/1", "4857 m.18"),
        ("1475 m.14/1-5", "1475 m.14"),
        ("4857 m.25/II-g", "4857 m.25"),
        ("4857 m.18/A", "4857 m.18/A"),
        ("5510 m.Geçici 6", "5510 Geçici 6"),
        ("4857 m.Ek 3", "4857 Ek 3"),
        ("2018/38 m.K3-2", "2018/38 m.K3-2"),
        ("2020/8 m.2.6.2.5", "2020/8 m.2.6.2.5"),
        ("2018/38 Giriş", "2018/38 Giriş"),
        # Not listed by künye in the manifest: a whole genelge, a decision, free text.
        ("2020/8", None),
        ("9. HD E.2016/28920 K.2017/17860", None),
        ("İPC Genelgesi", None),
    ],
)
def test_a_template_kunye_maps_to_the_manifest_kunye(ref: str, key: str | None) -> None:
    assert manifest_key(ref) == key


@pytest.mark.parametrize(
    ("text", "keys"),
    [
        ("ihbar tazminatında giydirilmiş ücret esastır (4857 m.17 son).", ["4857 m.17"]),
        ("Dayanak 1475 m.14/1 ve 4857 m.17/4.", ["1475 m.14", "4857 m.17"]),
        (
            "1475 m.14/1-5 ve 506 m.60/A'dan 5510 m.104/1 ile",
            ["1475 m.14", "506 m.60/A", "5510 m.104"],
        ),
        ("4857 m.25/II-g ve 4857 m.24/II-e", ["4857 m.25", "4857 m.24"]),
        ("hak sahipleri (5510 Geçici m.6)", ["5510 Geçici 6"]),
        ("5510 m.Geçici 6 ve 4857 Ek m.3", ["5510 Geçici 6", "4857 Ek 3"]),
        ("işe iade (4857 m.18-21 kapsamı)", ["4857 m.18", "4857 m.19", "4857 m.20", "4857 m.21"]),
        (
            "2018/38 K2-B3-7) ve 2018/38 m.K2-B3-2.1.3.",
            ["2018/38 m.K2-B3-7", "2018/38 m.K2-B3-2.1.3"],
        ),
        ("2020/8 m.2.6.2.5'te örnekler", ["2020/8 m.2.6.2.5"]),
        ("5510 m.102/1-m-4 ve tekrar 5510 m.102/2", ["5510 m.102"]),
        # No law number, a whole act, a year: no künye.
        ("m.50 sosyal yardımları saymaz; 2018/38 sayılı genelge; 2026 m.3", []),
    ],
)
def test_the_kunye_a_template_text_names_are_found(text: str, keys: list[str]) -> None:
    assert kunyes_in_text(text) == keys


@pytest.mark.parametrize(
    ("text", "keys"),
    [
        # The three list continuations the 26a review found in the templates.
        (
            "4857 m.18/5 işveren vekillerine ilişkindir; deneme süresinin kıdeme dahil olması "
            "Yargıtay içtihadıdır, m.18/2 yalnız m.66 sürelerini sayar.",
            ["4857 m.18", "4857 m.66"],
        ),
        (
            "Ölüm toptan ödemesi 5510 m.36'dadır; m.37 evlenme ve cenaze ödeneğini düzenler.",
            ["5510 m.36", "5510 m.37"],
        ),
        (
            "aylık ücretliye 4857 m.46, m.47 ve m.48'in birinci fıkrası",
            [f"4857 m.{n}" for n in (46, 47, 48)],
        ),
        ("1475 m.14 ile m.18-19 ve m.20/A", ["1475 m.14", "1475 m.18", "1475 m.19", "1475 m.20/A"]),
        # The law number does not cross a sentence end; an ordinal's dot is not one.
        ("Dayanak 4857 m.25. Ayrıca m.26 bakılır.", ["4857 m.25"]),
        ("9. HD ve 4857 m.25 ile m.26", ["4857 m.25", "4857 m.26"]),
        # A bare article before any künye, a genelge künye between, a genelge section: no carry.
        ("bildirim süresi (m.17/2-a) ve kıdem 1475 m.14/1 uyarınca", ["1475 m.14"]),
        ("5510 m.4 ve 2018/38 K2-B3-7 ile m.38", ["5510 m.4", "2018/38 m.K2-B3-7"]),
        ("5510 m.4 ve m.2.5 başlığı", ["5510 m.4"]),
    ],
)
def test_a_bare_article_in_a_list_takes_the_law_number_of_its_sentence(
    text: str, keys: list[str]
) -> None:
    assert kunyes_in_text(text) == keys


@pytest.mark.parametrize(
    ("question", "ref"),
    [
        ("Yıllık Ücretli İzin Yönetmeliği 4. madde ne der?", "Yıllık Ücretli İzin Yönetmeliği m.4"),
        (
            "Yıllık Ücretli İzin Yönetmeliğinin 4 üncü maddesi",
            "Yıllık Ücretli İzin Yönetmeliği m.4",
        ),
        (
            "Yıllık Ücretli İzin Yönetmeliği’nin 7’nci maddesi",
            "Yıllık Ücretli İzin Yönetmeliği m.7",
        ),
        ("Uzaktan Çalışma Yönetmeliği m.5", "Uzaktan Çalışma Yönetmeliği m.5"),
        (
            "Çocuk ve Genç İşçilerin Çalıştırılma Usul ve Esasları Hakkında Yönetmelik madde 5",
            "Çocuk ve Genç İşçilerin Çalıştırılma Usul ve Esasları Hakkında Yönetmelik m.5",
        ),
        ("Kısa Çalışma Tebliği 3. madde", "Kısa Çalışma Tebliği m.3"),
    ],
)
def test_a_regulation_named_in_the_question_is_found_by_its_name_and_article(
    question: str, ref: str
) -> None:
    assert named_in_question(question) == [SourceRef(ref=ref, category="regulation")]


def test_a_regulation_without_its_article_or_name_is_left_to_the_search() -> None:
    assert named_in_question("Yıllık Ücretli İzin Yönetmeliği ne der?") == []
    assert named_in_question("yönetmelikte 5. madde ne der?") == []


def test_a_named_regulation_gives_the_keys_it_may_be_most_words_first() -> None:
    named = named_document("Peki Yıllık Ücretli İzin Yönetmeliği m.4")

    assert named == NamedDocument(("Peki", "Yıllık", "Ücretli", "İzin"), "Yönetmeliği", "m.4")
    keys = document_keys(named)
    assert keys[:3] == [
        "yonetmelik-peki-yillik-ucretli-izin-yonetmeligi",
        "yonetmelik-peki-yillik-ucretli-izin-yonetmelik",
        "yonetmelik-yillik-ucretli-izin-yonetmeligi",
    ]
    # At most two leading words are dropped: the rest is the search's.
    assert len(keys) == 6
    teblig = named_document("Kısa Çalışma Tebliği m.3")
    assert teblig is not None and document_keys(teblig)[:2] == [
        "teblig-kisa-calisma-tebligi",
        "teblig-kisa-calisma-teblig",
    ]
    hakkinda = named_document("Kadın Çalışanların Gece Postalarında Hakkında Yönetmelik m.5")
    assert hakkinda is not None
    assert document_keys(hakkinda)[0].endswith("-hakkinda-yonetmelik")


def test_a_regulation_named_after_other_capitalised_words_keeps_its_whole_name() -> None:
    question = "İş Kanunu ve Yıllık Ücretli İzin Yönetmeliği 4. madde ne der?"
    ref = "İş Kanunu ve Yıllık Ücretli İzin Yönetmeliği m.4"

    assert named_in_question(question) == [SourceRef(ref=ref, category="regulation")]
    named = named_document(ref)
    assert named is not None
    # The name after the conjunction is one of the keys tried.
    assert "yonetmelik-yillik-ucretli-izin-yonetmeligi" in document_keys(named)


@pytest.mark.parametrize(
    "question",
    [
        "Bu Yönetmelik 4. madde ne der?",
        "Peki Bu Yönetmeliğin 4 üncü maddesi?",
        "Anılan Yönetmeliğin 5. maddesi",
        "Söz Konusu Yönetmelik m.4",
        "İlgili Tebliğ 3. madde",
        "Aynı Yönetmelik madde 6",
    ],
)
def test_a_demonstrative_before_the_head_word_names_no_regulation(question: str) -> None:
    assert named_in_question(question) == []


def test_a_demonstrative_names_no_document_and_the_words_before_it_are_not_the_name() -> None:
    assert named_document("Bu Yönetmelik m.4") is None
    assert not mapped(SourceRef(ref="Bu Yönetmelik m.4", category="regulation"))
    assert named_in_question("Bu Yıllık Ücretli İzin Yönetmeliği 4. madde") == [
        SourceRef(ref="Yıllık Ücretli İzin Yönetmeliği m.4", category="regulation")
    ]


def test_a_statute_question_is_not_affected_by_the_regulation_names() -> None:
    assert named_in_question("4857 sayılı İş Kanunu 17. madde ve Bu Yönetmelik 5. madde") == [
        SourceRef(ref="4857 m.17", category="statute")
    ]
    assert named_in_question("İş Kanunu 25/II ve Yıllık Ücretli İzin Yönetmeliği 4. madde") == [
        SourceRef(ref="4857 m.25", category="statute"),
        SourceRef(ref="Yıllık Ücretli İzin Yönetmeliği m.4", category="regulation"),
    ]


REG = "yonetmelik-yillik-ucretli-izin-yonetmeligi"
TEBLIG = "teblig-kisa-calisma-tebligi"


@pytest.mark.parametrize(
    ("ref", "keys", "match"),
    [
        # The longest word suffix of the name that is a document's name.
        ("İş Kanunu ve Yıllık Ücretli İzin Yönetmeliği m.4", ["yonetmelik-is-kanunu", REG], REG),
        # A key with more after its head word (a file name with a date).
        ("Yıllık Ücretli İzin Yönetmeliği m.4", [f"{REG}-18-08-2021"], f"{REG}-18-08-2021"),
        # The name of two words or more is the end of the document's name.
        ("Peki Ücretli İzin Yönetmeliği m.4", [REG], REG),
        # The exact name before a longer one, whatever the search's order.
        (
            "Ücretli İzin Yönetmeliği m.4",
            [REG, "yonetmelik-ucretli-izin-yonetmeligi"],
            "yonetmelik-ucretli-izin-yonetmeligi",
        ),
        # One word is too weak to be the end of another name.
        ("Peki İzin Yönetmeliği m.4", [REG], None),
        # A tebliğ is not a yönetmelik.
        ("Yıllık Ücretli İzin Tebliği m.4", [REG], None),
        (
            "Kısa Çalışma Tebliği m.3",
            ["teblig-kisa-calisma-tebligi"],
            "teblig-kisa-calisma-tebligi",
        ),
    ],
)
def test_a_named_regulation_matches_the_key_of_the_longest_suffix_of_its_name(
    ref: str, keys: list[str], match: str | None
) -> None:
    named = named_document(ref)
    assert named is not None
    assert document_match(named, keys) == match


@pytest.mark.parametrize(
    ("written", "ref", "category"),
    [
        ("5510 m.102", "5510 m.102", "statute"),
        ("5510 m.102/2", "5510 m.102/2", "statute"),
        ("5510 m.Geçici 9", "5510 m.Geçici 9", "statute"),
        # The manifest's form and capitals: the reader's künye.
        ("5510 Geçici 112", "5510 m.Geçici 112", "statute"),
        ("5510  GEÇİCİ 9", "5510 m.Geçici 9", "statute"),
        ("4857 Ek 2", "4857 m.Ek 2", "statute"),
        ("2020/8 m.8.2.1", "2020/8 m.8.2.1", "admin_act"),
        ("2026/8 m.3.3", "2026/8 m.3.3", "admin_act"),
        # A form the question parser reads.
        ("5510 sayılı Kanunun 102. maddesi", "5510 m.102", "statute"),
    ],
)
def test_a_provision_the_model_names_is_one_article_or_section(
    written: str, ref: str, category: str
) -> None:
    from agent.kunye import provision_ref

    assert provision_ref(written) == SourceRef(ref=ref, category=category)


@pytest.mark.parametrize(
    "written",
    [
        # A whole law or genelge, two provisions, a decision, free text: nothing is guessed.
        "4857",
        "2020/8",
        "4857 m.17 ve 4857 m.18",
        "9. HD E.2016/1 K.2017/2",
        "asgari ücret desteği",
        "",
    ],
)
def test_anything_but_one_provision_is_no_provision(written: str) -> None:
    from agent.kunye import provision_ref

    assert provision_ref(written) is None
