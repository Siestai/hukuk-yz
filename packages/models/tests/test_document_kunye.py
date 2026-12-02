"""The künye of a document unit, shared by the loader and the agent (task 27c)."""

from datetime import date

import pytest

from hukuk_models.document_kunye import (
    MAX_KEY_CHARS,
    DocumentKunye,
    citation,
    document_key,
    document_kunye,
    parse_citation,
    slug,
    whole_citation,
    whole_unit,
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "yonetmelik-yillik-ucretli-izin-yonetmeligi m.4",
            DocumentKunye("yonetmelik-yillik-ucretli-izin-yonetmeligi", "m.4", "regulation"),
        ),
        (
            "teblig-kisa-calisma-tebligi Geçici 1",
            DocumentKunye("teblig-kisa-calisma-tebligi", "Geçici 1", "regulation"),
        ),
        (
            "genel-yazi-2024-11-19-106354419 b.1/2",
            DocumentKunye("genel-yazi-2024-11-19-106354419", "b.1/2", "general_letter"),
        ),
        (
            "genel-yazi-2024-11-19-106354419",
            DocumentKunye("genel-yazi-2024-11-19-106354419", None, "general_letter"),
        ),
        ("2020/8 m.2.5", None),
        ("talimat-calisma-talimati b.4", None),
        ("4857 m.18", None),
        ("Yıllık Ücretli İzin Yönetmeliği m.4", None),
    ],
)
def test_a_document_kunye_is_its_key_unit_and_category(
    text: str, expected: DocumentKunye | None
) -> None:
    assert document_kunye(text) == expected


@pytest.mark.parametrize(
    ("unit", "whole"),
    [
        ("m.4/2", "m.4"),
        ("b.3/2", "b.3"),
        ("m.4", "m.4"),
        ("m.18/A", "m.18/A"),
        ("K1-B1/3", "K1-B1"),
    ],
)
def test_a_part_belongs_to_its_unit(unit: str, whole: str) -> None:
    assert whole_unit(unit) == whole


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
    assert parse_citation(citation(key, unit)) == (key, unit)


def test_a_bare_key_has_no_unit() -> None:
    assert parse_citation(" genel-yazi-2024-11-19-106354419 ") == (
        "genel-yazi-2024-11-19-106354419",
        None,
    )


def test_the_whole_citation_of_a_part_is_its_unit() -> None:
    key = "yonetmelik-yillik-ucretli-izin-yonetmeligi"
    assert whole_citation(f"{key} m.4/2") == f"{key} m.4"
    assert whole_citation(f"{key} m.4") == f"{key} m.4"
    assert whole_citation("genel-yazi-2024-11-19-106354419 b.3/2") == (
        "genel-yazi-2024-11-19-106354419 b.3"
    )
    assert whole_citation(key) is None
    assert whole_citation("4857 m.18/1") is None
