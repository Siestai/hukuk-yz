"""Document loader (task 27b): yönetmelik, tebliğ and genel yazı units, and genelges in the shape
of the genelge loader. The database tests are skipped when DATABASE_URL is unset; CI sets it."""

import argparse
import copy
import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import searchable
from app.admin_acts import section_as_of
from app.files.store import LocalFileStore
from app.loaders import admin_acts as act_loader
from app.loaders import documents as loader
from app.models.chunk import Chunk
from app.models.common import (
    ADMIN_ACT_PARSER_NAME,
    DOCUMENT_PARSER_NAME,
    ConfidenceBand,
    DocumentType,
    Extraction,
    IngestFile,
    IngestJob,
    IngestKind,
    LegalStatus,
    ReviewStatus,
    ScanStatus,
    Source,
    SourceCategory,
)
from hukuk_ingest.documents import confidence as document_bands
from hukuk_ingest.documents.run import build
from tests.test_loaders_admin_acts import act_record

Factory = async_sessionmaker[AsyncSession]
FIXTURES = Path(__file__).parents[3] / "packages" / "ingest" / "tests" / "fixtures" / "documents"
REGULATION = (FIXTURES / "yonetmelik_heading_before_head.txt").read_text(encoding="utf-8")
LETTER = (FIXTURES / "genel_yazi_letter.txt").read_text(encoding="utf-8")
SENTENCE = "Bu açıklama, işverenlerin ve sigortalıların yükümlülüklerini anlatır. "
UNSTRUCTURED_GENELGE = (
    "Sayı : B.13.2.SGK 4/2/2011\nKonu : İlişiksizlik belgesi\nGENELGE\n2011/ 13\n"
    + (SENTENCE * 6 + "\n") * 30
)
REG_SHA, LETTER_SHA, LOW_SHA, GENELGE_SHA = "1a" * 32, "2b" * 32, "3c" * 32, "4d" * 32
REG_KEY = "yonetmelik-elle-tasima-isleri-yonetmeligi"
LETTER_KEY = "genel-yazi-2026-01-15-133880180"


def regulation(**row: Any) -> dict[str, Any]:
    base = {"path": "Mevzuat/Yönetmelik/Elle Taşıma İşleri Yönetmeliği.pdf", "sha256": REG_SHA}
    return build({**base, **row}, REGULATION, "yonetmelik", set())


def letter() -> dict[str, Any]:
    row = {"path": "Mevzuat/Genel Yazı/KDV Mahsubu.pdf", "sha256": LETTER_SHA}
    return build(row, LETTER, "genel_yazi", set())


def low_regulation() -> dict[str, Any]:
    """An OCR text the scan judged borderline: every unit `low`."""
    row = {
        "path": "Mevzuat/Yönetmelik/Taranmış Yönetmelik.pdf",
        "sha256": LOW_SHA,
        "warnings": ["ocr", "borderline_quality"],
    }
    return build(row, REGULATION, "yonetmelik", set())


def genelge() -> dict[str, Any]:
    row = {"path": "Mevzuat/Genelge/2011-13 Genelge İlişiksizlik.pdf", "sha256": GENELGE_SHA}
    return build(row, UNSTRUCTURED_GENELGE, "genelge", set())


async def load(factory: Factory, *records: dict[str, Any]) -> loader.Counts:
    docs = loader.prepare([r for r in records if r["record"] == "document"])
    counts = loader.Counts()
    await loader.load(factory, docs, counts)
    acts = act_loader.prepare(
        [r for r in records if r["record"] == "admin_act"], rules=document_bands
    )
    if acts:
        await loader.load_acts(factory, acts, act_loader.Counts())
    return counts


async def _count(factory: Factory, model: Any, *where: Any) -> int:
    async with factory() as session:
        return int(
            (
                await session.execute(select(func.count()).select_from(model).where(*where))
            ).scalar_one()
        )


def test_read_records_files_both_shapes_and_refuses_the_genelges_of_the_genelge_loader(
    tmp_path: Path,
) -> None:
    owned = {**act_record(), "record": "admin_act"}  # 2020/8
    path = tmp_path / "documents.jsonl"
    lines = [json.dumps(r, ensure_ascii=False) for r in (regulation(), genelge(), owned)]
    path.write_text("\n".join([*lines, "{broken", json.dumps({"record": "document"})]) + "\n")
    documents, acts, errors = loader.read_records(path)
    assert [d["key"] for d in documents] == [REG_KEY]
    assert [a["ref"] for a in acts] == ["2011/13"]
    assert errors == [
        {"ref": "2020/8", "error": "loaded by app.loaders.admin_acts"},
        {"ref": "satır 4", "error": "invalid JSON"},
        {"ref": "satır 5", "error": "missing record keys"},
    ]


def test_prepare_names_the_document_and_never_bands_better_than_the_warnings() -> None:
    record = regulation()
    record["units"][0]["warnings"] = ["window"]  # medium, while the record says high
    (doc,) = loader.prepare([record])
    assert (doc.key, doc.category, doc.title, doc.official_ref) == (
        REG_KEY,
        SourceCategory.regulation,
        "Elle Taşıma İşleri Yönetmeliği",
        None,
    )
    assert doc.units[0].confidence == {"band": "medium", "reasons": ["window"]}
    assert doc.units[0].fields["doc_key"] == REG_KEY
    assert doc.units[0].fields["file_sha256"] == REG_SHA
    (mail,) = loader.prepare([letter()])
    assert mail.official_ref == "E-51592363-010.99-133880180"


async def test_load_writes_a_source_per_document_and_an_extraction_per_unit(
    kb_factory: Factory,
) -> None:
    counts = await load(kb_factory, regulation(), letter())
    assert (counts.new, counts.sources_new, counts.files_new) == (13, 2, 2)
    async with kb_factory() as session:
        sources = {s.title: s for s in (await session.execute(select(Source))).scalars().all()}
        units = (
            await session.execute(
                select(Extraction.fields["unit"].as_string(), Extraction.confidence)
                .where(Extraction.parser_name == DOCUMENT_PARSER_NAME)
                .order_by(Extraction.fields["ordinal"].as_integer())
            )
        ).all()
    reg = sources["Elle Taşıma İşleri Yönetmeliği"]
    assert (reg.category, reg.legal_status, reg.status.value) == (
        SourceCategory.regulation,
        LegalStatus.bilinmiyor,
        "analyzed",
    )
    mail = sources["SGK genel yazısı 15.01.2026 tarih ve E-51592363-010.99-133880180 sayılı"]
    assert mail.category is SourceCategory.general_letter
    assert len(units) == 13


async def test_chunks_carry_band_and_searchable_and_the_check_is_clean(
    kb_factory: Factory,
) -> None:
    await load(kb_factory, regulation(), letter(), low_regulation())
    async with kb_factory() as session:
        rows = (
            await session.execute(
                select(Chunk.ref, Chunk.category, Chunk.band, Chunk.searchable, Chunk.valid_from)
            )
        ).all()
        report = await searchable.check(session)
    by_ref = {r.ref: r for r in rows}
    first = by_ref[f"{REG_KEY} m.1"]
    assert (first.category, first.band, first.searchable, first.valid_from) == (
        SourceCategory.regulation,
        ConfidenceBand.high,
        True,
        None,
    )
    window = by_ref[f"{LETTER_KEY} b.1"]
    assert (window.band, window.searchable, str(window.valid_from)) == (
        ConfidenceBand.medium,
        True,
        "2026-01-15",
    )
    low = [r for r in rows if r.ref.startswith("yonetmelik-taranmis-yonetmelik ")]
    # task 38: a `low` unit waits like any other; only the request's bands keep it unread
    assert low and all(r.band is ConfidenceBand.low and r.searchable for r in low)
    assert report.total == 0


async def test_a_second_run_adds_nothing(kb_factory: Factory) -> None:
    await load(kb_factory, regulation(), letter())
    extractions = await _count(kb_factory, Extraction)
    counts = await load(kb_factory, regulation(), letter())
    assert (counts.new, counts.skipped_existing, counts.sources_new) == (0, 13, 0)
    assert await _count(kb_factory, Extraction) == extractions
    assert await _count(kb_factory, IngestJob) == 1  # the second run opened no job


async def test_a_changed_unit_adds_one_extraction_and_the_index_follows_it(
    kb_factory: Factory,
) -> None:
    await load(kb_factory, regulation())
    changed = regulation()
    changed["units"][3]["text"] += " Eklenen cümle."
    counts = await load(kb_factory, changed)
    assert (counts.new, counts.skipped_existing) == (1, 11)
    assert await _count(kb_factory, Extraction) == 13
    async with kb_factory() as session:
        texts = (
            (await session.execute(select(Chunk.text).where(Chunk.ref == f"{REG_KEY} m.4")))
            .scalars()
            .all()
        )
        report = await searchable.check(session)
    assert texts and texts[-1].endswith("Eklenen cümle.")
    assert report.total == 0


async def test_a_rerun_brings_the_legal_status_in_line_without_a_new_extraction(
    kb_factory: Factory,
) -> None:
    await load(kb_factory, regulation())
    mulga = copy.deepcopy(regulation())
    mulga["legal_status"] = "mulga"
    counts = await load(kb_factory, mulga)
    assert (counts.new, counts.status_changed) == (0, 1)
    async with kb_factory() as session:
        status = (await session.execute(select(Source.legal_status))).scalar_one()
    assert status is LegalStatus.mulga


async def test_a_key_held_by_another_file_is_an_error_and_its_units_stay(
    kb_factory: Factory,
) -> None:
    """Keys are unique within one run only: a later run's file with a key the database holds
    for another file (another sha256 and path) is refused; a new version of the same file
    (same path) is a newer load."""
    await load(kb_factory, regulation())
    other = regulation(path="Mevzuat/Yönetmelik/İSG/Elle Taşıma İşleri Yönetmeliği.pdf")
    other["file"]["sha256"] = "7a" * 32
    other["units"][0]["text"] = "Başka bir dosyanın metni."
    counts = await load(kb_factory, other)
    assert counts.errors == [
        {
            "ref": REG_KEY,
            "error": "key held by another file: "
            "Mevzuat/Yönetmelik/Elle Taşıma İşleri Yönetmeliği.pdf",
        }
    ]
    assert (counts.new, counts.sources_new) == (0, 0)
    assert await _count(kb_factory, Extraction) == 12
    newer = regulation(sha256="6f" * 32)
    counts = await load(kb_factory, newer)
    assert counts.errors == [] and counts.new == 12


async def test_genelges_load_as_admin_act_sections_and_leave_the_genelge_loaders_alone(
    kb_factory: Factory, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # 2020/8 as `app.loaders.admin_acts` loads it
    own = act_loader.Counts()
    await act_loader.load(kb_factory, act_loader.prepare([act_record()]), own)
    before = await _count(
        kb_factory,
        Extraction,
        Extraction.fields["act_ref"].as_string() == "2020/8",
    )
    path = tmp_path / "documents.jsonl"
    records = [genelge(), {**act_record(), "record": "admin_act"}]
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n")
    args = argparse.Namespace(documents=path, dry_run=False, only=None, uploads=None)
    assert await loader._run(args) == 1  # 2020/8 is reported, not loaded
    assert "error: 2020/8: loaded by app.loaders.admin_acts" in capsys.readouterr().out
    assert (
        await _count(kb_factory, Extraction, Extraction.fields["act_ref"].as_string() == "2020/8")
        == before
    )
    async with kb_factory() as session:
        refs = (
            (
                await session.execute(
                    select(Chunk.ref)
                    .where(Chunk.category == SourceCategory.admin_act, Chunk.searchable)
                    .order_by(Chunk.ref)
                )
            )
            .scalars()
            .all()
        )
        parser = (
            await session.execute(
                select(Extraction.parser_name)
                .where(Extraction.fields["act_ref"].as_string() == "2011/13")
                .limit(1)
            )
        ).scalar_one()
        report = await searchable.check(session)
    assert parser == ADMIN_ACT_PARSER_NAME
    assert "2011/13 b.1" in refs
    assert report.total == 0
    # a rerun adds nothing for either
    assert await loader._run(args) == 1
    assert await _count(
        kb_factory, Extraction, Extraction.fields["act_ref"].as_string() == "2011/13"
    ) == len(genelge()["sections"])


def test_dry_run_prints_documents_units_chunks_and_the_estimate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "documents.jsonl"
    records = [regulation(), letter(), genelge()]
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n")
    assert loader.main([str(path), "--dry-run", "--only", REG_KEY, "2011/13"]) == 0
    out = capsys.readouterr().out
    assert f"{REG_KEY}: regulation" in out and LETTER_KEY not in out
    assert "2011/13: admin_act" in out
    assert "regulation      documents    1  units     12 (high 12, medium 0, low 0)" in out
    assert "embedding estimate: ~" in out and "$" in out


async def _upload(
    factory: Factory, store: LocalFileStore, sha: str, text: str, doc_type: DocumentType
) -> None:
    key = store.put_text(sha, text)
    async with factory() as session:
        job = IngestJob(kind=IngestKind.upload)
        session.add(job)
        await session.flush()
        session.add(
            IngestFile(
                job_id=job.id,
                path="uploads/kdv.pdf",
                original_name="KDV mahsubu genel yazısı.pdf",
                sha256=sha,
                size=len(text),
                storage_key=f"sha256/{sha[:2]}/{sha[2:4]}/{sha}",
                doc_type=doc_type,
                scan_status=ScanStatus.done,
                scan_result={"text_key": key, "warnings": []},
                review_status=ReviewStatus.approved,
            )
        )
        await session.commit()


async def test_uploads_are_read_from_the_file_store(kb_factory: Factory, tmp_path: Path) -> None:
    store = LocalFileStore(tmp_path / "store")
    sha = "5e" * 32
    await _upload(kb_factory, store, sha, LETTER, DocumentType.genel_yazi)
    records, errors = await loader.upload_records(kb_factory, store, [sha, "f" * 64])
    assert errors == [{"ref": "f" * 64, "error": "no uploaded file"}]
    assert [(r["key"], r["category"], r["file"]["path"]) for r in records] == [
        (LETTER_KEY, "general_letter", "KDV mahsubu genel yazısı.pdf")
    ]
    counts = await load(kb_factory, *records)
    assert (counts.new, counts.files_new) == (1, 0)  # the upload's own file row
    async with kb_factory() as session:
        file_ids = set((await session.execute(select(Extraction.file_id))).scalars().all())
        upload_id = (
            await session.execute(select(IngestFile.id).where(IngestFile.sha256 == sha))
        ).scalar_one()
    assert file_ids == {upload_id}


async def test_a_draft_upload_is_refused_with_its_reason(
    kb_factory: Factory, tmp_path: Path
) -> None:
    store = LocalFileStore(tmp_path / "store")
    draft = "X YÖNETMELİĞİ TASLAĞI\n" + REGULATION
    await _upload(kb_factory, store, "6e" * 32, draft, DocumentType.yonetmelik)
    records, errors = await loader.upload_records(kb_factory, store, ["6e" * 32])
    assert (records, errors) == ([], [{"ref": "6e" * 32, "error": "draft"}])


async def test_an_undated_talimat_has_chunks_without_a_start_and_reads_on_any_day(
    kb_factory: Factory,
) -> None:
    """A genelge-kind document without a date (the SGK Çalışma Talimatı): its sections are not
    `low` for that, their chunks carry no `valid_from`, and a section reads on any day."""
    text = "SOSYAL GÜVENLİK DENETMENLERİ\nÇALIŞMA TALİMATI\n" + "\n".join(
        f"{n}. Başlık {n}\n" + SENTENCE * 8 for n in range(1, 4)
    )
    row = {"path": "Mevzuat/Genelge/2020-39 ekleri/Çalışma Talimatı.doc", "sha256": "7a" * 32}
    record = build(row, text, "talimat", set())
    assert record["ref"] == "talimat-calisma-talimati"
    await load(kb_factory, record)
    async with kb_factory() as session:
        chunks = (
            await session.execute(
                select(Chunk.ref, Chunk.valid_from, Chunk.searchable, Chunk.title)
            )
        ).all()
        found = await section_as_of(
            session, record["ref"], "2", date(1990, 1, 1), frozenset({"high"})
        )
    assert {c.ref for c in chunks} == {
        "talimat-calisma-talimati Giriş",  # the title lines above the first heading
        *(f"talimat-calisma-talimati m.{n}" for n in (1, 2, 3)),
    }
    assert all(c.valid_from is None and c.searchable for c in chunks)
    assert all(c.title.startswith("Sosyal Güvenlik Denetmenleri Çalışma Talimatı ") for c in chunks)
    assert found["status"] == "found" and found["version"]["valid_from"] is None
