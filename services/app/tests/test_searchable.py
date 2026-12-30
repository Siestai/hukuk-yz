"""The review facts on the chunk (task 27a): `chunk.band` / `chunk.searchable` against the
reference filter of `app.searchable`, on every write path, through the migration and in the
search. The database tests are skipped when DATABASE_URL is unset; CI sets it."""

import asyncio
import dataclasses
import uuid
from collections.abc import Sequence
from datetime import date
from typing import Any

import pytest
from alembic.config import Config
from sqlalchemy import ColumnElement, or_, select, text, true, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from alembic import command
from app import search as search_module
from app.chunk_index import APPROVED_PARENTS, embed_pending, sync_decision
from app.kb import (
    approve_extraction,
    approve_statute_article,
    reject_extraction,
    reject_statute_article,
    reopen_extraction,
)
from app.loaders.decisions import load, prepare, read_rows
from app.loaders.report import LoadCounts
from app.loaders.rescore import rescore
from app.models.chunk import Chunk
from app.models.common import (
    ConfidenceBand,
    Extraction,
    IngestFile,
    Review,
    ReviewDecision,
    Source,
    SourceCategory,
)
from app.models.user import AppUser
from app.search import search
from app.searchable import check, readable, refresh_bands, unreviewed_reference
from tests.conftest import FakeEmbedder
from tests.test_chunk_index import FIXTURE
from tests.test_loaders_admin_acts import TEXT_WITHOUT_1_2, act_record, load_acts

Factory = async_sessionmaker[AsyncSession]
# Every set of bands a request can name (the last one is the test phase of task 38).
BAND_SETS: tuple[tuple[str, ...], ...] = (
    (),
    ("high",),
    ("medium",),
    ("high", "medium"),
    ("high", "medium", "low"),
)


def old_filter(bands: Sequence[str]) -> ColumnElement[bool]:
    """The readability filter of the search before task 27a."""
    readable_now: ColumnElement[bool] = Chunk.parent_kind.in_(APPROVED_PARENTS)
    return or_(readable_now, unreviewed_reference(bands)) if bands else readable_now


async def _ids(factory: Factory, *where: ColumnElement[bool]) -> set[uuid.UUID]:
    async with factory() as session:
        return set((await session.execute(select(Chunk.id).where(*where))).scalars())


async def assert_consistent(factory: Factory) -> None:
    """The stored columns give the old filter's rows for every set of bands, and the check
    finds nothing."""
    for bands in BAND_SETS:
        assert await _ids(factory, *readable(bands)) == await _ids(factory, old_filter(bands)), (
            bands
        )
    async with factory() as session:
        assert (await check(session)).total == 0


async def _decisions(factory: Factory, count: int) -> list[uuid.UUID]:
    """`count` fixture decisions loaded and indexed; their source ids, by source id."""
    rows, _, _ = read_rows(FIXTURE)
    prepared, _ = prepare(rows[:count], {})
    await load(factory, prepared, LoadCounts())
    async with factory() as session:
        ids = list(
            (
                await session.execute(
                    select(Source.id)
                    .where(Source.category == SourceCategory.decision)
                    .order_by(Source.id)
                )
            ).scalars()
        )
        for source_id in ids:
            await sync_decision(session, source_id)
        await session.commit()
    return ids


async def _extraction(factory: Factory, source_id: uuid.UUID) -> uuid.UUID:
    async with factory() as session:
        return (
            await session.execute(
                select(Extraction.id)
                .where(Extraction.source_id == source_id)
                .order_by(Extraction.extracted_at.desc())
                .limit(1)
            )
        ).scalar_one()


async def _set_band(factory: Factory, source_id: uuid.UUID, band: str) -> None:
    """A band change as a rescore writes it (with the refresh it does)."""
    async with factory() as session:
        await session.execute(
            update(Extraction)
            .where(Extraction.source_id == source_id)
            .values(confidence={"band": band, "reasons": []})
        )
        await refresh_bands(session, Chunk.source_id == source_id)
        await session.commit()


async def _reload_newer(factory: Factory, source_id: uuid.UUID) -> None:
    """The loader again over the fixture file's record of `source_id`, under a new parser
    version: the source gets a newer extraction and no chunk rebuild."""
    async with factory() as session:
        sha = (
            await session.execute(
                select(IngestFile.sha256)
                .join(Extraction, Extraction.file_id == IngestFile.id)
                .where(Extraction.source_id == source_id)
                .limit(1)
            )
        ).scalar_one()
    rows, _, _ = read_rows(FIXTURE)
    prepared, _ = prepare(rows, {})
    (record,) = [p for p in prepared if p.sha256 == sha]
    await load(factory, [dataclasses.replace(record, parser_version="99")], LoadCounts())


async def _bands(factory: Factory, **where: Any) -> set[tuple[str, ConfidenceBand | None, bool]]:
    async with factory() as session:
        stmt = select(Chunk.parent_kind, Chunk.band, Chunk.searchable)
        for name, value in where.items():
            stmt = stmt.where(getattr(Chunk, name) == value)
        return {tuple(r) for r in (await session.execute(stmt)).all()}  # type: ignore[misc]


async def mixed(
    factory: Factory, reviewer: AppUser, articles: dict[str, uuid.UUID]
) -> list[uuid.UUID]:
    """Decisions waiting in each band, approved, rejected, reopened and superseded (old chunks
    left); statute articles waiting (high, low), published and rejected (`articles`: the
    `statutes_loaded` fixture); genelge sections waiting, rejected and dropped by a
    newer load (old chunk left). Every write goes through its path. Returns the decision
    sources."""
    sources = await _decisions(factory, 7)
    for source_id, band in zip(sources[:3], ("high", "medium", "low"), strict=True):
        await _set_band(factory, source_id, band)
    async with factory() as session:
        await approve_extraction(session, await _extraction(factory, sources[3]), reviewer.id)
        await reject_extraction(session, await _extraction(factory, sources[4]), reviewer.id, "x")
        await approve_extraction(session, await _extraction(factory, sources[5]), reviewer.id)
        await session.commit()
    async with factory() as session:
        await reopen_extraction(session, await _extraction(factory, sources[5]), reviewer.id, None)
        await session.commit()
    await _reload_newer(factory, sources[6])

    async with factory() as session:
        await approve_statute_article(session, articles["18"], reviewer.id)
        await reject_statute_article(session, articles["5"], reviewer.id, "wrong text")
        await session.commit()

    await load_acts(factory)
    await load_acts(factory, act_record(TEXT_WITHOUT_1_2, sha256="b9" * 32))
    async with factory() as session:
        section = (
            await session.execute(
                select(Extraction.id)
                .where(Extraction.fields["section_no"].as_string() == "2")
                .order_by(Extraction.extracted_at.desc())
                .limit(1)
            )
        ).scalar_one()
        # no review path for a section yet: the review, and the refresh any path must do
        session.add(
            Review(extraction_id=section, reviewer_id=reviewer.id, decision=ReviewDecision.reject)
        )
        await session.flush()
        await refresh_bands(session, true())
        await session.commit()
    return sources


async def test_the_columns_equal_the_reference_on_every_kind_of_record(
    kb_factory: Factory, statutes_loaded: dict[str, uuid.UUID], reviewer: AppUser
) -> None:
    await mixed(kb_factory, reviewer, statutes_loaded)
    states = await _bands(kb_factory)
    # the fixture has each state: approved, waiting in each band, out
    assert ("decision", None, True) in states and ("statute_article", None, True) in states
    assert {b for _, b, _ in states} == {None, *ConfidenceBand}
    assert ("extraction", None, False) in states
    await assert_consistent(kb_factory)


async def test_the_migration_backfills_what_the_write_paths_keep(
    kb_factory: Factory,
    statutes_loaded: dict[str, uuid.UUID],
    reviewer: AppUser,
    alembic_config: Config,
) -> None:
    await mixed(kb_factory, reviewer, statutes_loaded)

    async def snapshot() -> set[tuple[Any, ...]]:
        async with kb_factory() as session:
            rows = await session.execute(
                text("SELECT id, band::text, searchable, ref FROM chunk ORDER BY id")
            )
            return {tuple(r) for r in rows}

    before = await snapshot()
    await asyncio.to_thread(command.downgrade, alembic_config, "0022")
    try:
        async with kb_factory() as session:
            columns = await session.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = 'chunk' AND column_name IN ('band', 'searchable')"
                )
            )
            assert columns.all() == []
    finally:
        await asyncio.to_thread(command.upgrade, alembic_config, "head")
    # Migration 0023 is frozen: its SQL still leaves a `low` genelge section out, which task 38
    # made wait. That is the only row it may get differently; the deploy step closes it.
    after = await snapshot()
    assert {row[3] for row in before ^ after} == {"2020/8 m.1.4"}
    async with kb_factory() as session:
        assert (await check(session, fix=True)).total == 1
        await session.commit()
    assert await snapshot() == before
    await assert_consistent(kb_factory)


# --- one test per write path ------------------------------------------------------------------


async def test_a_newer_decision_extraction_puts_the_chunks_of_the_older_one_out(
    kb_factory: Factory,
) -> None:
    sources = await _decisions(kb_factory, 2)
    assert {b for _, b, _ in await _bands(kb_factory, source_id=sources[1])} != {None}
    await _reload_newer(kb_factory, sources[1])
    assert await _bands(kb_factory, source_id=sources[1]) == {("extraction", None, False)}
    assert {s for _, _, s in await _bands(kb_factory, source_id=sources[0])} == {True}
    await assert_consistent(kb_factory)
    # the index rebuild brings the newer extraction's chunks, waiting
    async with kb_factory() as session:
        await sync_decision(session, sources[1])
        await session.commit()
    assert {(k, s) for k, _, s in await _bands(kb_factory, source_id=sources[1])} == {
        ("extraction", True)
    }
    await assert_consistent(kb_factory)


async def test_approving_and_rejecting_a_decision(kb_factory: Factory, reviewer: AppUser) -> None:
    approved, rejected = await _decisions(kb_factory, 2)
    async with kb_factory() as session:
        await approve_extraction(session, await _extraction(kb_factory, approved), reviewer.id)
        await reject_extraction(session, await _extraction(kb_factory, rejected), reviewer.id, "x")
        await session.commit()
    assert await _bands(kb_factory, source_id=approved) == {("decision", None, True)}
    assert await _bands(kb_factory, source_id=rejected) == set()
    await assert_consistent(kb_factory)


async def test_reopening_a_decision_brings_its_chunks_back_waiting(
    kb_factory: Factory, reviewer: AppUser
) -> None:
    (source_id,) = await _decisions(kb_factory, 1)
    await _set_band(kb_factory, source_id, "medium")
    extraction_id = await _extraction(kb_factory, source_id)
    async with kb_factory() as session:
        await approve_extraction(session, extraction_id, reviewer.id)
        await session.commit()
    async with kb_factory() as session:
        await reopen_extraction(session, extraction_id, reviewer.id, None)
        await session.commit()
    assert await _bands(kb_factory) == {("extraction", ConfidenceBand.medium, True)}
    await assert_consistent(kb_factory)


async def test_rescoring_moves_the_band_of_the_chunks(kb_factory: Factory) -> None:
    (source_id,) = await _decisions(kb_factory, 1)
    async with kb_factory() as session:
        # a stale score, as an older rule table left it
        await session.execute(update(Extraction).values(confidence={"band": "x", "reasons": []}))
        await refresh_bands(session, true())
        await session.commit()
    assert await _bands(kb_factory) == {("extraction", None, False)}
    assert sum((await rescore(kb_factory)).values()) == 1
    assert {(k, s) for k, _, s in await _bands(kb_factory, source_id=source_id)} == {
        ("extraction", True)
    }
    await assert_consistent(kb_factory)


async def test_publishing_and_rejecting_statute_articles(
    kb_factory: Factory, statutes_loaded: dict[str, uuid.UUID], reviewer: AppUser
) -> None:
    await assert_consistent(kb_factory)
    async with kb_factory() as session:
        await approve_statute_article(session, statutes_loaded["18"], reviewer.id)
        await reject_statute_article(session, statutes_loaded["5"], reviewer.id, "wrong text")
        await session.commit()
    assert await _bands(kb_factory, ref="4857 m.18") == {("statute_article", None, True)}
    assert await _bands(kb_factory, ref="4857 m.5") == set()
    assert await _bands(kb_factory, ref="4857 Ek 2") == {("extraction", ConfidenceBand.low, True)}
    await assert_consistent(kb_factory)


async def test_a_genelge_reload_puts_the_section_it_no_longer_has_out(
    kb_factory: Factory,
) -> None:
    await load_acts(kb_factory)
    assert await _bands(kb_factory, ref="2020/8 m.1.2") == {
        ("extraction", ConfidenceBand.medium, True)
    }
    # task 38: "1.4" is low and waits like the others; the request's bands decide if it is read
    assert await _bands(kb_factory, ref="2020/8 m.1.4") == {
        ("extraction", ConfidenceBand.low, True)
    }
    await load_acts(kb_factory, act_record(TEXT_WITHOUT_1_2, sha256="b9" * 32))
    assert await _bands(kb_factory, ref="2020/8 m.1.2") == {("extraction", None, False)}
    # the new load still has "1.4": its newest extraction waits in the low band
    assert await _bands(kb_factory, ref="2020/8 m.1.4") == {
        ("extraction", ConfidenceBand.low, True)
    }
    assert {s for _, _, s in await _bands(kb_factory, ref="2020/8 m.2")} == {True}
    await assert_consistent(kb_factory)


# --- the search -------------------------------------------------------------------------------


@pytest.mark.parametrize("group_by_category", [False, True])
async def test_the_search_returns_what_it_returned_with_the_old_filter(
    kb_factory: Factory,
    statutes_loaded: dict[str, uuid.UUID],
    reviewer: AppUser,
    fake_embedder: FakeEmbedder,
    monkeypatch: pytest.MonkeyPatch,
    group_by_category: bool,
) -> None:
    await mixed(kb_factory, reviewer, statutes_loaded)
    async with kb_factory() as session:
        await embed_pending(session, fake_embedder)

    async def run(bands: tuple[str, ...], q: str, as_of: date | None) -> list[Any]:
        async with kb_factory() as session:
            found = await search(
                session,
                fake_embedder,
                q=q,
                unreviewed_bands=bands,  # type: ignore[arg-type]
                as_of=as_of,
                group_by_category=group_by_category,
                limit=50,
                limits={"statute": 50, "admin_act": 50, "decision": 50},
            )
        return [r.model_dump() for r in found.results]

    cases = [
        (bands, q, as_of)
        for bands in BAND_SETS[:4]
        for q in ("işe iade kıdem", "Madde metin metni", "bildirge idari para cezaları işlem")
        for as_of in (None, date(2017, 6, 1), date(2026, 1, 1))
    ]
    new = [await run(*case) for case in cases]
    monkeypatch.setattr(search_module, "readable", lambda bands: [old_filter(bands)])
    old = [await run(*case) for case in cases]
    assert new == old
    assert sum(len(r) for r in new) > len(cases)  # the cases find something


# --- the check --------------------------------------------------------------------------------


async def test_the_check_finds_and_fixes_an_injected_mismatch(
    kb_factory: Factory, statutes_loaded: dict[str, uuid.UUID], reviewer: AppUser
) -> None:
    await mixed(kb_factory, reviewer, statutes_loaded)
    async with kb_factory() as session:
        await session.execute(
            update(Chunk).where(Chunk.parent_kind == "decision").values(band=ConfidenceBand.high)
        )
        await session.execute(
            update(Chunk)
            .where(Chunk.category == SourceCategory.statute, Chunk.band == ConfidenceBand.high)
            .values(band=None)
        )
        await session.commit()
    async with kb_factory() as session:
        report = await check(session)
    assert set(report.mismatches) == {("decision", "high", "-"), ("statute", "-", "high")}
    assert any("decision" in line for line in report.lines())
    async with kb_factory() as session:
        fixed = await check(session, fix=True)
        await session.commit()
    assert fixed.fixed == fixed.total == report.total
    await assert_consistent(kb_factory)
