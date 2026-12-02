from pathlib import Path

import pytest
from conftest import make_ole2
from docx import Document

from hukuk_ingest.detect import DetectedType, detect
from hukuk_ingest.extract import extract


def test_extract_pdf_keeps_turkish_letters_and_page_breaks(corpus: Path) -> None:
    ex = extract(corpus / "text.pdf", DetectedType.PDF)
    assert ex.status == "ok"
    assert ex.pages == 2
    assert ex.text is not None
    assert ex.text.count("\f") == 1
    for fragment in ("İşçinin", "kıdem", "çalışması", "ğş çöü"):
        assert fragment in ex.text


def test_extract_docx_includes_paragraphs_and_tables(corpus: Path) -> None:
    ex = extract(corpus / "a.docx", DetectedType.DOCX)
    assert ex.text is not None
    assert "İşveren ve işçi ğış" in ex.text
    assert "ücret\tıslak" in ex.text


def nested_table_docx(path: Path) -> None:
    """A Word file whose text sits in a table inside a one-cell table, with a header row whose
    cell is merged over three columns (official texts copied from mevzuat.gov.tr, O1)."""
    doc = Document()
    outer = doc.add_table(rows=1, cols=1)
    cell = outer.rows[0].cells[0]
    inner = cell.add_table(rows=2, cols=3)
    inner.rows[0].cells[0].text = "1 Nisan 2015"
    inner.rows[0].cells[1].text = "Resmî Gazete"
    inner.rows[0].cells[2].text = "Sayı : 29313"
    merged = inner.rows[1].cells[0].merge(inner.rows[1].cells[2])
    merged.text = "MADDE 1 – (1) Bu Tebliğin amacı ev hizmetlerinde sigortalılıktır."
    doc.save(str(path))


def test_extract_docx_reads_nested_tables_once(tmp_path: Path) -> None:
    nested_table_docx(tmp_path / "nested.docx")
    ex = extract(tmp_path / "nested.docx", DetectedType.DOCX)
    assert ex.text is not None
    assert "1 Nisan 2015\tResmî Gazete\tSayı : 29313" in ex.text
    # the merged cell is one cell, not three
    assert ex.text.count("MADDE 1 – (1) Bu Tebliğin amacı") == 1


def test_extract_udf_reads_cdata_and_signature(corpus: Path) -> None:
    ex = extract(corpus / "b.udf", DetectedType.UDF)
    assert ex.text is not None
    assert "T.C. İŞÇİ" in ex.text
    assert ex.signed is True


def test_extract_text_decodes_legacy_cp1254(tmp_path: Path) -> None:
    sentence = "İşçi ücreti ğüşiöç ve kıdem"
    path = tmp_path / "legacy.txt"
    path.write_bytes(sentence.encode("cp1254") * 3)
    assert extract(path, DetectedType.TEXT).text == sentence * 3


@pytest.mark.parametrize(
    ("name", "detected", "status", "reason"),
    [
        ("stub.pdf", DetectedType.HTML, "rejected", "html_stub"),
        ("pic.jpg", DetectedType.IMAGE, "needs_ocr", "image"),
        ("sheet.xlsx", DetectedType.XLSX_XLSM, "skipped", "type_xlsx_xlsm"),
        ("Thumbs.db", DetectedType.UNKNOWN, "skipped", "type_unknown"),
    ],
)
def test_extract_without_text_reports_status(
    corpus: Path, name: str, detected: DetectedType, status: str, reason: str
) -> None:
    ex = extract(corpus / name, detected)
    assert ex.text is None
    assert (ex.status, ex.reason) == (status, reason)


def test_extract_legacy_xls_is_skipped_not_doc(tmp_path: Path) -> None:
    path = tmp_path / "x.doc"
    path.write_bytes(make_ole2("Workbook"))
    ex = extract(path, detect(path).type)
    assert (ex.status, ex.reason) == ("skipped", "type_xls")
