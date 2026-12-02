"""Header reader of `hukuk-ingest documents` (task 27b): title as written, RG date and number,
issuer, letter number / date / subject; a field not found stays empty."""

from datetime import date
from pathlib import Path

import pytest

from hukuk_ingest.documents.header import (
    is_draft,
    read_header,
    read_rg,
    read_title,
    rg_from_file_name,
)

FIXTURES = Path(__file__).parent / "fixtures" / "documents"


@pytest.mark.parametrize(
    ("head", "rg"),
    [
        (
            "BAŞLIK YÖNETMELİĞİ\nResmi Gazete Tarihi: 26.05.2011 Resmi Gazete Sayısı: 27945",
            (date(2011, 5, 26), "27945"),
        ),
        (
            "X YÖNETMELİĞİ\nCumhurbaşkanı Kararının Tarihi : 3/6/2022 Sayısı : 5690\n"
            "Yayımlandığı Resmî Gazetenin Tarihi : 4/6/2022 Sayısı : 31856",
            (date(2022, 6, 4), "31856"),
        ),
        ("13 Nisan 2016 ÇARŞAMBA Resmi Gazete Sayı : 29683\nTEBLİĞ", (date(2016, 4, 13), "29683")),
        (
            "X GENEL TEBLİĞİ\nResmi Gazete No: \n29983\nResmi Gazete Tarihi: \n18/02/2017",
            (date(2017, 2, 18), "29983"),
        ),
        ("X YÖNETMELİĞİ\nBİRİNCİ BÖLÜM\nAmaç", (None, None)),
    ],
)
def test_read_rg(head: str, rg: tuple[date | None, str | None]) -> None:
    assert read_rg(head) == rg


def test_an_rg_date_in_a_file_name_counts_only_when_marked_as_one() -> None:
    assert rg_from_file_name("X Hakkında Tebliğ_R G _1 Nisan 2015 ÇARŞAMBA.docx") == date(
        2015, 4, 1
    )
    assert rg_from_file_name("X Yönetmeliği RG 18.08.2021.pdf") == date(2021, 8, 18)
    # the date of a later version, not of the RG
    assert rg_from_file_name("VERİ PAYLAŞIM TEBLİĞ SON HALİ 23 12 2013.pdf") is None
    assert rg_from_file_name("Sosyal Sigorta İşlemleri Yönetmeliği 18.08.2021.pdf") is None


@pytest.mark.parametrize(
    ("head", "title", "issuer"),
    [
        ("UZAKTAN ÇALIŞMA YÖNETMELİĞİ\nBİRİNCİ BÖLÜM\nAmaç", "UZAKTAN ÇALIŞMA YÖNETMELİĞİ", None),
        (
            "Gümrük ve Ticaret Bakanlığından:\nTÜKETİCİ KREDİSİ SÖZLEŞMELERİ YÖNETMELİĞİ\nAmaç",
            "TÜKETİCİ KREDİSİ SÖZLEŞMELERİ YÖNETMELİĞİ",
            "Gümrük ve Ticaret Bakanlığından",
        ),
        (
            "MUHTASAR VE PRİM HİZMET BEYANNAMESİ GENEL\nTEBLİĞİ (SIRA NO: 1)\nResmi Gazete No:",
            "MUHTASAR VE PRİM HİZMET BEYANNAMESİ GENEL TEBLİĞİ (SIRA NO: 1)",
            None,
        ),
        (
            "Başbakanlık Mevzuatı Geliştirme ve Yayın Genel Müdürlüğü Sayfa 1/6\n"
            "13 Nisan 2016 ÇARŞAMBA Resmi Gazete Sayı : 29683\nTEBLİĞ\n"
            "Çalışma ve Sosyal Güvenlik Bakanlığı (Devlet Personel Başkanlığı'ndan;\n"
            "- KAMU PERSONELİ GENEL TEBLİĞİ\n(Seri No: 6)\nmetin",
            "KAMU PERSONELİ GENEL TEBLİĞİ (Seri No: 6)",
            "Çalışma ve Sosyal Güvenlik Bakanlığı (Devlet Personel Başkanlığı'ndan",
        ),
        (
            "SOSYAL GÜVENLİK DENETMENLİĞİ YÖNETMELİĞİ(1)\nBİRİNCİ BÖLÜM",
            "SOSYAL GÜVENLİK DENETMENLİĞİ YÖNETMELİĞİ",
            None,
        ),
        # no kind word before the structure starts: no title
        ("MADDE 31 – (1) Tebliğ memuru;", None, None),
    ],
)
def test_read_title(head: str, title: str | None, issuer: str | None) -> None:
    assert read_title(head) == (title, issuer)


def test_regulation_header_from_the_text() -> None:
    text = (
        "Resmi Gazete Tarihi: 26.05.2011 Resmi Gazete Sayısı: 27945\n"
        "SOSYAL GÜVENLİK DENETMENLİĞİ YÖNETMELİĞİ(1)\nBİRİNCİ BÖLÜM\nAmaç ve kapsam\n"
        "MADDE 1 – (1) Bu Yönetmeliğin amacı, 1/1/2020 tarihli ve 99999 sayılı Resmî Gazete'de\n"
    )
    h = read_header(text, "yonetmelik", "Sosyal Güvenlik Denetmenliği Yönetmeliği.pdf")
    assert (h.title, h.rg_date, h.rg_no) == (
        "SOSYAL GÜVENLİK DENETMENLİĞİ YÖNETMELİĞİ",
        date(2011, 5, 26),
        "27945",
    )
    assert h.text_kind == "yonetmelik" and h.warnings == []


def test_an_rg_line_inside_an_article_is_not_the_documents() -> None:
    text = "X YÖNETMELİĞİ\nAmaç\nMADDE 1 – 7/4/2004 tarihli ve 25426 sayılı Resmî Gazete'de ..."
    h = read_header(text, "yonetmelik", "X.pdf")
    assert (h.rg_date, h.rg_no) == (None, None)


def test_an_rg_date_from_the_file_name_is_flagged() -> None:
    h = read_header("X HAKKINDA TEBLİĞ\nBİRİNCİ KISIM", "teblig", "X_R G _1 Nisan 2015.docx")
    assert h.rg_date == date(2015, 4, 1)
    assert h.warnings == ["rg_date_from_file_name"]


@pytest.mark.parametrize(
    ("text", "draft"),
    [
        ("BANKALAR ... HAKKINDA\nBELGELER HAKKINDA TEBLİĞ TASLAĞI\nBİRİNCİ KISIM", True),
        ("X YÖNETMELİĞİ\nTASLAK\nMADDE 1 – metin", True),
        ("X Yönetmeliği\n(Taslak)\nMadde 1 – metin", True),
        ("X YÖNETMELİĞİ\nBİRİNCİ BÖLÜM\nMADDE 1 – metin", False),
        # a letter about a draft is no draft
        ("Sayı : E-1\nKonu : Yönetmelik taslağı hakkında\nİlgi yazınız.", False),
        # the word in an article, below the head, says nothing about the document
        ("X YÖNETMELİĞİ\nMADDE 1 – TASLAK PROJE ONAYI bu maddeye göre verilir.", False),
    ],
)
def test_is_draft(text: str, draft: bool) -> None:
    assert is_draft(text) is draft


def test_letter_header() -> None:
    h = read_header((FIXTURES / "genel_yazi_letter.txt").read_text(), "genel_yazi", "x.pdf")
    assert h.number == "E-51592363-010.99-133880180"
    assert h.issued == date(2026, 1, 15)
    assert h.subject == "2026 Yılı KDV Mahsubu Süre Uzatımı Hakkında"
    assert h.text_kind == "genel_yazi"
    assert h.title is None and h.rg_date is None


def test_a_letter_without_number_and_date_leaves_them_empty() -> None:
    h = read_header("Duyuru\nEksik gün bildirimleri hakkında açıklama.", "genel_yazi", "x.pdf")
    assert (h.number, h.issued, h.subject, h.issuer) == (None, None, None, None)
