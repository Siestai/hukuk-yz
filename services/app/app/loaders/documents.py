"""Load `hukuk-ingest documents` (documents.jsonl) into the KB review queue (task 27b).

    python -m app.loaders.documents documents.jsonl [--dry-run] [--only KEY ...]
    python -m app.loaders.documents --uploads SHA256 [SHA256 ...] [--dry-run]

Two record shapes (`"record"`):

- `document` (a yönetmelik or tebliğ: category `regulation`; a genel yazı: `general_letter`):
  the file becomes an `ingest_file` (one per sha256; an uploaded file keeps its row), the
  document one `source` (`official_secondary`, `public`, status `analyzed`, its
  `legal_status`) and every unit one `extraction` (parser `documents`) with its band. The
  unit's chunks are rebuilt in the same transaction (`chunk_index.sync_document_unit`, which
  keeps `chunk.band` / `searchable` right, task 27a);
- `admin_act` (a genelge, iç emri or talimat): written exactly as `app.loaders.admin_acts`
  does (parser `admin_acts`, künye "2020/20 m.2.3"), checked against the band table of
  `hukuk_ingest.documents.confidence`. The genelges that loader owns (2018/38, 2020/8) are
  refused here, so a rerun never touches them.

Idempotency as in the genelge loader: a unit is loaded once per (parser version, unit, sha256
of the file, content hash of its `fields`); a rerun adds nothing, a changed unit adds an
extraction and leaves the old one (the read rule takes the newest load of the document). The
document's legal status is a fact about the document: a rerun brings the source in line with the
record without a new extraction (`app.loaders.legal_status`). A key belongs to one file: a
document whose key the database holds for another file (another sha256 and another path, e.g.
an archive file whose key an upload took in an earlier run) is not written and is reported as an
error; a new version of the same file (same path, new sha256) loads as a newer load.

`--dry-run` writes nothing and needs no database: it prints the documents, units, chunks and
bands, and the embedding estimate (tokens, ~$). Nothing here embeds: that stays
`python -m app.loaders.chunks` (`--category regulation --max-embed N` to go in batches).
`--only` keeps the documents with these keys (refs for genelges).

`--uploads`: the uploaded files with these sha256 (`ingest_file.storage_key` set) are read from
the file store (`scan_result.text_key`, `FILE_STORE_ROOT`) and run through the same pure ingest
functions (`hukuk_ingest.documents.run.build`); the file row's `doc_type` decides the kind. No
text is shipped around.
"""

import argparse
import asyncio
import json
import sys
import uuid
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, insert, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.chunk_index import (
    Row,
    document_rows,
    document_scope,
    section_rows,
    sync_document_unit,
)
from app.db import make_engine, make_session_factory
from app.embeddings import estimate_cost
from app.files.store import FileStore, LocalFileStore
from app.loaders import admin_acts as act_loader
from app.loaders.decisions import error_name, finish_job, is_row_error
from app.loaders.legal_status import align as align_legal_status
from app.loaders.report import BANDS
from app.loaders.statutes import content_hash
from app.models.common import (
    ADMIN_ACT_PARSER_NAME,
    DOCUMENT_PARSER_NAME,
    Extraction,
    IngestFile,
    IngestJob,
    IngestKind,
    IngestStatus,
    LegalStatus,
    License,
    RecordStatus,
    ReviewStatus,
    Source,
    SourceCategory,
    SourceRank,
)
from app.searchable import document_scope_where, refresh_bands
from app.settings import get_settings
from hukuk_ingest.admin_acts.run import IN_SCOPE as ADMIN_ACTS_OWN
from hukuk_ingest.documents import confidence as band_rules
from hukuk_ingest.documents import run as ingest
from hukuk_ingest.index.chunking import embedding_input, estimate_tokens

DOCUMENT, ADMIN_ACT = "document", "admin_act"
REQUIRED_KEYS = frozenset({"record", "parser_version", "status", "file"})
DOCUMENT_KEYS = frozenset({"key", "category", "kind", "label", "date", "legal_status", "units"})
# (parser version, unit, sha256 of the file, content hash)
Key = tuple[str, str, str, str | None]
_DOCUMENT_FIELDS = (
    "kind",
    "label",
    "name",
    "title",
    "issuer",
    "date",
    "rg_date",
    "rg_no",
    "number",
    "subject",
)


@dataclass
class PreparedUnit:
    unit: str
    fields: dict[str, Any]
    warnings: list[str]
    confidence: dict[str, Any]


@dataclass
class PreparedDocument:
    key: str
    parser_version: str
    category: SourceCategory
    title: str
    official_ref: str | None
    legal_status: LegalStatus
    file: dict[str, Any]
    units: list[PreparedUnit]


@dataclass
class Counts:
    new: int = 0
    skipped_existing: int = 0
    sources_new: int = 0
    files_new: int = 0
    status_changed: int = 0
    errors: list[dict[str, str]] = field(default_factory=list)


def read_records(
    path: Path,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, str]]]:
    """Usable document records, usable genelge records, and error refs."""
    documents: list[dict[str, Any]] = []
    acts: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    with path.open(encoding="utf-8") as fh:
        for number, line in enumerate(fh, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                errors.append({"ref": f"satır {number}", "error": "invalid JSON"})
                continue
            sort_records(row, number, documents, acts, errors)
    return documents, acts, errors


def sort_records(
    row: Any,
    number: int,
    documents: list[dict[str, Any]],
    acts: list[dict[str, Any]],
    errors: list[dict[str, str]],
) -> None:
    """File one parsed record as a document, a genelge or an error."""
    if not isinstance(row, dict) or not REQUIRED_KEYS <= row.keys():
        errors.append({"ref": f"satır {number}", "error": "missing record keys"})
    elif row["record"] == DOCUMENT:
        if not DOCUMENT_KEYS <= row.keys():
            errors.append({"ref": f"satır {number}", "error": "missing record keys"})
        elif not row["units"]:
            errors.append({"ref": f"satır {number} · {row['key']}", "error": "no units"})
        elif any(u["confidence"] not in BANDS for u in row["units"]):
            errors.append({"ref": f"satır {number} · {row['key']}", "error": "unknown band"})
        else:
            documents.append(row)
    elif row["record"] == ADMIN_ACT:
        if row.get("ref") in ADMIN_ACTS_OWN:
            errors.append({"ref": row["ref"], "error": "loaded by app.loaders.admin_acts"})
        elif not row.get("sections"):
            errors.append({"ref": f"satır {number} · {row.get('ref')}", "error": row["status"]})
        elif any(s["confidence"] not in BANDS for s in row["sections"]):
            errors.append({"ref": f"satır {number} · {row['ref']}", "error": "unknown band"})
        else:
            acts.append(row)
    else:
        errors.append({"ref": f"satır {number}", "error": f"unknown record {row['record']}"})


def _official_ref(r: dict[str, Any]) -> str | None:
    """ "RG 04.06.2022/31856" for a regulation, the number of a letter; None when unknown."""
    if r["category"] == SourceCategory.general_letter.value:
        return r.get("number")
    if r.get("rg_date") or r.get("rg_no"):
        day = date.fromisoformat(r["rg_date"]).strftime("%d.%m.%Y") if r.get("rg_date") else ""
        return "RG " + "/".join(p for p in (day, r.get("rg_no") or "") if p)
    return None


def prepare(records: Sequence[dict[str, Any]]) -> list[PreparedDocument]:
    prepared = []
    for r in records:
        document = {k: r.get(k) for k in _DOCUMENT_FIELDS}
        units = []
        for u in r["units"]:
            fields = {
                **u,
                "doc_key": r["key"],
                "document": document,
                "file_sha256": r["file"]["sha256"],
            }
            units.append(
                PreparedUnit(
                    unit=u["unit"],
                    fields={**fields, "content_hash": content_hash(fields)},
                    warnings=u["warnings"],
                    # never better than the warnings say, whatever the record declares
                    confidence={
                        "band": max(
                            u["confidence"], band_rules.band(u["warnings"]), key=BANDS.index
                        ),
                        "reasons": band_rules.reasons(u["warnings"]),
                    },
                )
            )
        prepared.append(
            PreparedDocument(
                key=r["key"],
                parser_version=r["parser_version"],
                category=SourceCategory(r["category"]),
                title=r["label"],
                official_ref=_official_ref(r),
                legal_status=LegalStatus(r["legal_status"]),
                file=r["file"],
                units=units,
            )
        )
    return prepared


@dataclass
class _Known:
    source_id: uuid.UUID | None = None
    keys: set[Key] = field(default_factory=set)
    files: dict[str, str] = field(default_factory=dict)  # sha256 -> path of the files loaded

    def taken_by_another_file(self, file: dict[str, Any]) -> str | None:
        """The path of the file that holds the key, when it is not this file."""
        if not self.files or file["sha256"] in self.files or file["path"] in self.files.values():
            return None
        return sorted(self.files.values())[0]


async def _known(factory: async_sessionmaker[AsyncSession], keys: list[str]) -> dict[str, _Known]:
    """The documents' source ids, loaded unit keys and files, by document key."""
    found = {key: _Known() for key in keys}
    doc_key = Extraction.fields["doc_key"].as_string()
    async with factory() as session:
        result = await session.execute(
            select(
                doc_key,
                Extraction.source_id,
                Extraction.parser_version,
                Extraction.fields["unit"].as_string(),
                Extraction.fields["file_sha256"].as_string(),
                Extraction.fields["content_hash"].as_string(),
                # the path as the records name it (an upload by its original name)
                func.coalesce(IngestFile.original_name, IngestFile.path),
            )
            .join(IngestFile, IngestFile.id == Extraction.file_id)
            .where(Extraction.parser_name == DOCUMENT_PARSER_NAME, doc_key.in_(keys))
            .order_by(Extraction.extracted_at)
        )
        for key, source_id, version, unit, sha, digest, path in result:
            found[key].source_id = source_id
            found[key].keys.add((version, unit, sha, digest))
            found[key].files[sha] = path
    return found


def _key(doc: PreparedDocument, u: PreparedUnit) -> Key:
    return (doc.parser_version, u.unit, doc.file["sha256"], u.fields["content_hash"])


async def _file_id(
    session: AsyncSession, file: dict[str, Any], job_id: uuid.UUID, counts: Counts
) -> uuid.UUID:
    """The `ingest_file` of the sha256 (an uploaded file's own row), or a new archive row."""
    sha = file["sha256"]
    found = (
        await session.execute(
            select(IngestFile.id)
            .where(IngestFile.sha256 == sha)
            .order_by(IngestFile.storage_key.is_(None), IngestFile.uploaded_at)
            .limit(1)
        )
    ).scalar_one_or_none()
    if found is not None:
        return found
    file_id = uuid.uuid4()
    await session.execute(
        insert(IngestFile),
        {
            "id": file_id,
            "job_id": job_id,
            "path": file["path"],
            "sha256": sha,
            "detected_type": file.get("detected_type"),
            "size": file.get("size", 0),
            "review_status": ReviewStatus.approved,  # a system import: no human step
        },
    )
    counts.files_new += 1
    return file_id


async def _write_document(
    session: AsyncSession,
    doc: PreparedDocument,
    pending: list[PreparedUnit],
    source_id: uuid.UUID | None,
    job_id: uuid.UUID,
    counts: Counts,
) -> None:
    """The file, the source (unless the document has one), the pending extractions and the
    chunks of their units (text only: the embedding stays pending), in the caller's
    transaction. `counts` is a scratch copy that the caller merges after the commit."""
    file_id = await _file_id(session, doc.file, job_id, counts)
    if source_id is None:
        source_id = uuid.uuid4()
        await session.execute(
            insert(Source),
            {
                "id": source_id,
                "category": doc.category,
                "title": doc.title,
                "official_ref": doc.official_ref,
                "source_rank": SourceRank.official_secondary,
                "license": License.public,
                "status": RecordStatus.analyzed,
                "legal_status": doc.legal_status,
            },
        )
        counts.sources_new += 1
    await session.execute(
        insert(Extraction),
        [
            {
                "file_id": file_id,
                "source_id": source_id,
                "parser_name": DOCUMENT_PARSER_NAME,
                "parser_version": doc.parser_version,
                "fields": u.fields,
                "confidence": u.confidence,
                "warnings": u.warnings,
            }
            for u in pending
        ],
    )
    for u in pending:  # the index follows the newest extraction
        await sync_document_unit(session, doc.key, u.unit)
    # a unit the newest load no longer has does not wait for review any more (task 27a)
    await refresh_bands(session, document_scope_where(doc.key), document_scope(doc.key))


async def load(
    factory: async_sessionmaker[AsyncSession], docs: list[PreparedDocument], counts: Counts
) -> uuid.UUID | None:
    """Write what is not in the database yet, one transaction per document; a document whose
    write fails for a database reason lands in `counts.errors` and the others go on. Returns the
    job id, or None when nothing was new. The legal status of known sources is aligned first."""
    known = await _known(factory, [d.key for d in docs])
    own = []
    for doc in docs:
        if holder := known[doc.key].taken_by_another_file(doc.file):
            counts.errors.append({"ref": doc.key, "error": f"key held by another file: {holder}"})
        else:
            own.append(doc)
    docs = own
    counts.status_changed += await align_legal_status(
        factory,
        [(sid, d.legal_status) for d in docs if (sid := known[d.key].source_id) is not None],
    )
    todo = []
    for doc in docs:
        pending = [u for u in doc.units if _key(doc, u) not in known[doc.key].keys]
        counts.skipped_existing += len(doc.units) - len(pending)
        if pending:
            todo.append((doc, pending))
    if not todo:
        return None
    async with factory() as session:
        job = IngestJob(
            kind=IngestKind.bulk, status=IngestStatus.running, started_at=datetime.now(UTC)
        )
        session.add(job)
        await session.commit()
    for doc, pending in todo:
        done = Counts()
        try:
            async with factory() as session:
                await _write_document(session, doc, pending, known[doc.key].source_id, job.id, done)
                await session.commit()
        except DBAPIError as exc:
            if not is_row_error(exc):
                raise
            counts.errors.append({"ref": doc.key, "error": error_name(exc)})
            continue
        counts.new += len(pending)
        counts.sources_new += done.sources_new
        counts.files_new += done.files_new
    return job.id


async def load_acts(
    factory: async_sessionmaker[AsyncSession],
    acts: list[act_loader.PreparedAct],
    counts: act_loader.Counts,
) -> tuple[uuid.UUID | None, int]:
    """The genelges, as `app.loaders.admin_acts` loads them, and their legal status; returns the
    job id and how many sources changed status."""
    job_id = await act_loader.load(factory, acts, counts)
    async with factory() as session:
        rows = await session.execute(
            select(Extraction.fields["act_ref"].as_string(), Extraction.source_id)
            .where(
                Extraction.parser_name == ADMIN_ACT_PARSER_NAME,
                Extraction.fields["act_ref"].as_string().in_([a.ref for a in acts]),
            )
            .distinct()
        )
        sources = {ref: sid for ref, sid in rows.all() if sid is not None}
    changed = await align_legal_status(
        factory, [(sources[a.ref], a.legal_status) for a in acts if a.ref in sources]
    )
    return job_id, changed


# --- dry run --------------------------------------------------------------------------------------


@dataclass
class Estimate:
    documents: Counter[str] = field(default_factory=Counter)  # by category
    units: Counter[tuple[str, str]] = field(default_factory=Counter)  # (category, band)
    chunks: Counter[str] = field(default_factory=Counter)
    tokens: int = 0

    def add(self, category: str, band: str, rows: list[Row]) -> None:
        self.units[(category, band)] += 1
        self.chunks[category] += len(rows)
        self.tokens += sum(estimate_tokens(embedding_input(r.header, r.text)) for r in rows)

    def lines(self) -> list[str]:
        out = ["dry run, nothing written:"]
        for category, n in sorted(self.documents.items()):
            bands = ", ".join(f"{b} {self.units[(category, b)]}" for b in BANDS)
            units = sum(self.units[(category, b)] for b in BANDS)
            out.append(
                f"  {category:15} documents {n:4}  units {units:6} ({bands})  "
                f"chunks {self.chunks[category]:6}"
            )
        out.append(
            f"embedding estimate: ~{self.tokens:,} tokens, ~${estimate_cost(self.tokens):.2f}"
        )
        return out


def estimate(docs: list[PreparedDocument], acts: list[act_loader.PreparedAct]) -> Estimate:
    """What a load would write, without a database: the chunks are built from the records as
    `chunk_index` builds them from the extractions."""
    out = Estimate()
    for doc in docs:
        source = Source(
            id=uuid.uuid4(), category=doc.category, title=doc.title, license=License.public
        )
        out.documents[doc.category.value] += 1
        for u in doc.units:
            rows = document_rows(source, uuid.uuid4(), u.fields)
            out.add(doc.category.value, u.confidence["band"], rows)
    for act in acts:
        source = Source(
            id=uuid.uuid4(),
            category=SourceCategory.admin_act,
            title=act.title,
            license=License.public,
        )
        out.documents[SourceCategory.admin_act.value] += 1
        for s in act.sections:
            rows = section_rows(source, uuid.uuid4(), act.ref, s.section_no, s.fields)
            out.add(SourceCategory.admin_act.value, s.confidence["band"], rows)
    return out


# --- uploads -------------------------------------------------------------------------------------


async def upload_records(
    factory: async_sessionmaker[AsyncSession], store: FileStore, shas: Sequence[str]
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Records of the uploaded files with these sha256, from the text the scan stored."""
    errors: list[dict[str, str]] = []
    async with factory() as session:
        files = (
            (
                await session.execute(
                    select(IngestFile).where(
                        IngestFile.sha256.in_(list(shas)), IngestFile.storage_key.is_not(None)
                    )
                )
            )
            .scalars()
            .all()
        )
        taken = {
            key
            for key, sha in (
                await session.execute(
                    select(
                        Extraction.fields["doc_key"].as_string(),
                        Extraction.fields["file_sha256"].as_string(),
                    )
                    .where(Extraction.parser_name == DOCUMENT_PARSER_NAME)
                    .distinct()
                )
            ).all()
            if sha not in shas
        }
    found = {f.sha256 for f in files}
    errors += [{"ref": sha, "error": "no uploaded file"} for sha in shas if sha not in found]
    records = []
    for f in files:
        kind = ingest.DOC_TYPE_KINDS.get(f.doc_type.value if f.doc_type else "")
        text_key = (f.scan_result or {}).get("text_key")
        if kind is None:
            errors.append({"ref": f.sha256, "error": f"doc_type {f.doc_type}"})
            continue
        if not text_key:
            errors.append({"ref": f.sha256, "error": f"no text ({f.scan_status.value})"})
            continue
        text = await asyncio.to_thread(_read_text, store, text_key)
        if len(text.strip()) < ingest.MIN_TEXT_CHARS:
            errors.append({"ref": f.sha256, "error": "empty"})
            continue
        if reason := ingest.exclusion(text, kind):
            errors.append({"ref": f.sha256, "error": reason})
            continue
        row = {
            "path": f.original_name or f.path,
            "sha256": f.sha256,
            "size": f.size,
            "detected_type": f.detected_type,
            "status": "ok",
            "warnings": (f.scan_result or {}).get("warnings", []),
        }
        records.append(ingest.build(row, text, kind, taken))
    return records, errors


def _read_text(store: FileStore, key: str) -> str:
    with store.open(key) as fh:
        return fh.read().decode("utf-8", errors="replace")


# --- command -------------------------------------------------------------------------------------


def _only(records: list[dict[str, Any]], keys: set[str] | None) -> list[dict[str, Any]]:
    if not keys:
        return records
    return [r for r in records if (r.get("key") or r.get("ref")) in keys]


async def _run(args: argparse.Namespace) -> int:
    errors: list[dict[str, str]] = []
    records: list[dict[str, Any]] = []
    engine = None
    if args.uploads:
        settings = get_settings()
        if settings.file_store_root is None:
            print("FILE_STORE_ROOT is not set: the uploaded texts cannot be read")
            return 2
        engine = make_engine(settings.database_url)
        found, errors = await upload_records(
            make_session_factory(engine), LocalFileStore(settings.file_store_root), args.uploads
        )
        records += found
    documents: list[dict[str, Any]] = []
    act_records: list[dict[str, Any]] = []
    if args.documents:
        documents, act_records, read_errors = read_records(args.documents)
        errors += read_errors
    for number, r in enumerate(records, 1):
        sort_records(r, number, documents, act_records, errors)
    only = set(args.only) if args.only else None
    docs = prepare(_only(documents, only))
    acts = act_loader.prepare(_only(act_records, only), rules=band_rules)
    if args.dry_run:
        if engine is not None:
            await engine.dispose()
        for r in _only(documents, only):
            bands = Counter(u["confidence"] for u in r["units"])
            print(
                f"{r['key']}: {r['category']}, {r['path']}, units {len(r['units'])}, "
                f"bands {dict(bands)}, {r['legal_status']}"
            )
        for a in acts:
            bands = Counter(s.confidence["band"] for s in a.sections)
            print(f"{a.ref}: admin_act, sections {len(a.sections)}, bands {dict(bands)}")
        print("\n".join(estimate(docs, acts).lines()))
        for error in errors:
            print(f"error: {error['ref']}: {error['error']}")
        return 1 if errors else 0
    engine = engine or make_engine(get_settings().database_url)
    factory = make_session_factory(engine)
    counts = Counts(errors=errors)
    act_counts = act_loader.Counts()
    try:
        job_id = await load(factory, docs, counts)
        act_job, act_changed = await load_acts(factory, acts, act_counts)
        act_summary = act_loader.build_summary(acts, act_counts)
        error_refs = counts.errors + act_counts.errors
        summary: dict[str, Any] = {
            "documents": len(docs),
            "units": sum(len(d.units) for d in docs),
            "new": counts.new,
            "skipped": counts.skipped_existing,
            "sources_new": counts.sources_new,
            "files_new": counts.files_new,
            "legal_status_changed": counts.status_changed + act_changed,
            "admin_acts": act_summary,
            "errors": len(error_refs),
            "error_refs": error_refs,
        }
        if job_id:
            await finish_job(factory, job_id, summary)
        if act_job:
            await finish_job(factory, act_job, act_summary)
    finally:
        await engine.dispose()
    print(
        f"documents {summary['documents']}, units {summary['units']}, new {counts.new}, "
        f"skipped {counts.skipped_existing}, legal status changed "
        f"{summary['legal_status_changed']}; genelges {len(acts)}, sections new "
        f"{act_counts.new}, skipped {act_counts.skipped_existing}; errors {summary['errors']}"
    )
    for error in error_refs:
        print(f"error: {error['ref']}: {error['error']}")
    return 1 if summary["errors"] else 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.loaders.documents", description=__doc__)
    parser.add_argument(
        "documents", type=Path, nargs="?", help="documents.jsonl of `hukuk-ingest documents`"
    )
    parser.add_argument("--dry-run", action="store_true", help="count and estimate, write nothing")
    parser.add_argument("--only", nargs="+", metavar="KEY", help="only these document keys / refs")
    parser.add_argument(
        "--uploads", nargs="+", metavar="SHA256", help="uploaded files to read from the file store"
    )
    args = parser.parse_args(argv)
    if not args.documents and not args.uploads:
        parser.error("give documents.jsonl, --uploads, or both")
    return asyncio.run(_run(args))


if __name__ == "__main__":
    sys.exit(main())
