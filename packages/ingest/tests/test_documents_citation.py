"""Keys, künye and labels of yönetmelik, tebliğ and genel yazı (task 27b), and the genelge künye
of windows and other kinds (`admin_acts.citation`)."""

from datetime import date

import pytest

from hukuk_ingest.admin_acts.citation import act_label, citation, section_label
from hukuk_ingest.documents.citation import (
    MAX_KEY_CHARS,
    display_title,
    document_key,
    document_label,
    parse_citation,
    slug,
    unit_label,
)
from hukuk_ingest.documents.citation import (
    citation as document_citation,
)


def test_regulation_keys_come_from_the_file_name() -> None:
    assert document_key("yonetmelik", "Yıllık Ücretli İzin Yönetmeliği") == (
        "yonetmelik-yillik-ucretli-izin-yonetmeligi"
    )
    assert document_key("teblig", "isveren_uygulama_tebligi_20150319") == (
        "teblig-isveren-uygulama-tebligi-20150319"
    )


def test_letter_keys_come_from_date_and_number() -> None:
    issued = date(2024, 11, 19)
    assert document_key("genel_yazi", "x", issued, "E-58882920-045.99-106354419") == (
        "genel-yazi-2024-11-19-106354419"
    )
    # the serial, not the year that follows it, nor the unit code in front
    assert document_key("genel_yazi", "x", date(2014, 3, 7), "19662804-MEV-EC 7103/2014") == (
        "genel-yazi-2014-03-07-7103"
    )
    assert document_key("genel_yazi", "x", issued, "79961784/ 045/2717986") == (
        "genel-yazi-2024-11-19-2717986"
    )
    # without both the file name stands in
    assert document_key("genel_yazi", "Mücbir Sebep Hali", issued, None) == (
        "genel-yazi-mucbir-sebep-hali"
    )


def test_slugs_are_ascii_and_bounded() -> None:
    assert slug("İŞ SAĞLIĞI VE GÜVENLİĞİ; Çalışma (2026)") == "is-sagligi-ve-guvenligi-calisma-2026"
    long = slug("kelime " * 40)
    assert len(long) <= MAX_KEY_CHARS and not long.endswith("-")


@pytest.mark.parametrize("unit", ["m.4", "m.4/2", "Geçici 1", "1.1", "b.3", "m.1 (2)", "K1-B2/3"])
def test_citation_round_trip(unit: str) -> None:
    key = document_key("yonetmelik", "Yıllık Ücretli İzin Yönetmeliği")
    assert parse_citation(document_citation(key, unit)) == (key, unit)


def test_a_bare_key_has_no_unit() -> None:
    assert parse_citation(" genel-yazi-2024-11-19-106354419 ") == (
        "genel-yazi-2024-11-19-106354419",
        None,
    )


def test_labels() -> None:
    regulation = document_label("yonetmelik", "YILLIK ÜCRETLİ İZİN YÖNETMELİĞİ")
    assert regulation == "Yıllık Ücretli İzin Yönetmeliği"
    assert unit_label(regulation, "yonetmelik", "m.4") == "Yıllık Ücretli İzin Yönetmeliği m.4"
    letter = document_label(
        "genel_yazi",
        "x",
        issuer="SOSYAL GÜVENLİK KURUMU BAŞKANLIĞI",
        issued=date(2024, 11, 19),
        number="E-58882920-045.99-106354419",
    )
    assert unit_label(letter, "genel_yazi", "b.1") == (
        "SGK genel yazısı 19.11.2024 tarih ve E-58882920-045.99-106354419 sayılı, b.1"
    )
    assert document_label("genel_yazi", "Duyuru") == "Genel yazı (Duyuru)"


def test_display_title_keeps_a_title_in_mixed_case() -> None:
    assert display_title("İŞ SAĞLIĞI VE GÜVENLİĞİ HİZMETLERİ YÖNETMELİĞİ") == (
        "İş Sağlığı ve Güvenliği Hizmetleri Yönetmeliği"
    )
    assert display_title("Uzaktan Çalışma Yönetmeliği") == "Uzaktan Çalışma Yönetmeliği"


def test_genelge_citation_keeps_its_form_and_cites_windows_as_they_are() -> None:
    assert citation("2020/20", "2.3") == "2020/20 m.2.3"
    assert citation("2020/8", "K2-B3-2.1.1") == "2020/8 m.K2-B3-2.1.1"
    assert citation("2011/13", "b.4") == "2011/13 b.4"
    assert citation("2013/11", "K1-B1/2") == "2013/11 m.K1-B1/2"
    assert section_label("Giriş") == "Giriş"
    assert section_label("Geçici 1") == "Geçici 1"


def test_act_labels_by_kind() -> None:
    assert act_label("2020/8", "sgk") == "SGK Genelgesi 2020/8"
    assert act_label("2020/8", "other") == "Genelge 2020/8"
    assert act_label("2014/4", "sgk", "ic_emri") == "SGK İç Emri 2014/4"
    assert act_label("talimat-calisma-talimati", "sgk", "talimat", "Çalışma Talimatı") == (
        "Çalışma Talimatı"
    )
