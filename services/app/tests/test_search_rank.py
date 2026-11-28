"""Full-text ranking of chunks (task 24c): weighted `tsv` (künye and title above the body),
query words, length normalization, and the 0021 migration. Real Postgres (skipped without
DATABASE_URL)."""

import asyncio
import uuid

from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from alembic import command
from app.db import make_engine
from app.search import STOP_WORDS, _query_words, _tsquery, search

Factory = async_sessionmaker[AsyncSession]


def test_question_words_and_short_parts_leave_the_query_but_numbers_stay() -> None:
    assert _tsquery("5510 102. Maddesine göre işyeri bildirgesi cezası nedir") == (
        "5510 | 102 | maddesine | işyeri | bildirgesi | cezası"
    )
    assert _query_words("Yaşlılık aylığı hak kazanma koşulları nelerdir?") == [
        "yaşlılık",
        "aylığı",
        "hak",
        "kazanma",
        "koşulları",
    ]
    assert _query_words("4857 m.18 a ve 28 mi") == ["4857", "18", "28"]
    assert _query_words("nedir? mı bu şu") == []
    assert STOP_WORDS.isdisjoint({"madde", "kanun", "ceza", "5510"})


async def _add(
    factory: Factory,
    source_id: uuid.UUID,
    *,
    ref: str | None,
    title: str,
    body: str,
    header: str | None = None,
) -> None:
    async with factory() as session:
        await session.execute(
            text(
                "INSERT INTO chunk (category, parent_kind, parent_id, source_id, kind, license, "
                "ordinal, char_start, char_end, header, text, text_hash, title, ref) "
                "VALUES ('statute', 'statute_article', gen_random_uuid(), :s, 'body', 'public', "
                "0, 0, 5, :h, :t, 'h', :ti, :r)"
            ),
            {"s": source_id, "h": header, "t": body, "ti": title, "r": ref},
        )
        await session.commit()


async def _source(factory: Factory) -> uuid.UUID:
    async with factory() as session:
        found = await session.execute(
            text(
                "INSERT INTO source (category, title, source_rank, status) "
                "VALUES ('statute', 's', 'official_primary', 'approved') RETURNING id"
            )
        )
        await session.commit()
        return uuid.UUID(str(found.scalar_one()))


async def _refs(factory: Factory, q: str) -> list[str | None]:
    async with factory() as session:
        found = await search(session, None, q=q, unreviewed_bands=())
    return [r.ref for r in found.results]


async def test_a_title_word_ranks_before_a_body_only_match(kb_factory: Factory) -> None:
    source = await _source(kb_factory)
    await _add(
        kb_factory, source, ref="9 m.1", title="Konu A", body="Fazla çalışma ücreti hakkında."
    )
    await _add(kb_factory, source, ref="9 m.2", title="Fazla çalışma", body="Başka bir konu.")
    assert await _refs(kb_factory, "fazla çalışma") == ["9 m.2", "9 m.1"]


async def test_a_question_with_the_article_number_finds_that_article_first(
    kb_factory: Factory,
) -> None:
    source = await _source(kb_factory)
    body = "İşyeri bildirgesi ve sigortalı işe giriş bildirgesi verilmesi ceza idari para."
    await _add(kb_factory, source, ref="5510 m.11", title="5510 m.11", body=body)
    await _add(kb_factory, source, ref="5510 m.12", title="5510 m.12", body=body)
    await _add(
        kb_factory,
        source,
        ref="5510 m.102",
        title="5510 m.102 · İdari para cezaları",
        body="Bildirge verilmezse ceza uygulanır.",
    )
    await _add(kb_factory, source, ref="4857 m.102", title="4857 m.102", body="Başka kanun.")
    got = await _refs(kb_factory, "5510 102. madde")
    assert got[0] == "5510 m.102"
    assert (
        "5510 m.102"
        == (await _refs(kb_factory, "5510 102. Maddesine göre işyeri bildirgesi ceza nedir"))[0]
    )


async def test_a_long_generic_chunk_does_not_beat_a_short_exact_one(kb_factory: Factory) -> None:
    source = await _source(kb_factory)
    sparse = "işçi işveren sözleşme fesih süre ücret izin iş yeri çalışma saat hafta gün " * 4
    filler = " ".join([f"{sparse} kıdem tazminatı ihbar tazminatı"] * 6)
    await _add(kb_factory, source, ref="x m.1", title="Genel", body=filler)
    await _add(
        kb_factory, source, ref="x m.2", title="Kısa", body="Kıdem tazminatı ihbar tazminatı."
    )
    assert (await _refs(kb_factory, "kıdem tazminatı ihbar tazminatı"))[0] == "x m.2"


async def test_more_matched_words_beat_one_repeated_word(kb_factory: Factory) -> None:
    source = await _source(kb_factory)
    await _add(kb_factory, source, ref="y m.1", title="A", body="işçi işçi işçi işçi işçi")
    await _add(kb_factory, source, ref="y m.2", title="B", body="işçi ücret izin")
    assert (await _refs(kb_factory, "işçi ücret izin"))[0] == "y m.2"


async def test_the_trigger_follows_ref_title_and_header(kb_factory: Factory) -> None:
    source = await _source(kb_factory)
    await _add(kb_factory, source, ref="z m.1", title="Eski", body="gövde", header="başlık")
    async with kb_factory() as session:
        await session.execute(text("UPDATE chunk SET title = 'Yeni ad', header = 'yeniüstbilgi'"))
        await session.commit()
        tsv = (await session.execute(text("SELECT tsv::text FROM chunk"))).scalar_one()
    assert "'ad':" in tsv and "'yeniustbilgi':10B" in tsv
    assert "'eski'" not in tsv


def _sql(url: str, statement: str) -> list[tuple[object, ...]]:
    async def run() -> list[tuple[object, ...]]:
        engine = make_engine(url)
        try:
            async with engine.begin() as connection:
                result = await connection.execute(text(statement))
                return [tuple(r) for r in result] if result.returns_rows else []
        finally:
            await engine.dispose()

    return asyncio.run(run())


def test_the_migration_round_trip_restores_the_old_index(
    alembic_config: Config, database_url: str
) -> None:
    command.upgrade(alembic_config, "head")
    _sql(database_url, "TRUNCATE source CASCADE")
    _sql(
        database_url,
        "WITH s AS (INSERT INTO source (category, title, source_rank, status) "
        "VALUES ('statute', 's', 'official_primary', 'approved') RETURNING id) "
        "INSERT INTO chunk (category, parent_kind, parent_id, source_id, kind, license, ordinal, "
        "char_start, char_end, text, text_hash, title, ref) SELECT 'statute', 'statute_article', "
        "gen_random_uuid(), id, 'body', 'public', 0, 0, 5, 'gövde sözü', 'h', 'Ceza', "
        "'5510 m.102' FROM s",
    )
    read = "SELECT tsv::text FROM chunk"
    new = _sql(database_url, read)[0][0]
    assert isinstance(new, str) and "'102':" in new and "'madde':" in new
    try:
        command.downgrade(alembic_config, "0020")
        old = str(_sql(database_url, read)[0][0])
        assert old == "'govde':1 'söz':2" or ("'102'" not in old and "'govde'" in old)
        assert not _sql(database_url, "SELECT 1 FROM pg_proc WHERE proname = 'chunk_tsv'")
    finally:
        command.upgrade(alembic_config, "head")
    assert _sql(database_url, read)[0][0] == new
    _sql(database_url, "TRUNCATE source CASCADE")
