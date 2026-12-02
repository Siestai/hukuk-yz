"""Document legal status (task 27b): only an explicit statement about the document itself."""

import pytest

from hukuk_ingest.documents.status import BILINMIYOR, MULGA, YURURLUKTE, legal_status


@pytest.mark.parametrize(
    ("file_name", "head", "status"),
    [
        ("MÜLGA 506+Sayılı+Sosyal+Sigortalar+Kanunu.doc", "SOSYAL SİGORTALAR KANUNU", MULGA),
        ("1475 sayılı (mülga) İş Kanunu.pdf", "İŞ KANUNU", MULGA),
        ("X Yönetmeliği.pdf", "X YÖNETMELİĞİ\n(MÜLGA)\nBİRİNCİ BÖLÜM", MULGA),
        ("X Yönetmeliği.pdf", "MÜLGA\nX YÖNETMELİĞİ", MULGA),
        (
            "X Tebliği.pdf",
            "X TEBLİĞİ\nBu Tebliğ 1/1/2020 tarihinden itibaren yürürlükten kaldırılmıştır.",
            MULGA,
        ),
        ("X Yönetmeliği (yürürlükte).pdf", "X YÖNETMELİĞİ", YURURLUKTE),
        ("X Yönetmeliği.pdf", "X YÖNETMELİĞİ\nYÜRÜRLÜKTE", YURURLUKTE),
        ("X Yönetmeliği.pdf", "X YÖNETMELİĞİ\nBİRİNCİ BÖLÜM", BILINMIYOR),
        # a provision that repeals another text, quoted in the head: not about this document
        (
            "Elle Taşıma İşleri Yönetmeliği.pdf",
            "ELLE TAŞIMA İŞLERİ YÖNETMELİĞİ\n11/2/2004 tarihli Elle Taşıma İşleri Yönetmeliği "
            "yürürlükten kaldırılmıştır.",
            BILINMIYOR,
        ),
        # the document repeals another one: it is the instrument, or the object is named
        (
            "2009-1 Genelge.pdf",
            "GENELGE\nBu Genelge ile 2008/77 sayılı Genelge yürürlükten kaldırılmıştır.",
            BILINMIYOR,
        ),
        (
            "X Tebliği.pdf",
            "X TEBLİĞİ\nBu Tebliğ yürürlüğe girdiğinde 1/1/2010 tarihli ve 27000 sayılı Tebliğ "
            "yürürlükten kaldırılmıştır.",
            BILINMIYOR,
        ),
        # ... but a named document that is the agent of the repeal leaves it about this one
        (
            "X Yönetmeliği.pdf",
            "X YÖNETMELİĞİ\nBu Yönetmelik, 5/5/2015 tarihli ve 2015/7 sayılı Kurul Kararı ile "
            "yürürlükten kaldırılmıştır.",
            MULGA,
        ),
        # an amendment note on one provision
        ("X Yönetmeliği.pdf", "X YÖNETMELİĞİ\nMADDE 5 – (Mülga: RG-1/1/2020-31000)", BILINMIYOR),
        # "mülga" inside another word is no statement
        ("Mülgaat Listesi.pdf", "LİSTE", BILINMIYOR),
    ],
)
def test_legal_status(file_name: str, head: str, status: str) -> None:
    assert legal_status(file_name, head)[0] == status


def test_the_evidence_quotes_what_was_read() -> None:
    assert legal_status("MÜLGA 506.doc", "") == (MULGA, "file_name: MÜLGA")
    assert legal_status("x.pdf", "BAŞLIK\n(MÜLGA)") == (MULGA, "head: (MÜLGA)")
    assert legal_status("x.pdf", "BAŞLIK") == (BILINMIYOR, None)
