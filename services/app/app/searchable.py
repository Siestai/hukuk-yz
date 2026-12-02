"""Which chunks a search may read (task 27a): the review facts stored on the chunk, and the
reference logic they are kept equal to.

A chunk is readable when its parent is approved (`decision`, `statute_article`), or when it is a
chunk of the extraction that waits for its review in one of the request's test bands: the newest
extraction of its decision source, or of its statute article, genelge section or document
unit (task 27b), and not rejected (`unreviewed_reference`, the search filter before task 27a).
That reference needs sub-queries per search, and the planner cannot use the HNSW index under
them, so its result is stored instead:

- `chunk.band`: the extraction's band when the extraction is one the reference counts as waiting
  (in any band), else null; null for an approved parent;
- `chunk.searchable` (generated): approved parent, or `band` set.

The search filter is then `searchable AND (band IS NULL OR band = ANY(:bands))`, the same rows as
`unreviewed_reference(bands)` for every set of bands. `refresh_bands` recomputes `band` from the
reference for the chunks of a scope; every path that writes chunks or changes what waits for
review calls it in its transaction (`chunk_index._replace` for every sync, the decision, genelge
and rescore loaders). `check` compares the stored column with the reference
(`python -m app.loaders.chunks --check-searchable [--fix]`).
"""

from collections import Counter
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import ColumnElement, Select, Text, and_, cast, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin_acts import readable_section_ids
from app.chunk_index import DOCUMENT_CATEGORIES, EVERYTHING, EXTRACTION, Scope
from app.documents import readable_unit_ids
from app.kb import newest_extractions, statute_queue
from app.models.chunk import Chunk
from app.models.common import (
    ADMIN_ACT_PARSER_NAME,
    DOCUMENT_PARSER_NAME,
    ConfidenceBand,
    Extraction,
    SourceCategory,
)

# Every band a stored `band` can hold; the reference with all of them finds every waiting chunk.
ALL_BANDS: tuple[str, ...] = tuple(b.value for b in ConfidenceBand)


def _waiting(bands: Collection[str], scope: Scope = EVERYTHING) -> list[Select[Any]]:
    """Ids of the extractions that wait for their review in one of `bands`: the newest decision
    extraction of its source; the newest extraction of a statute article that is neither live
    nor rejected; a readable genelge section (`readable_section_ids`: newest load, newest of the
    section, never `low`, not rejected); a readable unit of a yönetmelik, tebliğ or genel yazı
    (`readable_unit_ids`, the same rule). The index is not trusted for this: a loader may write
    a newer extraction without touching the chunks of the one before. (A rejected decision is
    out by its source status, which the search joins; its reject review stays after a reopen,
    so it does not count here.)"""
    wanted = list(bands)
    parts: list[Select[Any]] = []
    if SourceCategory.decision in scope.kinds:
        decisions = newest_extractions(scope.source_id)
        parts.append(
            select(decisions.c.id).where(decisions.c.confidence["band"].as_string().in_(wanted))
        )
    if SourceCategory.statute in scope.kinds:
        articles = statute_queue(status="pending", statute=scope.statute).subquery()
        parts.append(select(articles.c.id).where(articles.c.band.in_(wanted)))
    if SourceCategory.admin_act in scope.kinds:
        parts.append(readable_section_ids(wanted, scope.act_ref))
    if DOCUMENT_CATEGORIES & scope.kinds:
        parts.append(readable_unit_ids(wanted, scope.doc_key))
    return parts


def unreviewed_reference(bands: Collection[str]) -> ColumnElement[bool]:
    """The search filter for chunks of records no reviewer has approved, as it was before task
    27a (three sub-queries); the reference `band` is kept equal to."""
    return and_(
        Chunk.parent_kind == EXTRACTION, or_(*(Chunk.parent_id.in_(p) for p in _waiting(bands)))
    )


def readable(bands: Sequence[str]) -> list[ColumnElement[bool]]:
    """The search filter on the stored columns: approved, or waiting in one of `bands`. The
    `searchable` term is what the partial HNSW index is built on."""
    if not bands:
        return [Chunk.searchable.expression, Chunk.band.is_(None)]
    chosen = [ConfidenceBand(b) for b in bands]
    return [Chunk.searchable.expression, or_(Chunk.band.is_(None), Chunk.band.in_(chosen))]


def _expected_band(scope: Scope) -> Select[Any]:
    """(extraction id, band) of every extraction of `scope` that waits in any band."""
    waiting = or_(*(Extraction.id.in_(p) for p in _waiting(ALL_BANDS, scope)))
    return select(Extraction.id, Extraction.confidence["band"].as_string().label("band")).where(
        waiting
    )


async def refresh_bands(
    session: AsyncSession, where: ColumnElement[bool], scope: Scope = EVERYTHING
) -> int:
    """Set `band` of the chunks selected by `where` from the reference (`scope` must cover their
    kinds); only rows that change are written. Returns how many changed; the caller commits.

    The band is computed from this transaction's snapshot (the old filter ran at query time and
    fixed itself). A decision reload in `write_batch` (no source lock) racing an approve or
    reopen of the same source can leave the older extraction's chunks with a band, i.e.
    searchable (md. 25). Concurrent loads are unsupported; `python -m app.loaders.chunks
    --check-searchable` after every loader run catches it (docs/deploy.md)."""
    expected = _expected_band(scope).subquery()
    is_waiting = and_(Chunk.parent_kind == EXTRACTION, Chunk.parent_id.in_(select(expected.c.id)))
    cleared = await session.execute(
        update(Chunk)
        .where(where, Chunk.band.is_not(None), ~is_waiting)
        .values(band=None)
        .execution_options(synchronize_session=False)
    )
    band = cast(expected.c.band, Chunk.band.type)
    set_ = await session.execute(
        update(Chunk)
        .where(
            where,
            Chunk.parent_kind == EXTRACTION,
            Chunk.parent_id == expected.c.id,
            Chunk.band.is_distinct_from(band),
        )
        .values(band=band)
        .execution_options(synchronize_session=False)
    )
    return int(getattr(cleared, "rowcount", 0)) + int(getattr(set_, "rowcount", 0))


@dataclass
class CheckReport:
    """Chunks whose stored `band` differs from the reference, by (category, stored, expected)."""

    mismatches: Counter[tuple[str, str, str]]
    fixed: int = 0

    @property
    def total(self) -> int:
        return sum(self.mismatches.values())

    def lines(self) -> list[str]:
        out = [f"searchable check: {self.total} chunks differ from the reference"]
        out += [
            f"  {category:9} stored {stored:7} expected {wanted:7} {count:>8}"
            for (category, stored, wanted), count in sorted(self.mismatches.items())
        ]
        if self.fixed:
            out.append(f"fixed: {self.fixed} chunks")
        return out


async def check(session: AsyncSession, *, fix: bool = False) -> CheckReport:
    """Compare `band` of every chunk with the reference; `fix` rewrites the ones that differ
    (the caller commits)."""
    expected = _expected_band(EVERYTHING).subquery()
    wanted = func.coalesce(expected.c.band, "-")
    stored = func.coalesce(cast(Chunk.band, Text), "-")
    rows = await session.execute(
        select(Chunk.category, stored, wanted, func.count())
        .outerjoin(
            expected, and_(Chunk.parent_kind == EXTRACTION, expected.c.id == Chunk.parent_id)
        )
        .where(stored != wanted)
        .group_by(Chunk.category, stored, wanted)
    )
    report = CheckReport(Counter({(c.value, s, w): n for c, s, w, n in rows.all()}))
    if fix and report.total:
        report.fixed = await refresh_bands(session, Chunk.id.is_not(None))
    return report


def document_scope_where(key: str) -> ColumnElement[bool]:
    """The chunks of every extraction of a document (all its units and loads)."""
    ids = select(Extraction.id).where(
        Extraction.parser_name == DOCUMENT_PARSER_NAME,
        Extraction.fields["doc_key"].as_string() == key,
    )
    return and_(Chunk.parent_kind == EXTRACTION, Chunk.parent_id.in_(ids))


def section_scope_where(ref: str) -> ColumnElement[bool]:
    """The chunks of every extraction of a genelge (all its sections and loads)."""
    ids = select(Extraction.id).where(
        Extraction.parser_name == ADMIN_ACT_PARSER_NAME,
        Extraction.fields["act_ref"].as_string() == ref,
    )
    return and_(Chunk.parent_kind == EXTRACTION, Chunk.parent_id.in_(ids))
