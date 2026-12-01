"""`hukuk-ingest documents` (task 27b): exclusions with their reasons, duplicates, the records of
both shapes, uploads and the coverage report."""

import json
from pathlib import Path
from typing import Any

import pytest
from docx import Document

from hukuk_ingest.cli import main
from hukuk_ingest.documents.run import (
    PARSER_VERSION,
    Outcome,
    build,
    coverage_markdown,
    run,
    run_rows,
)

FIXTURES = Path(__file__).parent / "fixtures" / "documents"
REGULATION = (FIXTURES / "yonetmelik_heading_before_head.txt").read_text(encoding="utf-8")
GENELGE = (FIXTURES / "genelge_headings.txt").read_text(encoding="utf-8")
LETTER = (FIXTURES / "genel_yazi_letter.txt").read_text(encoding="utf-8")
SENTENCE = "Bu açıklama, işverenlerin ve sigortalıların yükümlülüklerini anlatır. "
TALIMAT = (
    "SOSYAL GÜVENLİK DENETMENLERİ\nÇALIŞMA TALİMATI\nİÇİNDEKİLER\n"
    + "\n".join(f"{n}. Başlık {n}\t{n}" for n in range(1, 6))
    + "\n"
    + "\n".join(f"{n}. Başlık {n}\n" + SENTENCE * 8 for n in range(1, 6))
)
UNSTRUCTURED_GENELGE = (
    "Sayı : B.13.2.SGK 4/2/2011\nKonu : İlişiksizlik belgesi\nGENELGE\n2011/ 13\n"
    + (SENTENCE * 6 + "\n") * 30
)


class Archive:
    """A Mevzuat folder in miniature: scan rows, a text cache and the raw files."""

    def __init__(self, root: Path) -> None:
        self.cache = root / "cache"
        self.raw = root / "Mevzuat"
        self.cache.mkdir()
        self.raw.mkdir()
        self.rows: list[dict[str, Any]] = []

    def add(self, path: str, text: str | None, **extra: Any) -> None:
        sha = f"{len(self.rows):064x}"
        row: dict[str, Any] = {
            "path": path,
            "sha256": sha,
            "size": len(text or ""),
            "detected_type": "pdf",
            "status": "ok",
            "warnings": [],
            **extra,
        }
        if text is not None:
            (self.cache / f"{sha}.txt").write_text(text, encoding="utf-8")
            row["text_ref"] = f"{sha}.txt"
        self.rows.append(row)


@pytest.fixture
def archive(tmp_path: Path) -> Archive:
    a = Archive(tmp_path)
    a.add("Yönetmelik/Elle Taşıma İşleri Yönetmeliği.pdf", REGULATION)
    a.add("Yönetmelik/İSG/ELLE TAŞIMA İŞLERİ YÖNETMELİĞİ.pdf", "  " + REGULATION + "\n")
    a.add("Yönetmelik/Eskiler/Elle Taşıma 2004.pdf", REGULATION)
    a.add("Genelge/2026-21 Genelge Turizm Ücret Desteği.pdf", GENELGE)
    a.add("Genelge/2011-13 Genelge İlişiksizlik İşlemleri.pdf", UNSTRUCTURED_GENELGE)
    a.add("Genelge/2018_38 GENELGE EMEKLİLİK İŞLEMLERİ.pdf", GENELGE)
    a.add("Genelge/2020-39 Denetmen Genelgesi ekleri/EK.1.doc", "Form " * 100)
    a.add("Genelge/2020-39 Denetmen Genelgesi ekleri/Çalışma Talimatı.doc", TALIMAT)
    a.add("Mevzuat/Genel Yazı/KDV Mahsubu Hakkında Genel Yazı.pdf", LETTER)
    a.add("Genel Yazı/Kısa.pdf", "Duyuru metni.")
    a.add("Genel Yazı/İş kazası.docx", None, status="skipped", reason="type_unknown")
    a.add("Kanunlar/MÜLGA 506 Sayılı Sosyal Sigortalar Kanunu.doc", None)
    a.add("Kanunlar/İŞ SAĞLIĞI VE GÜVENLİĞİ KANUNU ve BAZI KANUNLARDA DEĞİŞİKLİK.docx", None)
    a.add("Kanunlar/9999 sayılı Kanun.pdf", None)
    a.add("Kanunlar/Eskiler/5510 tarih 04.05.2017.doc", None)
    a.add("Diğer mevzuat/makale.pdf", "Makale " * 100)
    a.add("Yargı Kararları/karar.pdf", "Karar " * 100)
    # never read: a text_ref that does not exist would fail if it were
    a.add("Genel Yazı/Görüş/x.pdf", None, text_ref="missing.txt")
    return a


@pytest.fixture
def result(archive: Archive) -> tuple[list[dict[str, Any]], dict[str, Outcome]]:
    records, outcomes = run_rows(archive.rows, archive.cache, archive.raw)
    return records, {o.path.removeprefix("Mevzuat/"): o for o in outcomes}


def test_every_file_has_one_outcome_with_a_reason(
    archive: Archive, result: tuple[list[dict[str, Any]], dict[str, Outcome]]
) -> None:
    _, outcomes = result
    assert len(outcomes) == len(archive.rows)
    got = {path: (o.chosen, o.excluded) for path, o in outcomes.items()}
    assert got == {
        "Yönetmelik/Elle Taşıma İşleri Yönetmeliği.pdf": ("articles", None),
        "Yönetmelik/İSG/ELLE TAŞIMA İŞLERİ YÖNETMELİĞİ.pdf": (None, "duplicate"),
        "Yönetmelik/Eskiler/Elle Taşıma 2004.pdf": (None, "eskiler"),
        "Genelge/2026-21 Genelge Turizm Ücret Desteği.pdf": ("headings", None),
        "Genelge/2011-13 Genelge İlişiksizlik İşlemleri.pdf": ("windows", None),
        "Genelge/2018_38 GENELGE EMEKLİLİK İŞLEMLERİ.pdf": (None, "admin_acts"),
        "Genelge/2020-39 Denetmen Genelgesi ekleri/EK.1.doc": (None, "form"),
        "Genelge/2020-39 Denetmen Genelgesi ekleri/Çalışma Talimatı.doc": ("headings", None),
        "Genel Yazı/KDV Mahsubu Hakkında Genel Yazı.pdf": ("windows", None),
        "Genel Yazı/Kısa.pdf": (None, "empty"),
        "Genel Yazı/İş kazası.docx": (None, "no_text"),
        "Kanunlar/MÜLGA 506 Sayılı Sosyal Sigortalar Kanunu.doc": ("statute", None),
        "Kanunlar/İŞ SAĞLIĞI VE GÜVENLİĞİ KANUNU ve BAZI KANUNLARDA DEĞİŞİKLİK.docx": (
            None,
            "amending_act",
        ),
        "Kanunlar/9999 sayılı Kanun.pdf": (None, "not_registered"),
        "Kanunlar/Eskiler/5510 tarih 04.05.2017.doc": (None, "eskiler"),
        "Diğer mevzuat/makale.pdf": (None, "out_of_scope_folder"),
        "Yargı Kararları/karar.pdf": (None, "out_of_scope_folder"),
        "Genel Yazı/Görüş/x.pdf": (None, "out_of_scope_folder"),
    }
    assert outcomes["Kanunlar/MÜLGA 506 Sayılı Sosyal Sigortalar Kanunu.doc"].key == "506"
    assert outcomes["Genel Yazı/Kısa.pdf"].detail == "13 chars"


def test_a_duplicate_is_linked_to_the_copy_kept(
    result: tuple[list[dict[str, Any]], dict[str, Outcome]],
) -> None:
    records, outcomes = result
    copy = outcomes["Yönetmelik/İSG/ELLE TAŞIMA İŞLERİ YÖNETMELİĞİ.pdf"]
    assert copy.duplicate_of == "Yönetmelik/Elle Taşıma İşleri Yönetmeliği.pdf"
    kept = next(r for r in records if r.get("key") == "yonetmelik-elle-tasima-isleri-yonetmeligi")
    assert kept["duplicates"] == ["Yönetmelik/İSG/ELLE TAŞIMA İŞLERİ YÖNETMELİĞİ.pdf"]


def test_regulation_record(result: tuple[list[dict[str, Any]], dict[str, Outcome]]) -> None:
    records, _ = result
    r = next(r for r in records if r["record"] == "document" and r["kind"] == "yonetmelik")
    assert {k: r[k] for k in ("key", "category", "path", "title", "label", "legal_status")} == {
        "key": "yonetmelik-elle-tasima-isleri-yonetmeligi",
        "category": "regulation",
        "path": "articles",
        "title": "ELLE TAŞIMA İŞLERİ YÖNETMELİĞİ",
        "label": "Elle Taşıma İşleri Yönetmeliği",
        "legal_status": "bilinmiyor",
    }
    assert r["parser_version"] == PARSER_VERSION
    assert r["date"] is None  # the excerpt shows no RG date: none is invented
    first = r["units"][0]
    assert (first["unit"], first["heading"], first["confidence"]) == ("m.1", "Amaç", "high")
    assert first["text"].startswith("(1) Bu Yönetmeliğin amacı")


def test_letter_record(result: tuple[list[dict[str, Any]], dict[str, Outcome]]) -> None:
    records, _ = result
    r = next(r for r in records if r["record"] == "document" and r["kind"] == "genel_yazi")
    assert r["key"] == "genel-yazi-2026-01-15-133880180"
    assert r["category"] == "general_letter"
    assert r["label"] == ("SGK genel yazısı 15.01.2026 tarih ve E-51592363-010.99-133880180 sayılı")
    assert (r["date"], r["path"]) == ("2026-01-15", "windows")
    assert [(u["unit"], u["confidence"]) for u in r["units"]] == [("b.1", "medium")]


def test_genelge_records_keep_the_admin_act_shape(
    result: tuple[list[dict[str, Any]], dict[str, Outcome]],
) -> None:
    records, _ = result
    acts = {r["ref"]: r for r in records if r["record"] == "admin_act"}
    assert sorted(acts) == ["2011/13", "2026/21", "talimat-calisma-talimati"]
    g = acts["2026/21"]
    assert (g["kind"], g["issuer"], g["date"], g["subject"]) == (
        "genelge",
        "sgk",
        "2026-09-04",
        "Turizm Ücret Desteği",
    )
    section = g["sections"][0]
    assert section["section_no"] == "1"
    assert section["versions"][0]["valid_from"] == "2026-09-04"
    assert {"section_no", "ordinal", "heading", "children", "versions", "gaps"} <= section.keys()
    windows = acts["2011/13"]
    assert [s["section_no"] for s in windows["sections"]][:2] == ["b.1", "b.2"]
    assert all("window" in s["warnings"] for s in windows["sections"])
    assert all(s["confidence"] == "medium" for s in windows["sections"])
    talimat = acts["talimat-calisma-talimati"]
    assert talimat["kind"] == "talimat"
    assert talimat["title"] == "SOSYAL GÜVENLİK DENETMENLERİ ÇALIŞMA TALİMATI"
    assert [s["section_no"] for s in talimat["sections"]] == ["1", "2", "3", "4", "5"]
    assert all("date_unknown" in s["warnings"] for s in talimat["sections"])
    assert talimat["sections"][0]["versions"][0]["valid_from"] is None


def test_a_genelge_number_the_text_misreads_keeps_the_file_name_and_warns() -> None:
    row = {"path": "Genelge/2021-38 Genelge.pdf", "sha256": "a" * 64}
    text = GENELGE.replace("2026/21", "1021/36", 1)
    record = build(row, text, "genelge", set())
    assert record["ref"] == "2021/38"
    assert "ref_mismatch:1021/36" in record["warnings"]
    assert all(s["confidence"] != "high" for s in record["sections"])


def test_document_legal_status_from_the_file_name() -> None:
    row = {"path": "Yönetmelik/MÜLGA Eski Yönetmelik.pdf", "sha256": "b" * 64}
    record = build(row, REGULATION, "yonetmelik", set())
    assert (record["legal_status"], record["legal_status_evidence"]) == (
        "mulga",
        "file_name: MÜLGA",
    )


def test_keys_are_unique() -> None:
    keys: set[str] = set()
    first = build({"path": "Yönetmelik/A.pdf", "sha256": "c" * 64}, REGULATION, "yonetmelik", keys)
    second = build(
        {"path": "Yönetmelik/İSG/A.pdf", "sha256": "d" * 64}, REGULATION, "yonetmelik", keys
    )
    assert (first["key"], second["key"]) == ("yonetmelik-a", "yonetmelik-a-dddddddd")


def _regulation(numbers: range, title: str = "X YÖNETMELİĞİ") -> str:
    return title + "\n" + "".join(f"Başlık {n}\nMADDE {n} – (1) {SENTENCE * 2}\n" for n in numbers)


def test_drafts_and_fragments_are_excluded_with_their_reason(tmp_path: Path) -> None:
    archive = Archive(tmp_path)
    archive.add("Tebliğ/Veri Paylaşım.pdf", _regulation(range(1, 8), "X HAKKINDA TEBLİĞ TASLAĞI"))
    archive.add("Yönetmelik/Tebligat.docx", _regulation(range(31, 36)))
    archive.add("Yönetmelik/Tam.pdf", _regulation(range(1, 8)))
    # a letter that quotes articles from the middle of a regulation is no fragment
    archive.add("Genel Yazı/Alıntı.pdf", LETTER + _regulation(range(31, 36)))
    _, outcomes = run_rows(archive.rows, archive.cache, None)
    got = {o.path: (o.excluded, o.chosen) for o in outcomes}
    assert got == {
        "Tebliğ/Veri Paylaşım.pdf": ("draft", None),
        "Yönetmelik/Tebligat.docx": ("fragment", None),
        "Yönetmelik/Tam.pdf": (None, "articles"),
        "Genel Yazı/Alıntı.pdf": (None, got["Genel Yazı/Alıntı.pdf"][1]),
    }
    assert got["Genel Yazı/Alıntı.pdf"][1] is not None


def test_the_same_letter_signed_twice_is_one_letter(tmp_path: Path) -> None:
    """Same date and number: the same letter, whatever the signature block or file name."""
    archive = Archive(tmp_path)
    archive.add("Genel Yazı/2026 Prim Oranları.pdf", LETTER + "\nDoğrulama kodu: AAAA-1111")
    archive.add("Genel Yazı/Prim Oranları 2026.pdf", LETTER + "\nDoğrulama kodu: BBBB-2222")
    records, outcomes = run_rows(archive.rows, archive.cache, None)
    assert [o.excluded for o in outcomes] == [None, "duplicate"]
    assert outcomes[1].duplicate_of == "Genel Yazı/2026 Prim Oranları.pdf"
    assert records[0]["duplicates"] == ["Genel Yazı/Prim Oranları 2026.pdf"]
    assert records[0]["key"] == "genel-yazi-2026-01-15-133880180"


def test_text_above_the_first_article_is_kept_as_a_unit() -> None:
    """An article whose head the splitter cannot read is not lost: the text above the first
    head becomes "Giriş", banded medium; a plain heading block stays out."""
    lost = "X YÖNETMELİĞİ\nAmaç\nMadde t — " + SENTENCE * 4 + "\n"
    record = build(
        {"path": "Yönetmelik/X.pdf", "sha256": "1" * 64},
        lost + _regulation(range(2, 12), ""),
        "yonetmelik",
        set(),
    )
    units = record["units"]
    assert [u["unit"] for u in units] == ["Giriş", *(f"m.{n}" for n in range(2, 12))]
    assert units[0]["text"].startswith("X YÖNETMELİĞİ")
    assert units[0]["warnings"] == ["text_before_first_article"]
    assert units[0]["confidence"] == "medium"
    assert [u["ordinal"] for u in units] == list(range(11))
    plain = build(
        {"path": "Yönetmelik/Y.pdf", "sha256": "2" * 64},
        _regulation(range(1, 5)),
        "yonetmelik",
        set(),
    )
    assert plain["units"][0]["unit"] == "m.1"


def test_an_ocr_head_number_read_as_a_letter_is_an_article() -> None:
    text = _regulation(range(1, 5)).replace("MADDE 1 –", "Madde l —")
    record = build({"path": "Yönetmelik/X.pdf", "sha256": "3" * 64}, text, "yonetmelik", set())
    assert [u["unit"] for u in record["units"]] == ["m.1", "m.2", "m.3", "m.4"]


def test_ocr_text_lowers_the_band_and_a_borderline_ocr_text_is_low() -> None:
    plain = build({"path": "Yönetmelik/A.pdf", "sha256": "e" * 64}, REGULATION, "yonetmelik", set())
    ocr = build(
        {"path": "Yönetmelik/B.pdf", "sha256": "f" * 64, "warnings": ["ocr"]},
        REGULATION,
        "yonetmelik",
        set(),
    )
    weak = build(
        {"path": "Yönetmelik/C.pdf", "sha256": "0" * 64, "warnings": ["ocr", "borderline_quality"]},
        REGULATION,
        "yonetmelik",
        set(),
    )
    assert {u["confidence"] for u in plain["units"]} == {"high"}
    assert {u["confidence"] for u in ocr["units"]} == {"medium"}
    assert {u["confidence"] for u in weak["units"]} == {"low"}


def test_a_word_file_with_nested_tables_is_read_again_from_the_raw_file(tmp_path: Path) -> None:
    archive = Archive(tmp_path)
    archive.add("Tebliğ/Ev Hizmetleri Tebliği.docx", "\t\t", detected_type="docx")
    doc = Document()
    cell = doc.add_table(rows=1, cols=1).rows[0].cells[0]
    inner = cell.add_table(rows=1, cols=1)
    inner.rows[0].cells[0].text = "EV HİZMETLERİ HAKKINDA TEBLİĞ\n" + SENTENCE * 10
    (archive.raw / "Tebliğ").mkdir()
    doc.save(str(archive.raw / "Tebliğ" / "Ev Hizmetleri Tebliği.docx"))
    records, outcomes = run_rows(archive.rows, archive.cache, archive.raw)
    assert outcomes[0].excluded is None
    assert "text_reextracted" in records[0]["warnings"]
    assert records[0]["title"] == "EV HİZMETLERİ HAKKINDA TEBLİĞ"


def test_a_word_file_with_a_stale_cached_text_is_read_again(tmp_path: Path) -> None:
    """Any Word file is read again when the raw folder is given, not only a short text."""
    archive = Archive(tmp_path)
    archive.add(
        "Yönetmelik/X Yönetmeliği.docx", "ESKİ METİN\n" + SENTENCE * 20, detected_type="docx"
    )
    doc = Document()
    doc.add_paragraph("X YÖNETMELİĞİ")
    for n in range(1, 5):
        doc.add_paragraph(f"MADDE {n} – (1) " + SENTENCE * 3)
    (archive.raw / "Yönetmelik").mkdir()
    doc.save(str(archive.raw / "Yönetmelik" / "X Yönetmeliği.docx"))
    records, _ = run_rows(archive.rows, archive.cache, archive.raw)
    assert "text_reextracted" in records[0]["warnings"]
    assert [u["unit"] for u in records[0]["units"]] == ["m.1", "m.2", "m.3", "m.4"]
    # without the raw folder the cached text stands
    records, _ = run_rows(archive.rows, archive.cache, None)
    assert "text_reextracted" not in records[0]["warnings"]


def test_uploads_take_their_kind_from_the_doc_type(archive: Archive) -> None:
    extra = [
        {"path": "yuklenen.pdf", "sha256": "9" * 64, "doc_type": "genel_yazi", "text": LETTER},
        {"path": "dilekce.docx", "sha256": "8" * 64, "doc_type": "diger", "text": LETTER},
    ]
    records, outcomes = run_rows([], archive.cache, archive.raw, extra)
    assert [r["kind"] for r in records] == ["genel_yazi"]
    assert [(o.folder, o.chosen, o.excluded) for o in outcomes] == [
        ("upload", None, "out_of_scope_folder"),
        ("upload", "windows", None),
    ]


def test_coverage_report_and_cli(archive: Archive, tmp_path: Path) -> None:
    scan = tmp_path / "files.jsonl"
    scan.write_text("\n".join(json.dumps(r) for r in archive.rows) + "\n", encoding="utf-8")
    out = tmp_path / "out"
    assert (
        main(
            [
                "documents",
                "--scan-report",
                str(scan),
                "--text-cache",
                str(archive.cache),
                "--raw-dir",
                str(archive.raw),
                "--out",
                str(out),
            ]
        )
        == 0
    )
    lines = (out / "coverage.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == len(archive.rows)
    assert len((out / "documents.jsonl").read_text(encoding="utf-8").splitlines()) == 5
    md = (out / "coverage.md").read_text(encoding="utf-8")
    assert "- duplicate: 1" in md and "- eskiler: 2" in md and "- form: 1" in md
    assert "| Kanunlar |" in md
    assert "- regulation: 12 units (high 12, medium 0, low 0)" in md


def test_coverage_markdown_lists_the_duplicate_source() -> None:
    o = Outcome("a.pdf", "x", "Genel Yazı", excluded="duplicate", duplicate_of="b.pdf")
    assert "| a.pdf |  |  |  |  |  |  | duplicate (of b.pdf) |" in coverage_markdown([o])


def test_run_writes_the_three_files(archive: Archive, tmp_path: Path) -> None:
    scan = tmp_path / "files.jsonl"
    scan.write_text("\n".join(json.dumps(r) for r in archive.rows) + "\n", encoding="utf-8")
    records, outcomes = run(scan, archive.cache, archive.raw, tmp_path / "o")
    assert len(records) == 5 and len(outcomes) == len(archive.rows)
    assert {p.name for p in (tmp_path / "o").iterdir()} == {
        "documents.jsonl",
        "coverage.jsonl",
        "coverage.md",
    }
