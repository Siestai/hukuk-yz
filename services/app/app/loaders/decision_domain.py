"""Fill `decision.domain` and `chunk.domain` of the rows loaded before task 25b.

    python -m app.loaders.decision_domain [--dry-run]

The rule is `app.decision_domain.decision_domain` (statutes cited first, then the Yargıtay
chamber). A live decision (`superseded_at IS NULL`) gets the value computed from its own
columns. A decision chunk gets the domain of its parent: the decision's, or, for a chunk of a
record no reviewer has approved yet (parent kind `extraction`), the value computed from that
extraction's fields. The column is derived, like `tsv`: it is rewritten in place and carries no
history. Rows that already hold the computed value are not touched, so a second run changes
nothing (`changed` is 0).

Chunks are updated in batches of `BATCH` parents, each committed on its own, because an update
of a chunk row also writes a new entry to the HNSW index (the same reason as migration 0021).
`--dry-run` writes nothing. Both modes print what changed (or would) and the distribution of
the computed values over the live decisions and over the extractions still waiting for review.
"""

import argparse
import asyncio
import sys
import uuid
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.chunk_index import DECISION, EXTRACTION
from app.db import make_engine, make_session_factory
from app.decision_domain import decision_domain
from app.models.chunk import Chunk
from app.models.common import DecisionDomain, Extraction, SourceCategory
from app.models.decision import Decision
from app.settings import get_settings

BATCH = 500


async def _decisions(session: AsyncSession, dry_run: bool) -> tuple[Counter[str], int]:
    """Fix the live decisions; their distribution, and how many rows changed."""
    rows = await session.execute(
        select(
            Decision.id,
            Decision.court,
            Decision.court_level,
            Decision.chamber,
            Decision.related_articles,
            Decision.domain,
        ).where(Decision.superseded_at.is_(None))
    )
    distribution: Counter[str] = Counter()
    changes: dict[DecisionDomain, list[uuid.UUID]] = {}
    for id_, court, level, chamber, articles, current in rows:
        wanted = decision_domain(court.value, level.value, chamber, articles)
        distribution[wanted.value] += 1
        if wanted is not current:
            changes.setdefault(wanted, []).append(id_)
    changed = sum(len(ids) for ids in changes.values())
    if not dry_run:
        for wanted, ids in changes.items():
            for start in range(0, len(ids), BATCH):
                await session.execute(
                    update(Decision)
                    .where(Decision.id.in_(ids[start : start + BATCH]))
                    .values(domain=wanted)
                )
        await session.commit()
    return distribution, changed


async def _parent_domains(
    session: AsyncSession,
) -> tuple[dict[tuple[str, uuid.UUID], DecisionDomain], Counter[str]]:
    """The domain every decision chunk's parent should carry; the distribution over the
    extractions (the records not approved yet)."""
    parents = (
        await session.execute(
            select(Chunk.parent_kind, Chunk.parent_id)
            .where(Chunk.category == SourceCategory.decision)
            .distinct()
        )
    ).all()
    wanted: dict[tuple[str, uuid.UUID], DecisionDomain] = {}
    decision_ids = [p for kind, p in parents if kind == DECISION]
    extraction_ids = [p for kind, p in parents if kind == EXTRACTION]
    for start in range(0, len(decision_ids), BATCH):
        for id_, value in await session.execute(
            select(Decision.id, Decision.domain).where(
                Decision.id.in_(decision_ids[start : start + BATCH])
            )
        ):
            wanted[(DECISION, id_)] = value
    waiting: Counter[str] = Counter()
    for start in range(0, len(extraction_ids), BATCH):
        # Four keys of the JSON only: `fields` also holds the whole text.
        fields = Extraction.fields
        for id_, court, level, chamber, articles in await session.execute(
            select(
                Extraction.id,
                fields["court"].as_string(),
                fields["court_level"].as_string(),
                fields["chamber"].as_string(),
                fields["related_articles"],
            ).where(Extraction.id.in_(extraction_ids[start : start + BATCH]))
        ):
            value = decision_domain(court, level, chamber, articles)
            wanted[(EXTRACTION, id_)] = value
            waiting[value.value] += 1
    return wanted, waiting


async def _chunks(
    factory: async_sessionmaker[AsyncSession], dry_run: bool
) -> tuple[Counter[str], int]:
    async with factory() as session:
        wanted, waiting = await _parent_domains(session)
    by_value: dict[DecisionDomain, dict[str, list[uuid.UUID]]] = {}
    for (kind, parent_id), value in wanted.items():
        by_value.setdefault(value, {}).setdefault(kind, []).append(parent_id)
    changed = 0
    for value, kinds in by_value.items():
        for kind, ids in kinds.items():
            for start in range(0, len(ids), BATCH):
                async with factory() as session:
                    where = (
                        Chunk.parent_kind == kind,
                        Chunk.parent_id.in_(ids[start : start + BATCH]),
                        Chunk.domain.is_distinct_from(value),
                    )
                    if dry_run:
                        found = await session.execute(select(Chunk.id).where(*where))
                        changed += len(found.all())
                        continue
                    result = await session.execute(update(Chunk).where(*where).values(domain=value))
                    await session.commit()
                    changed += int(result.rowcount or 0)  # type: ignore[attr-defined]
    return waiting, changed


@dataclass
class Backfill:
    decisions: Counter[str]  # distribution over the live decisions
    waiting_extractions: Counter[str]  # distribution over the records not approved yet
    decisions_changed: int
    chunks_changed: int


async def backfill(factory: async_sessionmaker[AsyncSession], *, dry_run: bool) -> Backfill:
    async with factory() as session:
        decisions, decisions_changed = await _decisions(session, dry_run)
    waiting, chunks_changed = await _chunks(factory, dry_run)
    return Backfill(decisions, waiting, decisions_changed, chunks_changed)


def _print(label: str, counts: Counter[str]) -> None:
    total = sum(counts.values())
    print(f"{label}: {total}")
    for value in DecisionDomain:
        n = counts[value.value]
        print(f"  {value.value}: {n} ({n / total:.1%})" if total else f"  {value.value}: 0")


async def _main(dry_run: bool) -> int:
    engine = make_engine(get_settings().database_url)
    try:
        result = await backfill(make_session_factory(engine), dry_run=dry_run)
    finally:
        await engine.dispose()
    verb = "would change" if dry_run else "changed"
    print(f"decisions {verb}: {result.decisions_changed}")
    print(f"chunks {verb}: {result.chunks_changed}")
    _print("live decisions", result.decisions)
    _print("not approved", result.waiting_extractions)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--dry-run", action="store_true", help="count the changes, write nothing")
    args = parser.parse_args(argv)
    return asyncio.run(_main(args.dry_run))


if __name__ == "__main__":
    sys.exit(main())
