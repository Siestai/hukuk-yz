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
