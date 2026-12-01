"""The indexing command (task 14): `app.loaders.chunks.build`. Needs DATABASE_URL (CI sets it)."""

import asyncio
import json

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.loaders import statutes as statute_loader
from app.loaders.chunks import build, main
from app.loaders.statutes_report import StatuteCounts
from app.models.chunk import Chunk
from tests.conftest import STATUTES_FIXTURE, FakeEmbedder
from tests.test_chunk_index import load_decision
from tests.test_loaders_admin_acts import load_acts
from tests.test_loaders_documents import letter, regulation
from tests.test_loaders_documents import load as load_documents

Factory = async_sessionmaker[AsyncSession]


async def _load_statutes(factory: Factory) -> None:
    prepared = statute_loader.prepare([json.loads(STATUTES_FIXTURE.read_text(encoding="utf-8"))])
    await statute_loader.load(factory, prepared, {}, StatuteCounts())


async def count(factory: Factory) -> int:
    async with factory() as session:
        return await session.scalar(select(func.count()).select_from(Chunk)) or 0


async def test_dry_run_counts_and_writes_nothing(kb_factory: Factory) -> None:
    await load_decision(kb_factory)
    report = await build(kb_factory, None, dry_run=True)
    assert report.records == 1 and sum(report.chunks.values()) > 1
    assert report.estimated_tokens > 0
    assert any("dry run" in line for line in report.lines(True))
    assert await count(kb_factory) == 0


async def test_build_embeds_and_a_second_run_changes_nothing(
    kb_factory: Factory, fake_embedder: FakeEmbedder
) -> None:
    await load_decision(kb_factory)
    first = await build(kb_factory, fake_embedder, categories=("decision",))
    assert not first.failed and first.embedded_chunks == await count(kb_factory)
    calls = len(fake_embedder.calls)
    second = await build(kb_factory, fake_embedder, categories=("decision",))
    assert second.unchanged == 1 and second.embedded_chunks == 0
    assert len(fake_embedder.calls) == calls


async def test_statutes_only_and_limit(kb_factory: Factory, fake_embedder: FakeEmbedder) -> None:
    await load_decision(kb_factory)
    await _load_statutes(kb_factory)
    report = await build(kb_factory, fake_embedder, categories=("statute",), limit=1)
    assert report.records == 1
    assert {key[0] for key in report.chunks} == {"statute"}


async def test_genelge_sections_are_built_with_the_rest_and_on_their_own(
    kb_factory: Factory, fake_embedder: FakeEmbedder
) -> None:
    await load_decision(kb_factory)
    await load_acts(kb_factory)

    only = await build(kb_factory, None, categories=("admin_act",), dry_run=True)
    everything = await build(kb_factory, fake_embedder)
    second = await build(kb_factory, fake_embedder, categories=("admin_act",))

    # five sections; the repealed one has no chunk
    assert (only.records, only.empty) == (5, 1)
    assert dict(only.chunks) == {("admin_act", "analyzed", "body"): 4}
    assert everything.records == 6 and not everything.failed
    assert everything.chunks[("admin_act", "analyzed", "body")] == 4
    assert everything.embedded_chunks == await count(kb_factory)
    assert (second.records, second.unchanged, second.embedded_chunks) == (5, 5, 0)


async def test_check_searchable_exits_1_on_a_mismatch_and_fix_repairs_it(
    kb_factory: Factory, capsys: pytest.CaptureFixture[str]
) -> None:
    await load_decision(kb_factory)
    await build(kb_factory, None, categories=("decision",))
    assert await asyncio.to_thread(main, ["--check-searchable"]) == 0
    async with kb_factory() as session:
        await session.execute(update(Chunk).values(band=None))
        await session.commit()
    capsys.readouterr()
    assert await asyncio.to_thread(main, ["--check-searchable"]) == 1
    out = capsys.readouterr().out
    assert "chunks differ from the reference" in out and "decision" in out
    assert await asyncio.to_thread(main, ["--check-searchable", "--fix"]) == 0
    assert "fixed:" in capsys.readouterr().out
    assert await asyncio.to_thread(main, ["--check-searchable"]) == 0


def test_fix_needs_check_searchable() -> None:
    with pytest.raises(SystemExit):
        main(["--fix"])


async def test_document_units_are_built_by_category_and_embedded_in_batches(
    kb_factory: Factory, fake_embedder: FakeEmbedder
) -> None:
    """Task 27b: `--category regulation` builds only the yönetmelik units; `--max-embed N`
    embeds N pending chunks per run, so a large load goes in batches."""
    await load_documents(kb_factory, regulation(), letter())
    pending = await count(kb_factory)  # the loader wrote the chunks, without vectors
    letters = await build(kb_factory, None, categories=("general_letter",), dry_run=True)
    assert letters.records == 1 and {k[0] for k in letters.chunks} == {"general_letter"}

    first = await build(kb_factory, fake_embedder, categories=("regulation",), max_embed=5)
    assert first.records == 12 and first.unchanged == 12  # nothing to rebuild
    assert first.embedded_chunks == 5
    second = await build(kb_factory, fake_embedder, categories=("regulation",), max_embed=100)
    async with kb_factory() as session:
        left = await session.scalar(
            select(func.count()).select_from(Chunk).where(Chunk.embedding.is_(None))
        )
        regulation_chunks = await session.scalar(
            select(func.count()).select_from(Chunk).where(Chunk.category == "regulation")
        )
    assert second.embedded_chunks == (regulation_chunks or 0) - 5
    assert left == pending - (regulation_chunks or 0)  # the letter waits for its own run
