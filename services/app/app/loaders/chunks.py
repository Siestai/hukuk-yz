"""Build the search index (task 14): chunk the decisions, statute articles, genelge sections and
the units of yönetmelik, tebliğ and genel yazı (task 27b), embed the chunks.

    python -m app.loaders.chunks [--category decision|statute|admin_act|regulation|general_letter]
                                 [--dry-run] [--limit N] [--max-embed N]
    python -m app.loaders.chunks --check-searchable [--fix]

Per record (a decision source, a statute article, a genelge section, a document unit) the chunks
are rebuilt as
`app.chunk_index` says; then the chunks without a vector of the current model are embedded
(OpenAI, `OPENAI_API_KEY` required unless `--dry-run`). A second run finds nothing to write and
nothing to embed. `--dry-run` writes nothing and calls nothing: it counts the chunks and estimates
the tokens and the cost. `--limit N` stops after N records (and embeds only their chunks).
`--max-embed N` embeds at most N pending chunks (of `--category`, if given) and leaves the rest
for the next run: a large load goes in batches, each run taking the next N. The
review paths and the statute and genelge loaders refresh a record's chunks themselves (text only);
this command is for the first build, for the embedding of what they leave pending, for the
decisions (their loader does not index) and for a change of model or of the chunking rules.

`--check-searchable` (task 27a) builds nothing: it compares the review facts stored on every
chunk (`chunk.band`, from which `chunk.searchable` follows) with the reference logic of
`app.searchable` and prints the chunks that differ by category; `--fix` rewrites them.

Exit code 0 when done, 1 when some record or batch failed (or the check found a difference and
`--fix` was not given), 2 when the key is missing.
"""

import argparse
import asyncio
import sys
import uuid
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.chunk_index import (
    Row,
    admin_act_section_rows,
    decision_rows,
    document_unit_rows,
    embed_pending,
    review_status,
    statute_article_rows,
    sync_admin_act_section,
    sync_decision,
    sync_document_unit,
    sync_statute_article,
)
from app.db import make_engine, make_session_factory
from app.embeddings import Embedder, estimate_cost, make_embedder
from app.models.common import (
    ADMIN_ACT_PARSER_NAME,
    DOCUMENT_PARSER_NAME,
    STATUTE_PARSER_NAME,
    Extraction,
    Source,
    SourceCategory,
)
from app.searchable import check
from app.settings import get_settings
from hukuk_ingest.index.chunking import embedding_input, estimate_tokens

BATCH = 50
Category = Literal["decision", "statute", "admin_act", "regulation", "general_letter"]
CATEGORIES: tuple[Category, ...] = (
    "decision",
    "statute",
    "admin_act",
    "regulation",
    "general_letter",
)


@dataclass(frozen=True)
class Section:
    """A genelge section: the genelge's ref ("2020/8") and the section number."""

    ref: str
    section_no: str


@dataclass(frozen=True)
class DocumentUnit:
    """A unit of a yönetmelik, tebliğ or genel yazı: the document key and the unit."""

    key: str
    unit: str


# A decision source, a statute article as (statute number, article no), a genelge section, or a
# document unit.
Unit = uuid.UUID | tuple[str, str] | Section | DocumentUnit


@dataclass
class IndexReport:
    # chunks by (category, review status, kind), after the run (dry run: as they would be)
    chunks: Counter[tuple[str, str, str]] = field(default_factory=Counter)
    records: int = 0
    empty: int = 0  # records without a chunk: rejected, not indexed, no text
    unchanged: int = 0  # records whose chunks were already as wanted
    estimated_tokens: int = 0
    embedded_chunks: int = 0
    embedded_tokens: int = 0
    embed_failed: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def failed(self) -> bool:
        return bool(self.errors or self.embed_failed)

    def lines(self, dry_run: bool) -> list[str]:
        out = ["chunks (category / review status / kind):"]
        out += [
            f"  {category:9} {status:9} {kind:18} {count:>8}"
            for (category, status, kind), count in sorted(self.chunks.items())
        ]
        out.append(f"  total {sum(self.chunks.values()):>38}")
        out.append(
            f"records: {self.records} (without chunks: {self.empty}, unchanged: {self.unchanged})"
        )
        if dry_run:
            out.append(
                f"dry run, nothing written: ~{self.estimated_tokens:,} tokens to embed, "
                f"~${estimate_cost(self.estimated_tokens):.2f}"
            )
        else:
            out.append(
                f"embedded: {self.embedded_chunks} chunks, {self.embedded_tokens:,} tokens, "
                f"~${estimate_cost(self.embedded_tokens):.2f}; failed batches' chunks: "
                f"{self.embed_failed}"
            )
        out += [f"error: {e}" for e in self.errors]
        return out


def _tally(report: IndexReport, rows: Sequence[Row]) -> None:
    report.records += 1
    if not rows:
        report.empty += 1
    for row in rows:
        key = (row.category.value, review_status(row.parent_kind), row.kind.value)
        report.chunks[key] += 1
        report.estimated_tokens += estimate_tokens(embedding_input(row.header, row.text))


async def _statute_articles(session: AsyncSession) -> list[tuple[str, str]]:
    number = Extraction.fields["statute_number"].as_string()
    article_no = Extraction.fields["article_no"].as_string()
    rows = await session.execute(
        select(number, article_no)
        .where(Extraction.parser_name == STATUTE_PARSER_NAME)
        .distinct()
        .order_by(number, article_no)
    )
    return [(str(n), str(a)) for n, a in rows.all()]


async def _admin_act_sections(session: AsyncSession) -> list[Section]:
    ref = Extraction.fields["act_ref"].as_string()
    section_no = Extraction.fields["section_no"].as_string()
    rows = await session.execute(
        select(ref, section_no)
        .where(Extraction.parser_name == ADMIN_ACT_PARSER_NAME)
        .distinct()
        .order_by(ref, section_no)
    )
    return [Section(str(r), str(s)) for r, s in rows.all()]


async def _document_units(
    session: AsyncSession, categories: Sequence[Category]
) -> list[DocumentUnit]:
    key = Extraction.fields["doc_key"].as_string()
    unit = Extraction.fields["unit"].as_string()
    rows = await session.execute(
        select(key, unit)
        .join(Source, Source.id == Extraction.source_id)
        .where(
            Extraction.parser_name == DOCUMENT_PARSER_NAME,
            Source.category.in_([SourceCategory(c) for c in categories]),
        )
        .distinct()
        .order_by(key, unit)
    )
    return [DocumentUnit(str(k), str(u)) for k, u in rows.all()]


async def _record(session: AsyncSession, unit: Unit, dry_run: bool) -> tuple[list[Row], bool]:
    """The chunks of a decision source, a statute article or a genelge section, and whether the
    sync had to write them."""
    if isinstance(unit, uuid.UUID):
        if dry_run:
            return await decision_rows(session, unit), True
        result = await sync_decision(session, unit)
    elif isinstance(unit, Section):
        if dry_run:
            return await admin_act_section_rows(session, unit.ref, unit.section_no), True
        result = await sync_admin_act_section(session, unit.ref, unit.section_no)
    elif isinstance(unit, DocumentUnit):
        if dry_run:
            return await document_unit_rows(session, unit.key, unit.unit), True
        result = await sync_document_unit(session, unit.key, unit.unit)
    else:
        if dry_run:
            return await statute_article_rows(session, *unit), True
        result = await sync_statute_article(session, *unit)
    return result.rows, result.written


async def build(
    factory: async_sessionmaker[AsyncSession],
    embedder: Embedder | None,
    *,
    categories: Sequence[Category] = CATEGORIES,
    dry_run: bool = False,
    limit: int | None = None,
    max_embed: int | None = None,
) -> IndexReport:
    """Rebuild the chunks of every record of `categories` and embed what lacks a vector
    (`embedder` None: not at all; at most `max_embed` chunks). Each batch of records commits on
    its own."""
    report = IndexReport()
    async with factory() as session:
        decisions: list[uuid.UUID] = []
        if "decision" in categories:
            decisions = list(
                (
                    await session.execute(
                        select(Source.id)
                        .where(Source.category == SourceCategory.decision)
                        .order_by(Source.id)
                    )
                )
                .scalars()
                .all()
            )
        articles = await _statute_articles(session) if "statute" in categories else []
        sections = await _admin_act_sections(session) if "admin_act" in categories else []
        wanted = [c for c in categories if c in ("regulation", "general_letter")]
        documents = await _document_units(session, wanted) if wanted else []
    units: list[Unit] = [*decisions, *articles, *sections, *documents]
    if limit is not None:
        units = units[:limit]

    touched: set[uuid.UUID] = set()
    for start in range(0, len(units), BATCH):
        async with factory() as session:
            for unit in units[start : start + BATCH]:
                try:
                    async with session.begin_nested():
                        rows, written = await _record(session, unit, dry_run)
                except Exception as error:  # one record must not stop the build
                    report.errors.append(f"{unit}: {type(error).__name__}: {error}")
                    continue
                touched.update(row.source_id for row in rows)
                _tally(report, rows)
                if not (written or dry_run):
                    report.unchanged += 1
            await session.commit()

    if embedder is not None and not dry_run:
        async with factory() as session:
            embedded = await embed_pending(
                session,
                embedder,
                source_ids=list(touched) if limit is not None else None,
                categories=None
                if set(categories) == set(CATEGORIES)
                else [SourceCategory(c) for c in categories],
                limit=max_embed,
            )
        report.embedded_chunks = embedded.chunks
        report.embedded_tokens = embedded.tokens
        report.embed_failed = embedded.failed
    return report


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--category", choices=CATEGORIES, help="default: all")
    parser.add_argument("--dry-run", action="store_true", help="count and estimate, write nothing")
    parser.add_argument("--limit", type=int, help="stop after this many records")
    parser.add_argument(
        "--max-embed", type=int, help="embed at most this many pending chunks in this run"
    )
    parser.add_argument(
        "--check-searchable",
        action="store_true",
        help="compare the stored review facts of every chunk with the reference; build nothing",
    )
    parser.add_argument(
        "--fix", action="store_true", help="with --check-searchable: rewrite what differs"
    )
    return parser


async def check_searchable(factory: async_sessionmaker[AsyncSession], *, fix: bool) -> int:
    async with factory() as session:
        report = await check(session, fix=fix)
        await session.commit()
    print("\n".join(report.lines()))
    return 1 if report.total and not fix else 0


async def _run(args: argparse.Namespace) -> int:
    settings = get_settings()
    if args.check_searchable:
        engine = make_engine(settings.database_url)
        try:
            return await check_searchable(make_session_factory(engine), fix=args.fix)
        finally:
            await engine.dispose()
    embedder = None if args.dry_run else make_embedder(settings)
    if embedder is None and not args.dry_run:
        print("OPENAI_API_KEY is not set: nothing to embed with (use --dry-run to count)")
        return 2
    categories: tuple[Category, ...] = (args.category,) if args.category else CATEGORIES
    engine = make_engine(settings.database_url)
    try:
        report = await build(
            make_session_factory(engine),
            embedder,
            categories=categories,
            dry_run=args.dry_run,
            limit=args.limit,
            max_embed=args.max_embed,
        )
    finally:
        await engine.dispose()
    print("\n".join(report.lines(args.dry_run)))
    return 1 if report.failed else 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.fix and not args.check_searchable:
        parser.error("--fix goes with --check-searchable")
    return asyncio.run(_run(args))


if __name__ == "__main__":
    sys.exit(main())
