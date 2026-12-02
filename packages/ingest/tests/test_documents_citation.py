"""Keys, künye and labels of yönetmelik, tebliğ and genel yazı (task 27b), and the genelge künye
of windows and other kinds (`admin_acts.citation`)."""

from datetime import date

from hukuk_ingest.admin_acts.citation import act_label, citation, section_label
from hukuk_ingest.documents.citation import (
    display_title,
    document_key,
    document_label,
    unit_label,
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


def test_the_loader_writes_the_kunye_the_agent_parses() -> None:
    """Task 27c: one parser for the loader and the agent (`hukuk_models.document_kunye`)."""
    from hukuk_ingest.documents import citation as documents
    from hukuk_models.document_kunye import DocumentKunye, document_kunye

    key = document_key("yonetmelik", "Yıllık Ücretli İzin Yönetmeliği")
    found = document_kunye(documents.citation(key, "m.4"))

    assert found == DocumentKunye("yonetmelik-yillik-ucretli-izin-yonetmeligi", "m.4", "regulation")
