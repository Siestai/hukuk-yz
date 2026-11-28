"""Hybrid search over the chunk index (task 14, data-model.md §7-§8): `GET /kb/search`.

Two rankings of chunks (Turkish full-text search with unaccent, and cosine distance to the
query's embedding, HNSW) are merged by reciprocal rank fusion, weighted lightly by court level
and source rank, and grouped into records: a record scores as its best chunk. What is searched:

- `rejected` sources never; records no reviewer has approved (chunks of an `extraction`) only
  in the confidence bands of `KB_TEST_SOURCE_BANDS` (decision K1; never `low`), and then
  labelled `analyzed` with their `band`;
- `as_of`: a statute version in force on that day (`valid_from <= as_of < valid_to`; a `gap` has
  no chunk, so a day in a gap finds no version) and decisions dated on or before it (a decision
  without a date is not dated "before" anything and is left out);
- `date_from` / `date_to` bound the decision date; statute versions are not affected by them.

A chunk with license `internal_only` (the journal's editorial summary) is matched but never
returned: the record's own text is shown instead.
"""

import logging
import re
import uuid
from collections.abc import Sequence
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import ColumnElement, and_, case, func, literal, literal_column, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin_acts import readable_section_ids
from app.auth import Db, kb_reader
from app.chunk_index import APPROVED_PARENTS, EXTRACTION, INDEXED_STATUSES, review_status
from app.embeddings import Embedder, get_embedder
from app.kb import newest_extractions, statute_queue
from app.models.chunk import Chunk
from app.models.common import ChunkKind, Extraction, License, Source, SourceCategory
from app.models.decision import Decision
from app.settings import Settings, TestBand, get_settings
from hukuk_ingest.index.rrf import Scored, authority_weight, group_by_record, rrf
from hukuk_models import KbCategory, KbCourtLevel, KbSearchMatch, KbSearchResponse, KbSearchResult

logger = logging.getLogger("app")

router = APIRouter(prefix="/kb", tags=["kb"], dependencies=[Depends(kb_reader)])

MATCHES_PER_RECORD = 3
# Candidates per ranking: enough records after grouping, never more than the HNSW scan returns
# (`hnsw.ef_search`).
EF_SEARCH = 200
# Full-text matches that get the full score (see `_fulltext_ranking`).
RANK_CANDIDATES = 200
_TOKEN_RE = re.compile(r"\w+")
_MAX_TOKENS = 16
# Question and function words of a Turkish legal question that say nothing about the passage
# wanted (already case-folded: no "İ", "I"). Dropped from the full-text query; a plain list on
# purpose, so a change to it is a visible diff. Numbers are never dropped ("5510 102"), nor is
# any word that names a legal notion ("madde", "kanun", "ceza").
STOP_WORDS = frozenset(
    """
    nedir nelerdir neler nasıl nasil hangi hangisi kaç kac kim ne neden niçin niye nerede
    mı mi mu mü mıdır midir mudur müdür
    ve ile veya ya ama fakat ancak de da ki için icin göre gore olan olarak olur olabilir
    bir bu şu o bunun şunun bunu şunu bunlar şunlar
    var yok ise gibi kadar daha çok en her hem
    acaba lütfen açıkla acikla
    """.split()
)
# Turkish case folding for the two letters Python's `lower()` gets wrong ('İ' becomes 'i' plus
# U+0307, which `\w` drops; 'I' becomes 'i', not 'ı'); the database's locale does not fold them.
_TURKISH_LOWER = str.maketrans({"İ": "i", "I": "ı"})
# The confidence band the loader gave an extraction (what the review queue shows).
_BAND = Extraction.confidence["band"].as_string()


def _tsquery(q: str) -> str:
    """The words of the question joined by OR: a natural-language question rarely has all its
    words in one passage, so the ranking (not the match) separates good from poor."""
    return " | ".join(_query_words(q))


def _query_words(q: str) -> list[str]:
    """Distinct words of the question, in order: without `STOP_WORDS` and one-character parts
    (numbers of any length stay: "28" is the article)."""
    words = _TOKEN_RE.findall(q.translate(_TURKISH_LOWER).lower())
    kept = [w for w in words if len(w) > 1 and w not in STOP_WORDS]
    return list(dict.fromkeys(kept))[:_MAX_TOKENS]


def _unreviewed(bands: Sequence[TestBand]) -> ColumnElement[bool]:
    """Chunks of an extraction that still waits for its review in one of `bands`: the newest
    extraction of its decision source, or of its statute article or genelge section and not
    rejected. The index is not trusted for this: a loader writes a newer extraction without
    touching the chunks of the one before. (A rejected decision is out by its source status; its
    reject review stays after a reopen, so it does not count here.)"""
    decisions = newest_extractions()
    articles = statute_queue(status="pending").subquery()
    waiting = or_(
        Chunk.parent_id.in_(
            select(decisions.c.id).where(
                decisions.c.confidence["band"].as_string().in_(list(bands))
            )
        ),
        Chunk.parent_id.in_(select(articles.c.id).where(articles.c.band.in_(list(bands)))),
        Chunk.parent_id.in_(readable_section_ids(bands)),
    )
    return and_(Chunk.parent_kind == EXTRACTION, waiting)


def _filters(
    *,
    unreviewed_bands: Sequence[TestBand],
    categories: list[str] | None,
    as_of: date | None,
    court_level: str | None,
    date_from: date | None,
    date_to: date | None,
) -> list[ColumnElement[bool]]:
    readable: ColumnElement[bool] = Chunk.parent_kind.in_(APPROVED_PARENTS)
    if unreviewed_bands:
        readable = or_(readable, _unreviewed(unreviewed_bands))
    is_decision = Chunk.category == SourceCategory.decision
    conditions: list[ColumnElement[bool]] = [Source.status.in_(INDEXED_STATUSES), readable]
    if categories:
        conditions.append(Chunk.category.in_([SourceCategory(c) for c in categories]))
    if court_level:
        conditions.append(Chunk.court_level == court_level)
    if as_of:
        conditions.append(
            or_(
                and_(is_decision, Chunk.doc_date <= as_of),
                and_(
                    ~is_decision,
                    Chunk.valid_from <= as_of,
                    or_(Chunk.valid_to.is_(None), Chunk.valid_to > as_of),
                ),
            )
        )
    if date_from:
        conditions.append(or_(~is_decision, Chunk.doc_date >= date_from))
    if date_to:
        conditions.append(or_(~is_decision, Chunk.doc_date <= date_to))
    return conditions


async def _fulltext_ranking(
    db: AsyncSession, q: str, conditions: list[ColumnElement[bool]], limit: int
) -> list[uuid.UUID]:
    words = _query_words(q)
    if not words:
        return []
    config: ColumnElement[Any] = literal_column("'turkish_unaccent'")
    query = func.to_tsquery(config, " | ".join(words))
    # The plain match is cheap (GIN); the scoring below is not (one `@@` and `ts_rank_cd` per
    # row and word), and the OR query matches most of the table once a common word is in it.
    # So only the best `RANK_CANDIDATES` matches by the cheap `ts_rank` are scored.
    candidates = (
        select(Chunk.id, Chunk.tsv)
        .join(Source, Source.id == Chunk.source_id)
        .where(*conditions, Chunk.tsv.op("@@")(query))
        .order_by(func.ts_rank(Chunk.tsv, query, 34).desc(), Chunk.id)
        .limit(RANK_CANDIDATES)
        .subquery()
    )
    # How many of the words the chunk has: ts_rank_cd alone barely tells a chunk with all of
    # them from one with the one common word, so the rank is scaled by the share found. Only
    # words that make a lexeme count: the dictionary drops some ("ise", "de") that match
    # nothing, and they must not lower the share of every chunk alike.
    word_queries = [func.to_tsquery(config, w) for w in words]
    found = sum(
        (case((candidates.c.tsv.op("@@")(q), 1), else_=0) for q in word_queries), literal(0)
    )
    countable = sum((case((func.numnode(q) > 0, 1), else_=0) for q in word_queries), literal(0))
    # Normalization 34 = 2 | 32: rank / length, then rank / (rank + 1), so a long chunk does not
    # win by length alone and the score stays in [0, 1).
    score = func.ts_rank_cd(candidates.c.tsv, query, 34) * found / func.greatest(countable, 1)
    rows = await db.execute(
        select(candidates.c.id).order_by(score.desc(), candidates.c.id).limit(limit)
    )
    return list(rows.scalars())


async def _vector_ranking(
    db: AsyncSession,
    vector: list[float],
    model_id: str,
    conditions: list[ColumnElement[bool]],
    limit: int,
) -> list[uuid.UUID]:
    # Per transaction: how many neighbours the HNSW scan collects before the filters apply.
    await db.execute(text(f"SET LOCAL hnsw.ef_search = {EF_SEARCH}"))
    rows = await db.execute(
        select(Chunk.id)
        .join(Source, Source.id == Chunk.source_id)
        .where(*conditions, Chunk.embedding_model == model_id)
        .order_by(Chunk.embedding.cosine_distance(vector), Chunk.id)
        .limit(limit)
    )
    return list(rows.scalars())


async def _embed_query(embedder: Embedder | None, q: str) -> list[float] | None:
    if embedder is None:
        return None
    try:
        return (await embedder.embed([q])).vectors[0]
    except Exception:  # the search stays up on the text index alone; `mode` says so
        logger.warning("query embedding failed, searching full text only", exc_info=True)
        return None


def _record_key(chunk: Chunk) -> tuple[Any, ...]:
    return (chunk.source_id, chunk.parent_id, chunk.version_id, chunk.valid_from)


async def search(
    db: AsyncSession,
    embedder: Embedder | None,
    *,
    q: str,
    unreviewed_bands: Sequence[TestBand],
    categories: list[str] | None = None,
    as_of: date | None = None,
    court_level: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = 10,
) -> KbSearchResponse:
    conditions = _filters(
        unreviewed_bands=unreviewed_bands,
        categories=categories,
        as_of=as_of,
        court_level=court_level,
        date_from=date_from,
        date_to=date_to,
    )
    candidates = min(max(limit * 4, 50), EF_SEARCH)
    vector = await _embed_query(embedder, q) if q.strip() else None
    rankings = [await _fulltext_ranking(db, q, conditions, candidates)]
    if vector is not None and embedder is not None:
        rankings.append(
            await _vector_ranking(db, vector, embedder.model_id, conditions, candidates)
        )
    fused = rrf(rankings)
    mode = "hybrid" if vector is not None else "fulltext"
    if not fused:
        return KbSearchResponse(mode=mode, results=[])

    found = (
        await db.execute(
            select(Chunk, Source.source_rank, Decision.verification, _BAND)
            .join(Source, Source.id == Chunk.source_id)
            .outerjoin(
                Decision, and_(Chunk.parent_kind == "decision", Decision.id == Chunk.parent_id)
            )
            .outerjoin(
                Extraction, and_(Chunk.parent_kind == EXTRACTION, Extraction.id == Chunk.parent_id)
            )
            .where(Chunk.id.in_(list(fused)))
        )
    ).all()
    chunks = {str(c.id): c for c, _, _, _ in found}
    extras = {str(c.id): (rank, verification, band) for c, rank, verification, band in found}
    scored = [
        Scored(
            key,
            _record_key(c),
            fused[c.id]
            * authority_weight(
                c.court_level.value if c.court_level else None, extras[key][0].value
            ),
        )
        for key, c in chunks.items()
    ]
    grouped = group_by_record(scored)[:limit]

    results: list[KbSearchResult] = []
    bodyless: list[tuple[Any, ...]] = []
    for record, score, chunk_ids in grouped:
        best = chunks[chunk_ids[0]]
        shown = [chunks[i] for i in chunk_ids if chunks[i].license is not License.internal_only][
            :MATCHES_PER_RECORD
        ]
        if not shown:
            bodyless.append(record)
        _, verification, band = extras[chunk_ids[0]]
        results.append(
            KbSearchResult(
                source_id=best.source_id,
                parent_id=best.parent_id,
                version_id=best.version_id,
                category=best.category.value,
                title=best.title,
                ref=best.ref,
                review_status=review_status(best.parent_kind),
                band=band,
                verification=verification.value if verification else None,
                valid_from=best.valid_from,
                valid_to=best.valid_to,
                score=score,
                matches=[_match(c) for c in shown],
            )
        )
    if bodyless:
        await _opening_chunks(db, results, bodyless)
    return KbSearchResponse(mode=mode, results=results)


def _match(chunk: Chunk) -> KbSearchMatch:
    return KbSearchMatch(
        chunk_id=chunk.id, text=chunk.text, char_start=chunk.char_start, char_end=chunk.char_end
    )


async def _opening_chunks(
    db: AsyncSession,
    results: list[KbSearchResult],
    records: list[tuple[Any, ...]],
) -> None:
    """A record found only through its editorial summary is shown by the first chunk of its own
    text (if it has one)."""
    first: dict[tuple[Any, ...], Chunk] = {}
    rows = await db.execute(
        select(Chunk)
        .where(
            Chunk.parent_id.in_([r[1] for r in records]),
            Chunk.kind == ChunkKind.body,
            Chunk.license != License.internal_only,
        )
        .order_by(Chunk.ordinal)
    )
    for chunk in rows.scalars():
        first.setdefault(_record_key(chunk), chunk)
    for result in results:
        if result.matches:
            continue
        key = (result.source_id, result.parent_id, result.version_id, result.valid_from)
        if key in first:
            result.matches = [_match(first[key])]


@router.get("/search")
async def kb_search(
    q: Annotated[str, Query(min_length=1, max_length=1000)],
    db: Db,
    settings: Annotated[Settings, Depends(get_settings)],
    embedder: Annotated[Embedder | None, Depends(get_embedder)],
    category: Annotated[list[KbCategory] | None, Query()] = None,
    as_of: date | None = None,
    court_level: KbCourtLevel | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> KbSearchResponse:
    return await search(
        db,
        embedder,
        q=q,
        unreviewed_bands=settings.kb_test_source_bands,
        categories=list(category) if category else None,
        as_of=as_of,
        court_level=court_level,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
    )
