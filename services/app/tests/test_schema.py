"""Schema tests against a real Postgres (skipped when DATABASE_URL is unset; CI sets it)."""

import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from alembic.config import Config
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession, async_sessionmaker

from alembic import command
from app.db import make_engine
from app.loaders.decisions import load, prepare, read_rows
from app.loaders.report import LoadCounts
from app.models.common import Base, Extraction, Review

DECISION_LIVE_INDEX = "uq_decision_court_bam_region_chamber_esas_no_karar_no_live"
DECISIONS_FIXTURE = Path(__file__).parent / "fixtures" / "decisions_fixture.jsonl"
HALF_VECTOR = "[" + ",".join(["0.5"] * 1024) + "]"


@pytest.fixture
async def conn(database_url: str, migrated: None) -> AsyncIterator[AsyncConnection]:
    engine = make_engine(database_url)
    async with engine.connect() as connection:
        yield connection
        await connection.rollback()  # every test leaves the database untouched
    await engine.dispose()


async def _table_names(engine: AsyncEngine) -> set[str]:
    async with engine.connect() as connection:
        rows = await connection.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        )
        return {row[0] for row in rows}


def _turn_columns(url: str) -> set[str]:
    async def run() -> set[str]:
        engine = make_engine(url)
        try:
            async with engine.connect() as connection:
                rows = await connection.execute(
                    text(
                        "SELECT column_name FROM information_schema.columns "
                        "WHERE table_name = 'chat_turn'"
                    )
                )
                return {row[0] for row in rows}
        finally:
            await engine.dispose()

    return asyncio.run(run())


def _tables(url: str) -> set[str]:
    async def run() -> set[str]:
        engine = make_engine(url)
        try:
            return await _table_names(engine)
        finally:
            await engine.dispose()

    return asyncio.run(run())


def _columns(url: str, table: str) -> set[str]:
    async def run() -> set[str]:
        engine = make_engine(url)
        try:
            async with engine.connect() as connection:
                rows = await connection.execute(
                    text(
                        "SELECT column_name FROM information_schema.columns WHERE table_name = :t"
                    ),
                    {"t": table},
                )
                return {row[0] for row in rows}
        finally:
            await engine.dispose()

    return asyncio.run(run())


def test_the_statute_evidence_migration_downgrades_to_0007(
    alembic_config: Config, database_url: str
) -> None:
    new = {"evidence", "confidence", "warnings", "footnotes"}
    command.upgrade(alembic_config, "head")
    assert new <= _columns(database_url, "statute_article_version")
    command.downgrade(alembic_config, "0007")
    assert not new & _columns(database_url, "statute_article_version")
    command.upgrade(alembic_config, "head")
    assert new <= _columns(database_url, "statute_article_version")


def test_the_reopen_migration_downgrades_to_0008(alembic_config: Config, database_url: str) -> None:
    def labels() -> set[str]:
        async def run() -> set[str]:
            engine = make_engine(database_url)
            try:
                async with engine.connect() as conn:
                    rows = await conn.execute(
                        text("SELECT unnest(enum_range(NULL::review_decision))::text")
                    )
                    return {row[0] for row in rows}
            finally:
                await engine.dispose()

        return asyncio.run(run())

    command.upgrade(alembic_config, "head")
    assert "reopen" in labels()
    command.downgrade(alembic_config, "0008")
    assert labels() == {"approve", "edit", "reject"}
    command.upgrade(alembic_config, "head")
    assert "reopen" in labels()


def test_the_gorus_migration_downgrades_to_0010(alembic_config: Config, database_url: str) -> None:
    async def run(sql: str) -> list[str]:
        engine = make_engine(database_url)
        try:
            async with engine.begin() as conn:
                return [str(row[0]) for row in await conn.execute(text(sql))]
        finally:
            await engine.dispose()

    def labels() -> list[str]:
        return asyncio.run(run("SELECT unnest(enum_range(NULL::document_type))::text"))

    command.upgrade(alembic_config, "head")
    assert "gorus" in labels()
    try:
        asyncio.run(
            run(
                "WITH job AS (INSERT INTO ingest_job (kind, status) VALUES ('bulk', 'running') "
                "RETURNING id) INSERT INTO ingest_file "
                "(job_id, path, sha256, size, doc_type, review_status) "
                "SELECT id, 'Mevzuat/Gorus/a.pdf', 'x', 1, 'gorus', 'approved' FROM job RETURNING 1"
            )
        )
        command.downgrade(alembic_config, "0010")
        assert "gorus" not in labels()
        assert asyncio.run(run("SELECT doc_type::text FROM ingest_file")) == ["diger"]
        command.upgrade(alembic_config, "head")
        assert "gorus" in labels()
    finally:
        command.upgrade(alembic_config, "head")
        asyncio.run(run("DELETE FROM ingest_file RETURNING 1"))
        asyncio.run(run("DELETE FROM ingest_job RETURNING 1"))


def test_the_review_migration_keeps_old_rows_approved_and_downgrades_to_0011(
    alembic_config: Config, database_url: str
) -> None:
    async def run(sql: str) -> list[str]:
        engine = make_engine(database_url)
        try:
            async with engine.begin() as conn:
                return [str(row[0]) for row in await conn.execute(text(sql))]
        finally:
            await engine.dispose()

    insert = (
        "WITH job AS (INSERT INTO ingest_job (kind, status) VALUES ('bulk', 'running') "
        "RETURNING id) INSERT INTO ingest_file (job_id, path, sha256, size) "
        "SELECT id, 'a.pdf', 'x', 1 FROM job RETURNING 1"
    )
    command.downgrade(alembic_config, "0011")  # the fixture migrated to head
    try:
        asyncio.run(run(insert))
        command.upgrade(alembic_config, "head")
        # The row that existed before the migration is approved; an insert that does not name
        # the status fails (no default).
        assert asyncio.run(run("SELECT review_status::text FROM ingest_file")) == ["approved"]
        with pytest.raises(IntegrityError, match="review_status"):
            asyncio.run(run(insert))
        command.downgrade(alembic_config, "0011")
        assert "file_deletion" not in _tables(database_url)
        command.upgrade(alembic_config, "head")
        assert "file_deletion" in _tables(database_url)
    finally:
        command.upgrade(alembic_config, "head")
        asyncio.run(run("DELETE FROM ingest_file RETURNING 1"))
        asyncio.run(run("DELETE FROM ingest_job RETURNING 1"))


def test_the_user_role_migration_downgrades_to_0014_unless_a_user_account_exists(
    alembic_config: Config, database_url: str
) -> None:
    async def run(sql: str) -> list[str]:
        engine = make_engine(database_url)
        try:
            async with engine.begin() as conn:
                return [str(row[0]) for row in await conn.execute(text(sql))]
        finally:
            await engine.dispose()

    labels = "SELECT unnest(enum_range(NULL::user_role))::text"
    command.upgrade(alembic_config, "head")
    assert "user" in asyncio.run(run(labels))
    command.downgrade(alembic_config, "0014")
    assert sorted(asyncio.run(run(labels))) == ["admin", "reviewer"]
    command.upgrade(alembic_config, "head")
    asyncio.run(
        run(
            "INSERT INTO app_user (email, display_name, role, password_hash) "
            "VALUES ('u@x.test', 'u', 'user', 'x') RETURNING 1"
        )
    )
    try:
        with pytest.raises(RuntimeError, match="role 'user'"):
            command.downgrade(alembic_config, "0014")
    finally:
        asyncio.run(run("DELETE FROM app_user WHERE email = 'u@x.test' RETURNING 1"))
        command.upgrade(alembic_config, "head")
    assert "user" in asyncio.run(run(labels))


def test_the_pin_migration_shortens_only_titles_over_48_characters_and_downgrades_to_0019(
    alembic_config: Config, database_url: str
) -> None:
    long = "Kamu görevlisinin ölüm toptan ödemesi, 01.09.2026 tarihinden sonra"
    exact = "a" * 20 + " " + "b" * 27

    async def run(sql: str) -> list[Any]:
        engine = make_engine(database_url)
        try:
            async with engine.begin() as conn:
                return [tuple(row) for row in await conn.execute(text(sql))]
        finally:
            await engine.dispose()

    command.upgrade(alembic_config, "head")
    command.downgrade(alembic_config, "0019")
    cols = (
        "SELECT column_name FROM information_schema.columns WHERE table_name = 'chat_conversation'"
    )
    assert ("pinned_at",) not in asyncio.run(run(cols))
    asyncio.run(
        run(
            "INSERT INTO app_user (email, display_name, role, password_hash) "
            "VALUES ('pin@x.test', 'p', 'user', 'x') RETURNING 1"
        )
    )
    for title in (long, exact, ""):
        asyncio.run(
            run(
                "INSERT INTO chat_conversation (user_id, title, created_at, updated_at) "
                f"SELECT id, '{title}', now(), now() FROM app_user WHERE email = 'pin@x.test' "
                "RETURNING 1"
            )
        )
    try:
        command.upgrade(alembic_config, "head")
        titles = {r[0] for r in asyncio.run(run("SELECT title FROM chat_conversation"))}
        assert titles == {"Kamu görevlisinin ölüm toptan ödemesi", exact, ""}
        assert ("pinned_at",) in asyncio.run(run(cols))
    finally:
        asyncio.run(run("DELETE FROM chat_conversation RETURNING 1"))
        asyncio.run(run("DELETE FROM app_user WHERE email = 'pin@x.test' RETURNING 1"))


def test_upgrade_downgrade_upgrade(alembic_config: Config, database_url: str) -> None:
    expected = set(Base.metadata.tables)

    command.upgrade(alembic_config, "head")
    assert expected <= _tables(database_url)

    command.downgrade(alembic_config, "base")
    assert not expected & _tables(database_url)

    command.upgrade(alembic_config, "head")
    assert expected <= _tables(database_url)


def test_the_login_attempt_migration_downgrades_to_0006(
    alembic_config: Config, database_url: str
) -> None:
    command.upgrade(alembic_config, "head")
    assert "login_attempt" in _tables(database_url)
    command.downgrade(alembic_config, "0006")
    tables = _tables(database_url)
    assert "login_attempt" not in tables
    assert {"app_user", "user_session"} <= tables
    command.upgrade(alembic_config, "head")
    assert "login_attempt" in _tables(database_url)


def test_the_waitlist_migration_downgrades_to_0025_and_drops_its_enums(
    alembic_config: Config, database_url: str
) -> None:
    command.upgrade(alembic_config, "head")
    assert "waitlist_entry" in _tables(database_url)
    command.downgrade(alembic_config, "0025")
    assert "waitlist_entry" not in _tables(database_url)
    command.upgrade(alembic_config, "head")
    assert "waitlist_entry" in _tables(database_url)


async def test_waitlist_entry_rejects_a_duplicate_email_and_an_unknown_label(
    conn: AsyncConnection,
) -> None:
    insert = (
        "INSERT INTO waitlist_entry (full_name, email, profession, city, consent_version, "
        "consented_at) VALUES ('A B', :email, :profession, 'Ankara', 'v1', now())"
    )
    await conn.execute(text(insert), {"email": "a@x.test", "profession": "avukat"})
    with pytest.raises(IntegrityError):
        await conn.execute(text(insert), {"email": "a@x.test", "profession": "avukat"})
    await conn.rollback()
    with pytest.raises(DBAPIError):
        await conn.execute(text(insert), {"email": "b@x.test", "profession": "doktor"})


def test_the_user_invite_migration_downgrades_to_0026(
    alembic_config: Config, database_url: str
) -> None:
    command.upgrade(alembic_config, "head")
    assert "user_invite" in _tables(database_url)
    command.downgrade(alembic_config, "0026")
    assert "user_invite" not in _tables(database_url)
    command.upgrade(alembic_config, "head")
    assert "user_invite" in _tables(database_url)


async def test_user_invite_rejects_a_duplicate_token_hash_and_an_unknown_user(
    conn: AsyncConnection,
) -> None:
    admin = (
        await conn.execute(
            text(
                "INSERT INTO app_user (email, display_name, role, password_hash) "
                "VALUES ('a@x.test', 'A', 'admin', 'x') RETURNING id"
            )
        )
    ).scalar_one()
    insert = (
        "INSERT INTO user_invite (user_id, token_hash, created_by, expires_at) "
        "VALUES (:user, :hash, :admin, now())"
    )
    await conn.execute(text(insert), {"user": admin, "hash": "h1", "admin": admin})
    with pytest.raises(IntegrityError):
        await conn.execute(text(insert), {"user": admin, "hash": "h1", "admin": admin})
    await conn.rollback()
    with pytest.raises(IntegrityError):
        await conn.execute(text(insert), {"user": uuid.uuid4(), "hash": "h2", "admin": admin})
    await conn.rollback()


async def test_login_attempt_is_indexed_for_the_limit_lookups_and_the_prune(
    conn: AsyncConnection,
) -> None:
    names = set(
        await conn.scalars(
            text("SELECT indexname FROM pg_indexes WHERE tablename = 'login_attempt'")
        )
    )
    assert {
        "ix_login_attempt_email_attempted_at",
        "ix_login_attempt_ip_attempted_at",
        "ix_login_attempt_attempted_at",
    } <= names


def test_alembic_check_has_no_drift(alembic_config: Config, migrated: None) -> None:
    command.check(alembic_config)  # raises CommandError when models and migration differ


async def _load_fixture(factory: async_sessionmaker[AsyncSession]) -> None:
    rows, _, _ = read_rows(DECISIONS_FIXTURE)
    prepared, _ = prepare(rows, {})
    await load(factory, prepared, LoadCounts())


async def test_the_reviewer_fk_migration_runs_over_legacy_reviews(
    kb_factory: async_sessionmaker[AsyncSession], alembic_config: Config
) -> None:
    await _load_fixture(kb_factory)
    async with kb_factory() as session:
        extraction_id = (await session.execute(select(Extraction.id).limit(1))).scalar_one()
    await asyncio.to_thread(command.downgrade, alembic_config, "0005")
    try:
        async with kb_factory() as session:  # what the task 05 CLI wrote: a reviewer, no user
            await session.execute(
                text(
                    "INSERT INTO review (extraction_id, reviewer_id, decision) "
                    "VALUES (:e, :r, 'approve')"
                ),
                {"e": extraction_id, "r": uuid.uuid4()},
            )
            await session.commit()
    finally:
        await asyncio.to_thread(command.upgrade, alembic_config, "head")
    async with kb_factory() as session:
        assert (await session.execute(select(func.count()).select_from(Review))).scalar_one() == 1
        validated = (
            await session.execute(
                text(
                    "SELECT convalidated FROM pg_constraint "
                    "WHERE conname = 'fk_review_reviewer_id_app_user'"
                )
            )
        ).scalar_one()
    assert validated is False


async def test_the_queue_columns_of_extraction_follow_fields(
    kb_factory: async_sessionmaker[AsyncSession],
) -> None:
    await _load_fixture(kb_factory)
    async with kb_factory() as session:
        extraction = (
            await session.execute(
                select(Extraction).where(Extraction.fields["journal_page"].as_integer() == 11)
            )
        ).scalar_one()
        fields = extraction.fields
        assert (extraction.court, extraction.chamber, extraction.esas_no) == (
            fields["court"],
            fields["chamber"],
            fields["esas_no"],
        )
        assert (extraction.karar_no, extraction.decision_date, extraction.journal_issue) == (
            fields["karar_no"],
            fields["decision_date"],
            fields["journal_issue"],
        )
        assert extraction.duplicate_group == fields.get("duplicate_group")
        assert (extraction.duplicate_key is None) == ("duplicate_group" not in fields)

        await session.execute(
            text(
                "UPDATE extraction SET fields = fields || "
                '\'{"court": "aym", "journal_issue": 7}\' WHERE id = :id'
            ),
            {"id": extraction.id},
        )
        await session.refresh(extraction)
        assert (extraction.court, extraction.journal_issue) == ("aym", 7)


def _uuid(value: object) -> uuid.UUID:
    assert isinstance(value, uuid.UUID)
    return value


async def _source(conn: AsyncConnection, category: str = "statute") -> uuid.UUID:
    result = await conn.execute(
        text(
            f"INSERT INTO source (category, title, source_rank) "
            f"VALUES ('{category}', 't', 'official_primary') RETURNING id"
        )
    )
    return _uuid(result.scalar_one())


async def _article(conn: AsyncConnection, source_id: uuid.UUID) -> uuid.UUID:
    statute = (
        await conn.execute(
            text(
                "INSERT INTO statute (source_id, number, kind, full_title) "
                "VALUES (:s, '4857', 'kanun', 'İş Kanunu') RETURNING id"
            ),
            {"s": source_id},
        )
    ).scalar_one()
    article = await conn.execute(
        text(
            "INSERT INTO statute_article (statute_id, article_no, ordinal) "
            "VALUES (:st, '18', 18) RETURNING id"
        ),
        {"st": statute},
    )
    return _uuid(article.scalar_one())


async def _version(
    conn: AsyncConnection,
    source_id: uuid.UUID,
    article_id: uuid.UUID,
    valid_from: date,
    valid_to: date | None,
    superseded: bool = False,
) -> None:
    await conn.execute(
        text(
            "INSERT INTO statute_article_version "
            "(article_id, text, valid_from, valid_to, change_kind, source_id, superseded_at) "
            "VALUES (:a, 'x', :f, :t, 'original', :s, "
            "CASE WHEN :sup THEN now() END)"
        ),
        {"a": article_id, "f": valid_from, "t": valid_to, "s": source_id, "sup": superseded},
    )


async def test_overlapping_live_versions_are_rejected(conn: AsyncConnection) -> None:
    source_id = await _source(conn)
    article_id = await _article(conn, source_id)
    await _version(conn, source_id, article_id, date(2019, 1, 1), date(2020, 1, 1))

    with pytest.raises(IntegrityError, match="ex_statute_article_version_no_overlap"):
        async with conn.begin_nested():
            await _version(conn, source_id, article_id, date(2019, 6, 1), None)


async def test_adjacent_and_superseded_versions_are_allowed(conn: AsyncConnection) -> None:
    source_id = await _source(conn)
    article_id = await _article(conn, source_id)
    await _version(conn, source_id, article_id, date(2019, 1, 1), date(2020, 1, 1))
    # valid_to is exclusive: the next version may start on that very day
    await _version(conn, source_id, article_id, date(2020, 1, 1), None)
    # superseded history may overlap anything
    await _version(conn, source_id, article_id, date(2019, 6, 1), None, superseded=True)


async def test_a_version_has_empty_evidence_by_default_and_a_known_confidence_band(
    conn: AsyncConnection,
) -> None:
    source_id = await _source(conn)
    article_id = await _article(conn, source_id)
    await _version(conn, source_id, article_id, date(2019, 1, 1), None)
    row = (
        await conn.execute(
            text("SELECT evidence, confidence, warnings, footnotes FROM statute_article_version")
        )
    ).one()
    assert (row.evidence, row.confidence, row.warnings, row.footnotes) == ({}, None, [], [])
    with pytest.raises(IntegrityError, match="ck_statute_article_version_confidence"):
        async with conn.begin_nested():
            await conn.execute(text("UPDATE statute_article_version SET confidence = 'certain'"))
    await conn.execute(text("UPDATE statute_article_version SET confidence = 'low'"))


async def test_valid_range_check(conn: AsyncConnection) -> None:
    source_id = await _source(conn)
    article_id = await _article(conn, source_id)
    with pytest.raises(IntegrityError, match="ck_statute_article_version_valid_range"):
        async with conn.begin_nested():
            await _version(conn, source_id, article_id, date(2020, 1, 1), date(2019, 1, 1))


async def test_valid_range_check_is_strict(conn: AsyncConnection) -> None:
    # from = to is an empty [from, to) range: it would dodge the EXCLUDE and never be found
    source_id = await _source(conn)
    article_id = await _article(conn, source_id)
    with pytest.raises(IntegrityError, match="ck_statute_article_version_valid_range"):
        async with conn.begin_nested():
            await _version(conn, source_id, article_id, date(2020, 1, 1), date(2020, 1, 1))


async def _decision(
    conn: AsyncConnection, source_id: uuid.UUID, superseded: bool = False
) -> uuid.UUID:
    result = await conn.execute(
        text(
            "INSERT INTO decision (court, court_level, chamber, esas_no, karar_no, "
            "text_completeness, full_text, source_id, superseded_at) "
            "VALUES ('yargitay', 'daire', '9. HD', '2017/16188', '2018/1234', 'full', "
            "'Kıdem tazminatı davası', :s, CASE WHEN :sup THEN now() END) RETURNING id"
        ),
        {"s": source_id, "sup": superseded},
    )
    return _uuid(result.scalar_one())


async def _hgk_decision(conn: AsyncConnection, source_id: uuid.UUID) -> None:
    # chamber omitted on purpose: HGK has none, the column default ('') applies
    await conn.execute(
        text(
            "INSERT INTO decision (court, court_level, esas_no, karar_no, text_completeness, "
            "source_id) VALUES ('yargitay', 'hgk_iddk', '2017/9-100', '2018/200', 'full', :s)"
        ),
        {"s": source_id},
    )


async def test_decision_unique_partial(conn: AsyncConnection) -> None:
    source_id = await _source(conn, "decision")
    first = await _decision(conn, source_id)

    with pytest.raises(IntegrityError, match=DECISION_LIVE_INDEX):
        async with conn.begin_nested():
            await _decision(conn, source_id)

    # once the first record is superseded, the same E/K may be recorded again
    await conn.execute(
        text("UPDATE decision SET superseded_at = now() WHERE id = :i"), {"i": first}
    )
    await _decision(conn, source_id)
    # and superseded rows never collide with each other
    await _decision(conn, source_id, superseded=True)
    await _decision(conn, source_id, superseded=True)


async def test_chamberless_duplicate_is_rejected(conn: AsyncConnection) -> None:
    # chamber is NOT NULL DEFAULT '', so HGK rows (no chamber) collide like any other
    source_id = await _source(conn, "decision")
    await _hgk_decision(conn, source_id)
    with pytest.raises(IntegrityError, match=DECISION_LIVE_INDEX):
        async with conn.begin_nested():
            await _hgk_decision(conn, source_id)


async def _bam_decision(conn: AsyncConnection, source_id: uuid.UUID, region: str) -> None:
    await conn.execute(
        text(
            "INSERT INTO decision (court, court_level, chamber, bam_region, esas_no, karar_no, "
            "text_completeness, source_id) VALUES ('bam', 'bam_bim', '12. HD', :r, "
            "'2020/100', '2021/200', 'full', :s)"
        ),
        {"r": region, "s": source_id},
    )


async def test_same_chamber_and_numbers_in_different_bam_regions_coexist(
    conn: AsyncConnection,
) -> None:
    source_id = await _source(conn, "decision")
    await _bam_decision(conn, source_id, "İstanbul")
    await _bam_decision(conn, source_id, "Ankara")


async def test_same_bam_region_collides(conn: AsyncConnection) -> None:
    source_id = await _source(conn, "decision")
    await _bam_decision(conn, source_id, "İstanbul")
    with pytest.raises(IntegrityError, match=DECISION_LIVE_INDEX):
        async with conn.begin_nested():
            await _bam_decision(conn, source_id, "İstanbul")


async def test_statute_kind_number_is_unique(conn: AsyncConnection) -> None:
    source_id = await _source(conn)
    await _article(conn, source_id)  # creates statute kanun/4857
    with pytest.raises(IntegrityError, match="uq_statute_kind_number"):
        async with conn.begin_nested():
            await _article(conn, source_id)


async def test_decision_defaults_and_tsv_trigger(conn: AsyncConnection) -> None:
    source_id = await _source(conn, "decision")
    decision_id = await _decision(conn, source_id)
    row = (
        await conn.execute(
            text(
                "SELECT verification, tsv @@ plainto_tsquery('turkish_unaccent', 'Tazminati') "
                "FROM decision WHERE id = :i"
            ),
            {"i": decision_id},
        )
    ).one()
    assert row[0] == "unverified"
    assert row[1] is True


async def test_chunk_embedding_roundtrip(conn: AsyncConnection) -> None:
    source_id = await _source(conn, "decision")
    await conn.execute(
        text(
            "INSERT INTO chunk (category, parent_kind, parent_id, source_id, kind, license, "
            "ordinal, char_start, char_end, text, text_hash, title, embedding, embedding_model) "
            "VALUES ('decision', 'decision', gen_random_uuid(), :s, 'body', 'public', 0, 0, 5, "
            "'hello', 'h', 't', CAST(:e AS vector), 'test-model')"
        ),
        {"e": HALF_VECTOR, "s": source_id},
    )
    row = (
        await conn.execute(
            text("SELECT vector_dims(embedding), tsv IS NOT NULL FROM chunk WHERE text = 'hello'")
        )
    ).one()
    assert row[0] == 1024
    assert row[1] is True


def test_chat_migration_round_trip(alembic_config: Config, database_url: str) -> None:
    command.upgrade(alembic_config, "head")
    expected = {"chat_conversation", "chat_turn", "chat_feedback"}
    assert expected <= _tables(database_url)
    command.downgrade(alembic_config, "0015")
    assert not expected & _tables(database_url)
    command.upgrade(alembic_config, "head")
    assert expected <= _tables(database_url)


def test_chat_turn_request_id_migration_round_trip(
    alembic_config: Config, database_url: str
) -> None:
    command.upgrade(alembic_config, "head")
    assert "request_id" in _turn_columns(database_url)
    command.downgrade(alembic_config, "0017")
    assert "request_id" not in _turn_columns(database_url)
    command.upgrade(alembic_config, "head")
    assert "request_id" in _turn_columns(database_url)


async def test_chat_turn_request_id_is_unique_within_a_conversation(
    conn: AsyncConnection,
) -> None:
    user_id, request_id = uuid.uuid4(), uuid.uuid4()
    first, second = uuid.uuid4(), uuid.uuid4()
    await conn.execute(
        text(
            "INSERT INTO app_user (id,email,display_name,role,password_hash) "
            "VALUES (:id,'chat-request@example.test','Synthetic','user','x')"
        ),
        {"id": user_id},
    )
    for conversation_id in (first, second):
        await conn.execute(
            text(
                "INSERT INTO chat_conversation (id,user_id,title,created_at,updated_at) "
                "VALUES (:id,:user,'',now(),now())"
            ),
            {"id": conversation_id, "user": user_id},
        )
    insert = text(
        "INSERT INTO chat_turn (conversation_id,request_id,role,mode,payload,created_at) "
        "VALUES (:conversation,:request,'user','short','{}',now())"
    )
    for conversation_id in (first, second):
        await conn.execute(insert, {"conversation": conversation_id, "request": request_id})
    for _ in range(2):  # no request id: any number of turns
        await conn.execute(insert, {"conversation": first, "request": None})
    async with conn.begin_nested() as savepoint:
        with pytest.raises(IntegrityError):
            await conn.execute(insert, {"conversation": first, "request": request_id})
        await savepoint.rollback()


async def test_chat_constraints_reject_invalid_rows(conn: AsyncConnection) -> None:
    user_id, conversation_id = uuid.uuid4(), uuid.uuid4()
    await conn.execute(
        text(
            "INSERT INTO app_user (id,email,display_name,role,password_hash) "
            "VALUES (:id,'chat-schema@example.test','Synthetic','user','x')"
        ),
        {"id": user_id},
    )
    await conn.execute(
        text(
            "INSERT INTO chat_conversation (id,user_id,title,created_at,updated_at) "
            "VALUES (:id,:user,'',now(),now())"
        ),
        {"id": conversation_id, "user": user_id},
    )
    for role, mode in (("system", "short"), ("user", "invalid")):
        async with conn.begin_nested() as savepoint:
            with pytest.raises(IntegrityError):
                await conn.execute(
                    text(
                        "INSERT INTO chat_turn (conversation_id,role,mode,payload,created_at) "
                        "VALUES (:id,:role,:mode,'{}',now())"
                    ),
                    {"id": conversation_id, "role": role, "mode": mode},
                )
            await savepoint.rollback()


def test_the_journal_scan_migration_rejects_bad_rows_and_downgrades_to_0018(
    alembic_config: Config, database_url: str
) -> None:
    async def run(sql: str) -> list[Any]:
        engine = make_engine(database_url)
        try:
            async with engine.begin() as conn:
                return list((await conn.execute(text(sql))).all())
        finally:
            await engine.dispose()

    insert = (
        "INSERT INTO journal_scan (job_id, trigger, started_at, status) "
        "SELECT id, '{trigger}', now(), '{status}' FROM ingest_job RETURNING 1"
    )
    command.upgrade(alembic_config, "head")
    try:
        asyncio.run(
            run("INSERT INTO ingest_job (kind, status) VALUES ('crawl', 'running') RETURNING 1")
        )
        asyncio.run(run(insert.format(trigger="schedule", status="running")))
        defaults = asyncio.run(
            run("SELECT new_issues, discovered, errors, report FROM journal_scan")
        )
        assert [tuple(r) for r in defaults] == [([], 0, 0, {})]
        for trigger, status in (("cron", "running"), ("schedule", "skipped")):
            with pytest.raises(IntegrityError):
                asyncio.run(run(insert.format(trigger=trigger, status=status)))
        command.downgrade(alembic_config, "0018")
        assert asyncio.run(run("SELECT to_regclass('journal_scan')")) == [(None,)]
    finally:
        command.upgrade(alembic_config, "head")
        asyncio.run(run("DELETE FROM journal_scan RETURNING 1"))
        asyncio.run(run("DELETE FROM ingest_job RETURNING 1"))


def _sql(url: str, statement: str) -> list[tuple[Any, ...]]:
    async def run() -> list[tuple[Any, ...]]:
        engine = make_engine(url)
        try:
            async with engine.begin() as connection:
                result = await connection.execute(text(statement))
                return [tuple(r) for r in result] if result.returns_rows else []
        finally:
            await engine.dispose()

    return asyncio.run(run())


def test_the_chunk_tsv_migration_recomputes_in_batches_and_downgrades_to_0020(
    alembic_config: Config, database_url: str
) -> None:
    # More rows than one batch (5000), so the loop crosses a batch boundary.
    rows = 5003
    command.upgrade(alembic_config, "head")
    _sql(database_url, "TRUNCATE source CASCADE")
    _sql(
        database_url,
        "WITH s AS (INSERT INTO source (category, title, source_rank, status) "
        "VALUES ('statute', 's', 'official_primary', 'approved') RETURNING id) "
        "INSERT INTO chunk (category, parent_kind, parent_id, source_id, kind, license, ordinal, "
        "char_start, char_end, text, text_hash, title, ref) SELECT 'statute', 'statute_article', "
        f"gen_random_uuid(), s.id, 'body', 'public', g, 0, 5, 'gövde sözü', 'h' || g, 'Ceza', "
        f"'5510 m.102' FROM s, generate_series(1, {rows}) AS g",
    )
    new = "'102':6A '5510':1A,4A 'ceza':3A,7A 'govde':8 'm.102':2A 'madde':5A 'soz':9"
    old = "'govde':1 'soz':2"

    def count(tsv: str) -> list[tuple[Any, ...]]:
        # Escaped colons: a tsvector literal's ":6A" must not be read as a bind parameter.
        literal = tsv.replace("'", "''").replace(":", "\\:")
        return _sql(database_url, f"SELECT count(*) FROM chunk WHERE tsv::text = '{literal}'")

    try:
        assert count(new) == [(rows,)]
        command.downgrade(alembic_config, "0020")
        assert count(old) == [(rows,)]
        assert not _sql(database_url, "SELECT 1 FROM pg_proc WHERE proname = 'chunk_tsv'")
        # The old trigger follows the text only.
        _sql(database_url, "UPDATE chunk SET text = 'başka söz' WHERE ordinal = 1")
        assert _sql(database_url, "SELECT tsv::text FROM chunk WHERE ordinal = 1") == [
            ("'baska':1 'soz':2",)
        ]
    finally:
        command.upgrade(alembic_config, "head")
    # The row edited under the old trigger is recomputed too: new weights, its new body.
    assert count(new) == [(rows - 1,)]
    assert _sql(database_url, "SELECT tsv::text FROM chunk WHERE ordinal = 1") == [
        ("'102':6A '5510':1A,4A 'baska':8 'ceza':3A,7A 'm.102':2A 'madde':5A 'soz':9",)
    ]
    _sql(database_url, "TRUNCATE source CASCADE")


def test_the_decision_domain_migration_adds_and_removes_the_columns_and_the_type(
    alembic_config: Config, database_url: str
) -> None:
    command.upgrade(alembic_config, "head")
    columns = (
        "SELECT table_name, is_nullable, column_default FROM information_schema.columns "
        "WHERE column_name = 'domain' AND table_name IN ('decision', 'chunk') ORDER BY 1"
    )
    labels = (
        "SELECT enumlabel FROM pg_enum e JOIN pg_type t ON t.oid = e.enumtypid "
        "WHERE t.typname = 'decision_domain' ORDER BY enumsortorder"
    )
    try:
        assert _sql(database_url, columns) == [
            ("chunk", "YES", None),
            ("decision", "NO", "'bilinmiyor'::decision_domain"),
        ]
        assert [r[0] for r in _sql(database_url, labels)] == [
            "sosyal_guvenlik",
            "is_hukuku",
            "karma",
            "bilinmiyor",
        ]
        with pytest.raises(DBAPIError):  # a value outside the enum is rejected
            _sql(database_url, "UPDATE chunk SET domain = 'baska'")
        command.downgrade(alembic_config, "0021")
        assert _sql(database_url, columns) == []
        assert _sql(database_url, labels) == []
    finally:
        command.upgrade(alembic_config, "head")
    assert len(_sql(database_url, columns)) == 2


def test_the_searchable_migration_swaps_the_index_and_adds_and_removes_the_columns(
    alembic_config: Config, database_url: str
) -> None:
    command.upgrade(alembic_config, "head")
    columns = (
        "SELECT column_name, is_nullable, is_generated FROM information_schema.columns "
        "WHERE table_name = 'chunk' AND column_name IN ('band', 'searchable') ORDER BY 1"
    )
    indexes = (
        "SELECT indexname, indexdef FROM pg_indexes "
        "WHERE tablename = 'chunk' AND indexname LIKE 'ix_chunk_embedding%' ORDER BY 1"
    )
    try:
        assert _sql(database_url, columns) == [
            ("band", "YES", "NEVER"),
            ("searchable", "YES", "ALWAYS"),
        ]
        ((name, definition),) = _sql(database_url, indexes)
        assert name == "ix_chunk_embedding_searchable"
        assert "hnsw (embedding vector_cosine_ops)" in definition
        assert "WHERE (searchable AND (embedding IS NOT NULL))" in definition
        with pytest.raises(DBAPIError):  # a value outside the enum is rejected
            _sql(database_url, "UPDATE chunk SET band = 'baska'")
        with pytest.raises(DBAPIError):  # generated: never written
            _sql(database_url, "UPDATE chunk SET searchable = true")
        command.downgrade(alembic_config, "0022")
        assert _sql(database_url, columns) == []
        assert [r[0] for r in _sql(database_url, indexes)] == ["ix_chunk_embedding"]
        assert not _sql(database_url, "SELECT 1 FROM pg_type WHERE typname = 'confidence_band'")
    finally:
        command.upgrade(alembic_config, "head")
    assert len(_sql(database_url, columns)) == 2


def test_the_documents_migration_adds_two_categories_and_the_legal_status_and_downgrades(
    alembic_config: Config, database_url: str
) -> None:
    """0024 (task 27b): `regulation` / `general_letter` and `source.legal_status`; the downgrade
    drops the chunks of the two categories and withdraws their sources as `admin_act`."""
    command.upgrade(alembic_config, "head")
    categories = "SELECT unnest(enum_range(NULL::source_category))::text"
    column = (
        "SELECT is_nullable, column_default FROM information_schema.columns "
        "WHERE table_name = 'source' AND column_name = 'legal_status'"
    )
    insert = (
        "INSERT INTO source (category, title, source_rank, status) VALUES "
        "('regulation', 'Yönetmelik', 'official_secondary', 'analyzed'), "
        "('statute', 'Kanun', 'official_secondary', 'analyzed') RETURNING id"
    )
    chunk = (
        "INSERT INTO chunk (source_id, category, parent_kind, parent_id, kind, license, ordinal, "
        "char_start, char_end, text, text_hash, title) SELECT id, category, 'extraction', id, "
        "'body', 'public', 0, 0, 1, 'x', 'h', 't' FROM source"
    )
    try:
        assert {"regulation", "general_letter"} <= {r[0] for r in _sql(database_url, categories)}
        assert _sql(database_url, column) == [("NO", "'bilinmiyor'::legal_status")]
        _sql(database_url, insert)
        _sql(database_url, chunk)
        assert {r[0] for r in _sql(database_url, "SELECT legal_status::text FROM source")} == {
            "bilinmiyor"
        }
        with pytest.raises(DBAPIError):  # a value outside the enum is rejected
            _sql(database_url, "UPDATE source SET legal_status = 'baska'")
        command.downgrade(alembic_config, "0023")
        assert not {"regulation", "general_letter"} & {r[0] for r in _sql(database_url, categories)}
        assert _sql(database_url, column) == []
        assert sorted(
            _sql(database_url, "SELECT category::text, status::text, title FROM source")
        ) == [("admin_act", "withdrawn", "Yönetmelik"), ("statute", "analyzed", "Kanun")]
        assert _sql(database_url, "SELECT category::text FROM chunk") == [("statute",)]
    finally:
        command.upgrade(alembic_config, "head")
        _sql(database_url, "DELETE FROM chunk")
        _sql(database_url, "DELETE FROM source")
    assert _sql(database_url, column) == [("NO", "'bilinmiyor'::legal_status")]
