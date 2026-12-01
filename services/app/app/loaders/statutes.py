"""Load statute timelines (task 11a `statutes.jsonl`) into the KB review queue (task 11b).

    python -m app.loaders.statutes statutes.jsonl [--files files.jsonl] [--dry-run]
        [--only NUMBER ...] [--report DIR] [--approve-band BAND --reviewer USER_ID]

`--only` loads the statutes with these numbers and nothing else of the file (a number the file
does not hold is an error): `hukuk-ingest statutes` writes every registered law, and a load of
some of them must not bring in a snapshot of another (task 27b: the 9 new laws without the
5510 snapshot of 13.10.2026, `--only 506 854 2829 3713 4447 5953 6098 6331 6735`).

Every snapshot file becomes an `ingest_file` (one per sha256), every statute one `source`
(category `statute`, `official_secondary`, `public`, status `analyzed`) and every article
timeline one `extraction` (parser `statutes`), all under one bulk `ingest_job`. The review unit
is the article, not the statute. No `statute` row is written unless `--approve-band` is given;
that flag is for tests and development (bulk approval belongs to the review screen, 11c).

Idempotency: an article is loaded once per (parser name and version, article number, sha256 set
of its statute's snapshots, content hash). The content hash is the sha256 of the canonical JSON of
the article's `fields` and is stored in them as `content_hash`. A rerun adds nothing; a new parser
version, a new snapshot or a changed timeline (a registry update with the same parser version) adds
an extraction and leaves the old ones and the published rows alone: the new one goes to review and
supersedes the live rows only when it is published. The search chunks of every article written are
rebuilt in the same transaction (`chunk_index.sync_statute_article`; vectors of unchanged text are
kept, embedding is `app.loaders.chunks`' job). As in the decision loader it
is a read-then-insert: concurrent runs are not supported.
"""

import argparse
import asyncio
import hashlib
import json
import sys
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import insert, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.chunk_index import sync_statute_article
from app.db import make_engine, make_session_factory
from app.kb import (
    publish_statute_batch,
    unpublished_statute_articles,
)
from app.loaders.decisions import error_name, finish_job, is_row_error, read_files
from app.loaders.legal_status import align as align_legal_status
from app.loaders.report import BANDS
from app.loaders.statutes_report import (
    PreparedArticle,
    PreparedStatute,
    StatuteCounts,
    build_summary,
    write_report,
)
from app.models.common import (
    STATUTE_PARSER_NAME,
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
from app.models.user import AppUser
from app.settings import get_settings
from hukuk_ingest.statutes import confidence as band_rules
from hukuk_models import Band

REQUIRED_KEYS = frozenset(
    {"number", "parser_version", "title", "header", "latest_snapshot_date", "snapshots", "articles"}
)
# (parser version, article number, sha256 set, content hash); the parser name is a query filter
Key = tuple[str, str, tuple[str, ...], str | None]


def read_records(path: Path) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Usable statute records (all keys) and error refs."""
    records: list[dict[str, Any]] = []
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
            if not isinstance(row, dict) or not REQUIRED_KEYS <= row.keys():
                errors.append({"ref": f"satır {number}", "error": "missing record keys"})
            elif any(a["confidence"] not in BANDS for a in row["articles"]):
                errors.append({"ref": f"satır {number} · {row['number']}", "error": "unknown band"})
            else:
                records.append(row)
    return records, errors


def only(
    records: list[dict[str, Any]], numbers: Sequence[str]
) -> tuple[list[dict[str, Any]], list[str]]:
    """The records of these statute numbers, and the numbers no record has."""
    wanted = set(numbers)
    kept = [r for r in records if r["number"] in wanted]
    found = {r["number"] for r in kept}
    return kept, [n for n in numbers if n not in found]


def official_ref(number: str, header: dict[str, Any]) -> str:
    """ "4857 sayılı Kanun, RG 10.06.2003 - 25134"; a missing part is left out."""
    parts = [f"{number} sayılı Kanun"]
    if header.get("rg_tarihi"):
        rg = f"RG {date.fromisoformat(header['rg_tarihi']).strftime('%d.%m.%Y')}"
        parts.append(f"{rg} - {header['rg_sayisi']}" if header.get("rg_sayisi") else rg)
    return ", ".join(parts)


def content_hash(fields: dict[str, Any]) -> str:
    """sha256 of the canonical JSON of an article's `fields`, without `content_hash` itself and
    without `snapshots` (derived from the snapshot set, which `snapshot_sha256` already holds)."""
    hashed = {k: v for k, v in fields.items() if k not in ("content_hash", "snapshots")}
    canonical = json.dumps(hashed, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def prepare(records: Sequence[dict[str, Any]]) -> list[PreparedStatute]:
    prepared = []
    for r in records:
        shas = sorted(s["sha256"] for s in r["snapshots"])
        articles = []
        for a in r["articles"]:
            reasons = sorted(
                {
                    band_rules.code(w)
                    for w in a["warnings"]
                    if band_rules.RULES.get(band_rules.code(w), band_rules.HIGH) != band_rules.HIGH
                }
            )
            fields = {
                **a,
                "statute_number": r["number"],
                "statute": r["header"],
                "snapshot_sha256": shas,
                "snapshots": [{"path": s["path"], "date": s["date"]} for s in r["snapshots"]],
            }
            articles.append(
                PreparedArticle(
                    article_no=a["article_no"],
                    fields={**fields, "content_hash": content_hash(fields)},
                    warnings=a["warnings"],
                    confidence={"band": a["confidence"], "reasons": reasons},
                )
            )
        prepared.append(
            PreparedStatute(
                number=r["number"],
                parser_version=r["parser_version"],
                title=r["header"]["title"] or f"{r['number']} sayılı Kanun",
                official_ref=official_ref(r["number"], r["header"]),
                snapshots=[{k: s[k] for k in ("path", "sha256", "date")} for s in r["snapshots"]],
                articles=articles,
                legal_status=r.get("legal_status"),
            )
        )
    return prepared


@dataclass
class _Known:
    source_id: uuid.UUID | None = None
    keys: set[Key] = field(default_factory=set)


async def _known(
    factory: async_sessionmaker[AsyncSession], numbers: list[str]
) -> dict[str, _Known]:
    """The statutes' source ids and loaded article keys, by statute number."""
    found = {n: _Known() for n in numbers}
    number = Extraction.fields["statute_number"].as_string()
    async with factory() as session:
        result = await session.execute(
            select(
                number,
                Extraction.source_id,
                Extraction.parser_version,
                Extraction.fields["article_no"].as_string(),
                Extraction.fields["snapshot_sha256"],
                Extraction.fields["content_hash"].as_string(),
            )
            .where(Extraction.parser_name == STATUTE_PARSER_NAME, number.in_(numbers))
            .order_by(Extraction.extracted_at)
        )
        for n, source_id, version, article_no, shas, digest in result:
            found[n].source_id = source_id
            found[n].keys.add((version, article_no, tuple(shas), digest))
    return found


def _key(st: PreparedStatute, a: PreparedArticle) -> Key:
    return (st.parser_version, a.article_no, tuple(st.sha256s), a.fields["content_hash"])


async def _write_statute(
    session: AsyncSession,
    st: PreparedStatute,
    pending: list[PreparedArticle],
    known: _Known,
    files: dict[str, dict[str, Any]],
    job_id: uuid.UUID,
    counts: StatuteCounts,
) -> None:
    """The files, the source (unless the statute has one), the pending extractions and the search
    chunks of their articles (text only: the embedding stays pending) of one statute, in the
    caller's transaction. `counts` is a scratch copy that the caller merges after
    the commit."""
    file_ids: list[uuid.UUID] = []
    for snap in st.snapshots:
        file_id = (
            await session.execute(
                select(IngestFile.id).where(IngestFile.sha256 == snap["sha256"]).limit(1)
            )
        ).scalar_one_or_none()
        if file_id is None:
            file_id = uuid.uuid4()
            meta = files.get(snap["sha256"], {})
            await session.execute(
                insert(IngestFile),
                {
                    "id": file_id,
                    "job_id": job_id,
                    "path": snap["path"],
                    "sha256": snap["sha256"],
                    "detected_type": meta.get("detected_type"),
                    "size": meta.get("size", 0),
                    "review_status": ReviewStatus.approved,  # a system import: no human step
                },
            )
            counts.files_new += 1
        else:
            counts.files_existing += 1
        file_ids.append(file_id)
    source_id = known.source_id
    if source_id is None:
        source_id = uuid.uuid4()
        await session.execute(
            insert(Source),
            {
                "id": source_id,
                "category": SourceCategory.statute,
                "title": st.title,
                "official_ref": st.official_ref,
                "source_rank": SourceRank.official_secondary,
                "license": License.public,
                "status": RecordStatus.analyzed,
                "legal_status": LegalStatus(st.legal_status or LegalStatus.bilinmiyor.value),
            },
        )
        counts.sources_new += 1
    await session.execute(
        insert(Extraction),
        [
            {
                "file_id": file_ids[-1],  # the newest snapshot: the text of the live version
                "source_id": source_id,
                "parser_name": STATUTE_PARSER_NAME,
                "parser_version": st.parser_version,
                "fields": a.fields,
                "confidence": a.confidence,
                "warnings": a.warnings,
            }
            for a in pending
        ],
    )
    for a in pending:  # the index follows the newest extraction
        await sync_statute_article(session, st.number, a.article_no)


async def load(
    factory: async_sessionmaker[AsyncSession],
    statutes: list[PreparedStatute],
    files: dict[str, dict[str, Any]],
    counts: StatuteCounts,
) -> uuid.UUID | None:
    """Write what is not in the database yet, one transaction per statute; a statute whose write
    fails for a database reason lands in `counts.errors` and the others go on. Returns the job id,
    or None when nothing was new."""
    known = await _known(factory, [st.number for st in statutes])
    # a status the record states reaches an existing source too (task 27b)
    await align_legal_status(
        factory,
        [
            (source_id, LegalStatus(st.legal_status))
            for st in statutes
            if st.legal_status and (source_id := known[st.number].source_id)
        ],
    )
    todo = []
    for st in statutes:
        pending = [a for a in st.articles if _key(st, a) not in known[st.number].keys]
        counts.skipped_existing += len(st.articles) - len(pending)
        if pending:
            todo.append((st, pending))
    if not todo:
        return None
    async with factory() as session:
        job = IngestJob(
            kind=IngestKind.bulk, status=IngestStatus.running, started_at=datetime.now(UTC)
        )
        session.add(job)
        await session.commit()
    for st, pending in todo:
        # Counted on a copy, merged after the commit: a rolled-back statute adds nothing.
        done = StatuteCounts()
        try:
            async with factory() as session:
                await _write_statute(session, st, pending, known[st.number], files, job.id, done)
                await session.commit()
        except DBAPIError as exc:
            if not is_row_error(exc):
                raise
            counts.errors.append({"ref": f"{st.number} sayılı Kanun", "error": error_name(exc)})
            continue
        counts.new += len(pending)
        counts.sources_new += done.sources_new
        counts.files_new += done.files_new
        counts.files_existing += done.files_existing
    return job.id


async def approve_band(
    factory: async_sessionmaker[AsyncSession],
    band: Band,
    reviewer_id: uuid.UUID,
    counts: StatuteCounts,
) -> None:
    """Approve and publish (app.kb) the newest unpublished extraction of every article in
    `band` (`publish_statute_batch`, as the bulk approval of the API). A record it refuses goes
    to `counts.publish_failed` (extraction id, reason); each has its own savepoint, so none stops
    the run. Development and tests only."""
    async with factory() as session:
        ids = (await session.execute(unpublished_statute_articles(band))).scalars().all()
        result = await publish_statute_batch(session, ids, reviewer_id, band)
        counts.published += result.published
        counts.publish_failed += [(str(i), reason) for i, reason in result.failed]
        await session.commit()


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m app.loaders.statutes", description=__doc__)
    p.add_argument("statutes", type=Path, help="statutes.jsonl of `hukuk-ingest statutes`")
    p.add_argument("--files", type=Path, help="files.jsonl of `hukuk-ingest scan` (size, type)")
    p.add_argument("--dry-run", action="store_true", help="no database: only prepare and report")
    p.add_argument("--only", nargs="+", metavar="NUMBER", help="only these statute numbers")
    p.add_argument("--report", type=Path, help="directory for load-summary.md / .json")
    p.add_argument("--approve-band", choices=list(BANDS), help="dev/test only")
    p.add_argument("--reviewer", type=uuid.UUID, help="id of an existing user, for --approve-band")
    return p


async def _load_to_db(
    args: argparse.Namespace,
    statutes: list[PreparedStatute],
    files: dict[str, dict[str, Any]],
    counts: StatuteCounts,
    start: float,
) -> dict[str, Any]:
    engine = make_engine(get_settings().database_url)
    factory = make_session_factory(engine)
    try:
        if args.approve_band:  # fail before anything is written
            async with factory() as session:
                if await session.get(AppUser, args.reviewer) is None:
                    raise SystemExit(f"no user with id {args.reviewer}")
        job_id = await load(factory, statutes, files, counts)
        if args.approve_band:
            await approve_band(factory, args.approve_band, args.reviewer, counts)
        summary = build_summary(statutes, counts, time.perf_counter() - start, dry_run=False)
        if job_id:
            await finish_job(factory, job_id, summary)
        return summary
    finally:
        await engine.dispose()


async def _run(args: argparse.Namespace) -> int:
    start = time.perf_counter()
    records, errors = read_records(args.statutes)
    if args.only:
        records, missing = only(records, args.only)
        errors += [{"ref": n, "error": "not in the statutes file"} for n in missing]
    files = read_files(args.files) if args.files else {}
    statutes = prepare(records)
    counts = StatuteCounts(errors=errors)
    if args.dry_run:
        counts.new = sum(len(st.articles) for st in statutes)
        counts.sources_new = len(statutes)
        counts.files_new = sum(len(st.snapshots) for st in statutes)
        summary = build_summary(statutes, counts, time.perf_counter() - start, dry_run=True)
    else:
        summary = await _load_to_db(args, statutes, files, counts, start)
    if args.report:
        write_report(summary, args.report)
    print(
        f"articles {summary['articles']}, new {summary['new']}, skipped {summary['skipped']}, "
        f"errors {summary['errors']}, bands {summary['bands']}, versions {summary['versions']}, "
        f"gaps {summary['gaps']}, published {summary['published']}"
    )
    for ref, reason in counts.publish_failed:
        print(f"publish_failed: {ref}: {reason}")
    return 1 if summary["errors"] else 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.approve_band and (args.dry_run or not args.reviewer):
        parser.error("--approve-band needs --reviewer and cannot be combined with --dry-run")
    return asyncio.run(_run(args))


if __name__ == "__main__":
    sys.exit(main())
