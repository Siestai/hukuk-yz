"""The decision domain rule (task 25b), the `/kb/search` domain filter and the backfill. The
rule tests need no database; the others are skipped when DATABASE_URL is unset (CI sets it)."""

import json
import uuid
from pathlib import Path
from typing import Any, get_args

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.chunk_index import sync_decision
from app.decision_domain import decision_domain
from app.kb import approve_extraction
from app.loaders.decision_domain import backfill
from app.models.chunk import Chunk
from app.models.common import DecisionDomain, Extraction, Source
from app.models.decision import Decision
from app.models.user import AppUser
from app.search import search as search_kb
from hukuk_models.law_domain import LABOUR_STATUTES, SOCIAL_SECURITY_STATUTES, LawDomain
from tests.test_chunk_index import load_decision

Factory = async_sessionmaker[AsyncSession]
SS, LAB, MIX, UNK = (
    DecisionDomain.sosyal_guvenlik,
    DecisionDomain.is_hukuku,
    DecisionDomain.karma,
    DecisionDomain.bilinmiyor,
)


def arts(*numbers: int | None) -> list[dict[str, Any]]:
    return [{"statute": n, "label": "x", "articles": ["1"], "raw": "x"} for n in numbers]


# (court, court_level, chamber, statutes) -> domain. Statutes come first, the chamber second,
# and only a Yargıtay daire has a chamber that counts.
RULE_TABLE: list[tuple[str, str, str, list[int | None], DecisionDomain]] = [
    ("yargitay", "daire", "9. HD", [4857], LAB),
    ("yargitay", "daire", "9. HD", [1475, 818], LAB),
    ("yargitay", "daire", "10. HD", [5510], SS),
    ("yargitay", "daire", "10. HD", [506, 4857], MIX),
    ("yargitay", "daire", "9. HD", [5510], SS),  # statute beats the chamber
    ("yargitay", "daire", "10. HD", [4857], LAB),
    ("yargitay", "daire", "10. HD", [], SS),  # no statute: the chamber
    ("yargitay", "daire", "21. HD", [6098], SS),  # an unlisted statute says nothing
    ("yargitay", "daire", "9. HD", [], LAB),
    ("yargitay", "daire", "22. HD", [None], LAB),
    ("yargitay", "daire", "7. HD", [], LAB),
    ("yargitay", "daire", "12. HD", [], UNK),
    ("yargitay", "hgk_iddk", "", [], UNK),
    ("yargitay", "hgk_iddk", "", [2925], SS),
    ("yargitay", "ibk", "", [6356], LAB),
    ("bam", "bam_bim", "9. HD", [], UNK),  # a BAM chamber number is not a Yargıtay chamber
    ("bam", "bam_bim", "10. HD", [4857], LAB),
    ("aym", "aym", "", [5510, 4857], MIX),
    ("danistay", "daire", "10. D", [], UNK),
    ("aihm", "international", "", [], UNK),
]


@pytest.mark.parametrize(("court", "level", "chamber", "statutes", "expected"), RULE_TABLE)
def test_the_rule_table(
    court: str, level: str, chamber: str, statutes: list[int | None], expected: DecisionDomain
) -> None:
    assert decision_domain(court, level, chamber, arts(*statutes)) is expected


def test_every_statute_of_the_rule_is_in_one_group_only_and_missing_fields_are_unknown() -> None:
    assert SOCIAL_SECURITY_STATUTES == {5510, 506, 1479, 2925, 2926, 4447, 5502}
    assert LABOUR_STATUTES == {4857, 1475, 6356, 7036, 2821, 2822, 5521}
    assert not SOCIAL_SECURITY_STATUTES & LABOUR_STATUTES
    # The question's field (task 26b) is one of the decision's: a filter by it matches.
    assert set(get_args(LawDomain)) <= {d.value for d in DecisionDomain}
    assert decision_domain(None, None, None, None) is UNK
    assert decision_domain("yargitay", "daire", "", [{"statute": "4857"}]) is LAB


def test_the_fixture_archive_rows_follow_the_rule() -> None:
    rows = [
        json.loads(line)
        for line in (Path(__file__).parent / "fixtures" / "decisions_fixture.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    found = {
        decision_domain(r["court"], r["court_level"], r["chamber"], r["related_articles"])
        for r in rows
    }
    assert LAB in found  # the fixture is a labour-law journal


async def _add_decision_chunk(
    factory: Factory, ref: str, body: str, domain: str | None, *, category: str = "decision"
) -> None:
    async with factory() as session:
        source_id = (
            await session.execute(
                text(
                    "INSERT INTO source (category, title, source_rank, status) "
                    f"VALUES ('{category}', :t, 'editorial', 'approved') RETURNING id"
                ),
                {"t": ref},
            )
        ).scalar_one()
        await session.execute(
            text(
                "INSERT INTO chunk (category, parent_kind, parent_id, source_id, kind, license, "
                "ordinal, char_start, char_end, text, text_hash, title, ref, domain) "
                f"VALUES ('{category}', 'decision', gen_random_uuid(), :s, 'body', 'public', 0, "
                "0, 5, :b, :h, :t, :r, CAST(:d AS decision_domain))"
            ),
            {"s": source_id, "b": body, "h": ref, "t": ref, "r": ref, "d": domain},
        )
        await session.commit()


async def test_the_domain_filter_keeps_mixed_unknown_and_unfilled_decisions_and_other_categories(
    kb_factory: Factory,
) -> None:
    for ref, domain in (
        ("SS", "sosyal_guvenlik"),
        ("LAB", "is_hukuku"),
        ("MIX", "karma"),
        ("UNK", "bilinmiyor"),
        ("NUL", None),
    ):
        await _add_decision_chunk(kb_factory, ref, "kıdem tazminatı davası", domain)
    await _add_decision_chunk(
        kb_factory, "STAT", "kıdem tazminatı davası", None, category="statute"
    )

    async def refs(domain: str | None) -> set[str | None]:
        async with kb_factory() as session:
            found = await search_kb(
                session, None, q="kıdem tazminatı", unreviewed_bands=(), domain=domain
            )
        return {r.ref for r in found.results}

    assert await refs(None) == {"SS", "LAB", "MIX", "UNK", "NUL", "STAT"}
    assert await refs("sosyal_guvenlik") == {"SS", "MIX", "UNK", "NUL", "STAT"}
    assert await refs("is_hukuku") == {"LAB", "MIX", "UNK", "NUL", "STAT"}
    assert await refs("karma") == {"MIX", "UNK", "NUL", "STAT"}


async def test_a_decision_chunk_carries_the_domain_of_its_extraction_and_of_its_decision(
    kb_factory: Factory,
) -> None:
    source_id = await load_decision(
        kb_factory,
        court="yargitay",
        court_level="daire",
        chamber="10. HD",
        related_articles=arts(5510),
    )
    async with kb_factory() as session:
        await sync_decision(session, source_id)
        await session.commit()
        stored = (await session.execute(select(Chunk.domain))).scalars().all()
    assert stored and set(stored) == {SS}


async def _approved(factory: Factory, reviewer: AppUser) -> uuid.UUID:
    """An approved decision (9. HD, 4857) with its chunks, built from the decision row."""
    source_id = await load_decision(
        factory, chamber="9. HD", related_articles=arts(4857), court="yargitay", court_level="daire"
    )
    async with factory() as session:
        extraction_id = (await session.execute(select(Extraction.id))).scalar_one()
        await approve_extraction(session, extraction_id, reviewer.id)
        await sync_decision(session, source_id)
        await session.commit()
    return source_id


async def test_the_decision_row_gets_its_domain_on_approval(
    kb_factory: Factory, reviewer: AppUser
) -> None:
    await _approved(kb_factory, reviewer)
    async with kb_factory() as session:
        assert (await session.execute(select(Decision.domain))).scalars().all() == [LAB]
        assert set((await session.execute(select(Chunk.domain))).scalars()) == {LAB}


async def test_the_backfill_fills_old_rows_once_and_dry_run_writes_nothing(
    kb_factory: Factory, reviewer: AppUser
) -> None:
    await _approved(kb_factory, reviewer)
    # Back to the state after the migration: no value anywhere (the decision reads the default).
    async with kb_factory() as session:
        await session.execute(text("UPDATE decision SET domain = 'bilinmiyor'"))
        await session.execute(text("UPDATE chunk SET domain = NULL"))
        await session.commit()
    dry = await backfill(kb_factory, dry_run=True)
    assert dry.decisions_changed == 1 and dry.chunks_changed > 0
    async with kb_factory() as session:
        assert (await session.execute(select(Decision.domain))).scalars().all() == [UNK]
        assert set((await session.execute(select(Chunk.domain))).scalars()) == {None}

    first = await backfill(kb_factory, dry_run=False)
    assert first.decisions_changed == 1 and first.chunks_changed == dry.chunks_changed
    async with kb_factory() as session:
        assert (await session.execute(select(Decision.domain))).scalars().all() == [LAB]
        assert set((await session.execute(select(Chunk.domain))).scalars()) == {LAB}
    again = await backfill(kb_factory, dry_run=False)
    assert again.decisions_changed == 0 and again.chunks_changed == 0


async def test_the_backfill_computes_unapproved_chunks_from_the_extraction(
    kb_factory: Factory,
) -> None:
    source_id = await load_decision(
        kb_factory,
        court="yargitay",
        court_level="daire",
        chamber="10. HD",
        related_articles=[],
    )
    async with kb_factory() as session:
        await sync_decision(session, source_id)
        await session.execute(text("UPDATE chunk SET domain = NULL"))
        await session.commit()
        assert (await session.execute(select(Source.id))).scalar_one() == source_id
    result = await backfill(kb_factory, dry_run=False)
    assert result.chunks_changed > 0
    async with kb_factory() as session:
        assert set((await session.execute(select(Chunk.domain))).scalars()) == {SS}
