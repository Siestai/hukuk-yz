"""Hybrid search over the chunk index (task 14, data-model.md §7-§8): `GET /kb/search`.

Two rankings of chunks (Turkish full-text search with unaccent, and cosine distance to the
query's embedding, HNSW) are merged by reciprocal rank fusion, weighted lightly by court level
and source rank, and grouped into records: a record scores as its best chunk. What is searched:

- `rejected` sources never; records no reviewer has approved (chunks of an `extraction`) only
  in the confidence bands of `KB_TEST_SOURCE_BANDS` (decision K1; never `low`), and then
  labelled `analyzed` with their `band`. Read from the chunk itself (`searchable`, `band`; kept
  by `app.searchable`), so the vector ranking can use the partial HNSW index (task 27a);
- `as_of`: a statute version in force on that day (`valid_from <= as_of < valid_to`; a `gap` has
  no chunk, so a day in a gap finds no version) and decisions dated on or before it (a decision
  without a date is not dated "before" anything and is left out). A chunk of any other kind
  without `valid_from` (a yönetmelik or genel yazı whose date the file does not show, task 27b)
  passes: its start is unknown, not later than the day;
- `date_from` / `date_to` bound the decision date; statute versions are not affected by them.

- `domain` (task 25b) keeps the decisions of that field of law, plus those of unknown or mixed
  domain; it does not touch other categories;
- `group_by_category`: statutes, regulations (yönetmelik, tebliğ), genelge sections, general
  letters (genel yazı) and decisions are searched each with its own filter and ranked apart
  (weighted RRF, full text : vector = 1 : 3, 200 candidates each), one hit per künye,
  `limit_<category>` of each (md. 28: source types stay apart). A document type is its own list
  with its own quota; a new type never enters another type's list (task 27c).
- Laws (task 27e, `hukuk_models.statute_groups`): the `statute` list holds the core laws only; a
  law added after them is in `statute_related` (`limit_statute_related`); a law named in `laws`, or
  in the query unless `laws_from_query` is false, that is not core gets its own list
  `statute:<number>` (`limit_statute_named`). A
  repealed law is searched only when named or when `as_of` is before its repeal, in the ungrouped
  search too. The restriction is a `source_id IN (...)` of each list's candidate queries (a law is
  one source; its number is the first word of its chunks' künye), so both rankings and the fusion
  see only that list's laws. Hits of every statute list keep the category `statute`.
- `results` of a grouped search: the lists in the order they were introduced (`KB_RESULT_ORDER`),
  then the named laws' lists.

A chunk with license `internal_only` (the journal's editorial summary) is matched but never
returned: the record's own text is shown instead.
"""

import asyncio
import logging
import re
import time
import uuid
from collections.abc import AsyncIterator, Callable, Collection, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import StringConstraints
from sqlalchemy import ColumnElement, and_, case, func, literal, literal_column, or_, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import defer

from app.auth import Db, kb_reader
from app.chunk_index import EXTRACTION, INDEXED_STATUSES, review_status
from app.embeddings import Embedder, get_embedder
from app.models.chunk import Chunk
from app.models.common import (
    ChunkKind,
    DecisionDomain,
    Extraction,
    License,
    Source,
    SourceCategory,
)
from app.models.decision import Decision
from app.searchable import readable
from app.settings import Settings, TestBand, get_settings
from hukuk_ingest.admin_acts.citation import section_label
from hukuk_ingest.index.rrf import Scored, authority_weight, group_by_record, rrf
from hukuk_models import (
    KB_GROUP_CATEGORIES,
    KB_RESULT_ORDER,
    KbCategory,
    KbCourtLevel,
    KbDomain,
    KbSearchMatch,
    KbSearchResponse,
    KbSearchResult,
)
from hukuk_models.statute_groups import (
    STATUTE_GROUP,
    STATUTE_NAMED_QUOTA,
    STATUTE_RELATED_GROUP,
    is_core,
    named_group,
    named_laws,
    statute_group,
)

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
# `group_by_category` (analysis 2026-11-29, §3): the vector ranking counts three times the full
# text one (a long question finds few exact words), 200 candidates per category, quotas below.
GROUP_CATEGORIES = KB_GROUP_CATEGORIES
GROUP_RRF_WEIGHTS = (1.0, 3.0)
GROUP_CANDIDATES = 200
DEFAULT_LIMITS = {
    "statute": 4,
    "regulation": 2,
    "admin_act": 3,
    "general_letter": 2,
    "decision": 3,
    # Task 27e: the laws added after the core list, and each law named that is not core.
    STATUTE_RELATED_GROUP: 2,
    STATUTE_NAMED_QUOTA: 4,
}
# The connections one grouped search holds at a time (task 27e review): its steps (two rankings
# and the records of every list) wait for a slot, so 4 concurrent searches fit the pool
# (`app.db`: 10 + 20) without waiting for a connection.
GROUP_MAX_CONNECTIONS = 6
# How long the law number of each statute source is kept per process (`_statute_laws`): a law
# loaded meanwhile is in its list at most this late.
STATUTE_LAWS_TTL_SECONDS = 60.0
# A law number of `laws`: digits only (the first word of a statute künye).
LawNumber = Annotated[str, StringConstraints(pattern=r"^[0-9]{1,5}$")]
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
# Columns of a chunk a result never shows, not loaded with it: the embedding is 1024 floats a row
# (task 27e: loading it made `_records` the slowest step of every list).
_NOT_SHOWN = (defer(Chunk.embedding), defer(Chunk.tsv))
# The confidence band the loader gave an extraction (what the review queue shows).
_BAND = Extraction.confidence["band"].as_string()
# The file and the unit of a document unit or genelge section that waits for review (task 27b).
FILE_SHA256 = Extraction.fields["file_sha256"].as_string()
UNIT = func.coalesce(
    Extraction.fields["unit"].as_string(), Extraction.fields["section_no"].as_string()
)
# The kind of a document unit (yonetmelik, teblig, genel_yazi) or genelge section (genelge,
# ic_emri, talimat; task 27c).
KIND = func.coalesce(
    Extraction.fields["document"]["kind"].as_string(), Extraction.fields["act"]["kind"].as_string()
)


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


def _filters(
    *,
    unreviewed_bands: Sequence[TestBand],
    categories: list[str] | None,
    as_of: date | None,
    court_level: str | None,
    date_from: date | None,
    date_to: date | None,
    domain: str | None = None,
) -> list[ColumnElement[bool]]:
    is_decision = Chunk.category == SourceCategory.decision
    conditions: list[ColumnElement[bool]] = [
        Source.status.in_(INDEXED_STATUSES),
        *readable(unreviewed_bands),
    ]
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
                    or_(Chunk.valid_from.is_(None), Chunk.valid_from <= as_of),
                    or_(Chunk.valid_to.is_(None), Chunk.valid_to > as_of),
                ),
            )
        )
    if date_from:
        conditions.append(or_(~is_decision, Chunk.doc_date >= date_from))
    if date_to:
        conditions.append(or_(~is_decision, Chunk.doc_date <= date_to))
    if domain:
        # Decisions only; a decision of both fields or of none known always passes, and so does a
        # chunk the backfill has not reached yet (null).
        wanted = {domain, DecisionDomain.karma.value, DecisionDomain.bilinmiyor.value}
        conditions.append(
            or_(~is_decision, Chunk.domain.is_(None), Chunk.domain.in_(sorted(wanted)))
        )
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


_ITERATIVE_SCAN: bool | None = None


async def _has_iterative_scan(db: AsyncSession) -> bool:
    """pgvector 0.8 added `hnsw.iterative_scan`; an older server rejects the setting."""
    global _ITERATIVE_SCAN
    if _ITERATIVE_SCAN is None:
        version = (
            await db.execute(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'"))
        ).scalar_one_or_none()
        parts = (version or "0").split(".")
        _ITERATIVE_SCAN = (int(parts[0]), int(parts[1]) if len(parts) > 1 else 0) >= (0, 8)
    return _ITERATIVE_SCAN


async def _vector_ranking(
    db: AsyncSession,
    vector: list[float],
    model_id: str,
    conditions: list[ColumnElement[bool]],
    limit: int,
) -> list[uuid.UUID]:
    # Per transaction: how many neighbours the HNSW scan collects before the filters apply.
    await db.execute(text(f"SET LOCAL hnsw.ef_search = {EF_SEARCH}"))
    if await _has_iterative_scan(db):
        # The category filter applies after the scan: with 45k decision chunks closer than the
        # statutes, a filtered scan must keep going until it has `limit` rows (pgvector >= 0.8).
        await db.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))
    distance = Chunk.embedding.cosine_distance(vector)
    # The nearest `limit` by distance alone, then ordered by (distance, id) outside: the planner
    # uses the HNSW index only for an ORDER BY of the distance by itself (with the id tie-break
    # in the same ORDER BY it sorts the whole table), and `relaxed_order` may return the rows
    # slightly out of order. `embedding IS NOT NULL` with the `searchable` of `conditions` is
    # the predicate of the partial index, so the planner may use it (task 27a). A small
    # category is scanned exactly instead (the planner's choice: cheaper, and exact). Without the
    # id inside, rows tied exactly in distance at the LIMIT boundary may be cut differently from
    # run to run; accepted (measured on the task 27a bench: with `id` added, the decision query
    # left the index for a parallel seq scan, 0.56 s -> 2.19 s).
    nearest = (
        select(Chunk.id, distance.label("distance"))
        .join(Source, Source.id == Chunk.source_id)
        .where(*conditions, Chunk.embedding.is_not(None), Chunk.embedding_model == model_id)
        .order_by(distance)
        .limit(limit)
        .subquery()
    )
    rows = await db.execute(select(nearest.c.id).order_by(nearest.c.distance, nearest.c.id))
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


def _kunye_key(chunk: Chunk) -> tuple[Any, ...]:
    """One hit per künye: every version of an article (and every chunk of a section or a
    decision) is one key. A chunk with no ref is its own record."""
    if chunk.ref is None:
        return _record_key(chunk)
    return (chunk.category, chunk.ref)


async def _rank(
    db: AsyncSession,
    vector: list[float] | None,
    embedder: Embedder | None,
    *,
    q: str,
    conditions: list[ColumnElement[bool]],
    candidates: int,
    weights: Sequence[float] | None = None,
) -> dict[Any, float]:
    """Fused score of every chunk id found by the full text and (if `vector`) the vector
    ranking."""
    fulltext = await _fulltext_ranking(db, q, conditions, candidates)
    by_vector = None
    if vector is not None and embedder is not None:
        by_vector = await _vector_ranking(db, vector, embedder.model_id, conditions, candidates)
    return _fuse(fulltext, by_vector, weights)


def _fuse(
    fulltext: list[uuid.UUID], by_vector: list[uuid.UUID] | None, weights: Sequence[float] | None
) -> dict[Any, float]:
    rankings = [fulltext] if by_vector is None else [fulltext, by_vector]
    # `weights` are (full text, vector); with the full text alone the weight is only a scale.
    return rrf(rankings, weights=weights[: len(rankings)] if weights else None)


_statute_laws_cache: dict[str, tuple[float, dict[uuid.UUID, str]]] = {}


def clear_statute_laws_cache() -> None:
    """Forget the cached law numbers (`_statute_laws`): a test, or a loader that wants a new law
    in its list at once."""
    _statute_laws_cache.clear()


async def _statute_laws(db: AsyncSession) -> dict[uuid.UUID, str]:
    """The law number of every statute source: the first word of its chunks' künye ("4857
    m.17"). One source per law, so a list of laws is a list of sources; a handful of rows, each
    found through `ix_chunk_source_id`. Kept per process and database for
    `STATUTE_LAWS_TTL_SECONDS` (one round trip less per search)."""
    bind = db.bind
    key = (
        "" if bind is None else str(bind.url if isinstance(bind, AsyncEngine) else bind.engine.url)
    )
    cached = _statute_laws_cache.get(key)
    if cached is not None and time.monotonic() - cached[0] < STATUTE_LAWS_TTL_SECONDS:
        return cached[1]
    laws = await _load_statute_laws(db)
    _statute_laws_cache[key] = (time.monotonic(), laws)
    return laws


async def _load_statute_laws(db: AsyncSession) -> dict[uuid.UUID, str]:
    first_ref = (
        select(Chunk.ref)
        .where(Chunk.source_id == Source.id, Chunk.ref.is_not(None))
        .limit(1)
        .correlate(Source)
        .scalar_subquery()
    )
    rows = await db.execute(
        select(Source.id, first_ref).where(Source.category == SourceCategory.statute)
    )
    return {source_id: ref.split(" ", 1)[0] for source_id, ref in rows if ref}


@dataclass(frozen=True)
class SearchList:
    """One list of a grouped search: its key, the category searched, its quota and, for a list of
    laws, the statute sources it may return (None: the whole category)."""

    key: str
    category: str
    quota: int
    sources: tuple[uuid.UUID, ...] | None = None

    def conditions(self, base: list[ColumnElement[bool]]) -> list[ColumnElement[bool]]:
        """`base` (the filters of the category) and the list's laws: a condition of both
        rankings' candidate queries, so neither ever sees another list's law."""
        return base if self.sources is None else [*base, Chunk.source_id.in_(self.sources)]


async def search_lists(
    db: AsyncSession,
    *,
    q: str,
    categories: list[str] | None = None,
    limits: dict[str, int] | None = None,
    laws: Collection[str] = (),
    laws_from_query: bool = True,
    as_of: date | None = None,
) -> list[SearchList]:
    """The lists a grouped search runs (`_lists`), with the statute sources of each list of laws."""
    statutes = await _statute_laws(db) if not categories or "statute" in categories else {}
    quotas = {**DEFAULT_LIMITS, **(limits or {})}
    return _lists(quotas, categories, statutes, _named(q, laws, laws_from_query), as_of)


def _lists(
    quotas: dict[str, int],
    categories: list[str] | None,
    laws: dict[uuid.UUID, str],
    named: Sequence[str],
    as_of: date | None,
) -> list[SearchList]:
    """The lists to search, in the order of `results` (`KB_RESULT_ORDER`, then the named laws');
    one with quota 0 is not searched at all."""
    by_group: dict[str, list[uuid.UUID]] = {}
    for source_id, number in laws.items():
        group = statute_group(number, named=set(named), as_of=as_of)
        if group is not None:
            by_group.setdefault(group, []).append(source_id)
    wanted = [c for c in GROUP_CATEGORIES if not categories or c in categories]
    lists = []
    for key in KB_RESULT_ORDER:
        if key == STATUTE_RELATED_GROUP:
            if "statute" in wanted:
                lists.append(SearchList(key, "statute", quotas[key], tuple(by_group.get(key, ()))))
        elif key in wanted:
            sources = tuple(by_group.get(key, ())) if key == STATUTE_GROUP else None
            lists.append(SearchList(key, key, quotas[key], sources))
    if "statute" in wanted:
        for number in named:
            key = named_group(number)
            lists.append(
                SearchList(
                    key, "statute", quotas[STATUTE_NAMED_QUOTA], tuple(by_group.get(key, ()))
                )
            )
    return [item for item in lists if item.quota > 0]


def _named(q: str, laws: Collection[str], from_query: bool) -> list[str]:
    """The laws the request names that are not core, each once: `laws`, then (`from_query`) those
    `q` writes. A caller that knows the question's laws (the agent: its plan) passes them and
    `from_query=False`, so a query it wrote itself ("506 sayılı Kanun m.60 ...") opens no list."""
    from_q = named_laws(q) if from_query else []
    return [n for n in dict.fromkeys([*laws, *from_q]) if not is_core(n)]


async def _records(
    db: AsyncSession,
    fused: dict[Any, float],
    *,
    limit: int,
    key: Callable[[Chunk], tuple[Any, ...]] = _record_key,
) -> list[KbSearchResult]:
    """The best `limit` records of the fused chunks (a record scores as its best chunk), as
    results; a record found only through its editorial summary shows its opening text."""
    if not fused:
        return []
    found = (
        await db.execute(
            select(
                Chunk,
                Source.source_rank,
                Decision.verification,
                _BAND,
                Source.legal_status,
                FILE_SHA256,
                UNIT,
                KIND,
            )
            .join(Source, Source.id == Chunk.source_id)
            .outerjoin(
                Decision, and_(Chunk.parent_kind == "decision", Decision.id == Chunk.parent_id)
            )
            .outerjoin(
                Extraction, and_(Chunk.parent_kind == EXTRACTION, Extraction.id == Chunk.parent_id)
            )
            .where(Chunk.id.in_(list(fused)))
            .options(*_NOT_SHOWN)
        )
    ).all()
    chunks = {str(c.id): c for c, *_ in found}
    extras = {str(row[0].id): row[1:] for row in found}
    scored = [
        Scored(
            chunk_id,
            key(c),
            fused[c.id]
            * authority_weight(
                c.court_level.value if c.court_level else None, extras[chunk_id][0].value
            ),
        )
        for chunk_id, c in chunks.items()
    ]
    grouped = group_by_record(scored)[:limit]

    results: list[KbSearchResult] = []
    bodyless: list[tuple[Any, ...]] = []
    for _, score, chunk_ids in grouped:
        best = chunks[chunk_ids[0]]
        shown = [chunks[i] for i in chunk_ids if chunks[i].license is not License.internal_only][
            :MATCHES_PER_RECORD
        ]
        if not shown:
            bodyless.append(_record_key(best))
        _, verification, band, legal_status, file_sha256, unit, kind = extras[chunk_ids[0]]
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
                domain=best.domain.value if best.domain else None,
                valid_from=best.valid_from,
                valid_to=best.valid_to,
                legal_status=legal_status.value,
                file_sha256=file_sha256 if best.category in UNIT_CATEGORIES else None,
                unit=unit_label(best.category, unit),
                kind=kind_of(best.category, kind),
                score=score,
                matches=[_match(c) for c in shown],
            )
        )
    if bodyless:
        await _opening_chunks(db, results, bodyless)
    return results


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
    domain: str | None = None,
    limit: int = 10,
    group_by_category: bool = False,
    limits: dict[str, int] | None = None,
    laws: Collection[str] = (),
    laws_from_query: bool = True,
) -> KbSearchResponse:
    """`group_by_category`: each list (`_lists`: the categories of `GROUP_CATEGORIES` in
    `categories`, if given, the statutes split by law) is searched alone, `limits[list]` records
    of it kept (`DEFAULT_LIMITS`); `limit` does not apply. A list with fewer hits than its quota
    leaves the slots empty: they are not given to another list (a per-type quota, not a total).

    The lists are ranked concurrently, and so are the two rankings of a list, each on its own
    session of the same engine (one session runs one query at a time); the full-text rankings do
    not wait for the query's embedding; at most `GROUP_MAX_CONNECTIONS` steps hold a connection at
    a time. `laws`: law numbers the caller names; with `laws_from_query`, those `q` writes too."""

    def conditions_for(only: list[str] | None) -> list[ColumnElement[bool]]:
        return _filters(
            unreviewed_bands=unreviewed_bands,
            categories=only,
            as_of=as_of,
            court_level=court_level,
            date_from=date_from,
            date_to=date_to,
            domain=domain,
        )

    embedding = asyncio.create_task(_embed_query(embedder if q.strip() else None, q))
    try:
        if group_by_category:
            # Every step on its own short session, closed before the next step asks for a
            # connection: a step never holds one while it waits for another, so a small pool
            # makes the search slower, never stuck (the request's own session is not used).
            factory = async_sessionmaker(db.bind, expire_on_commit=False)
            gate = asyncio.Semaphore(GROUP_MAX_CONNECTIONS)

            @asynccontextmanager
            async def step() -> AsyncIterator[AsyncSession]:
                async with gate, factory() as session:
                    yield session

            async with step() as session:
                wanted = await search_lists(
                    session,
                    q=q,
                    categories=categories,
                    limits=limits,
                    laws=laws,
                    laws_from_query=laws_from_query,
                    as_of=as_of,
                )

            async def fulltext_leg(conditions: list[ColumnElement[bool]]) -> list[uuid.UUID]:
                async with step() as session:
                    return await _fulltext_ranking(session, q, conditions, GROUP_CANDIDATES)

            async def vector_leg(conditions: list[ColumnElement[bool]]) -> list[uuid.UUID] | None:
                vector = await embedding
                if vector is None or embedder is None:
                    return None
                async with step() as session:
                    return await _vector_ranking(
                        session, vector, embedder.model_id, conditions, GROUP_CANDIDATES
                    )

            async def one(item: SearchList) -> list[KbSearchResult]:
                if item.sources is not None and not item.sources:
                    return []  # no law of this list is in the knowledge base
                conditions = item.conditions(conditions_for([item.category]))
                fulltext, by_vector = await asyncio.gather(
                    fulltext_leg(conditions), vector_leg(conditions)
                )
                fused = _fuse(fulltext, by_vector, GROUP_RRF_WEIGHTS)
                async with step() as session:
                    return await _records(session, fused, limit=item.quota, key=_kunye_key)

            found = await asyncio.gather(*(one(item) for item in wanted))
            groups = {item.key: rs for item, rs in zip(wanted, found, strict=True)}
            return KbSearchResponse(
                mode=_mode(await embedding),
                results=[r for rs in groups.values() for r in rs],
                groups=groups,
            )

        conditions = conditions_for(categories)
        if not categories or "statute" in categories:
            # A repealed law not named and not in force on `as_of` is out of this search too.
            named = set(_named(q, laws, laws_from_query))
            excluded = [
                source_id
                for source_id, number in (await _statute_laws(db)).items()
                if statute_group(number, named=named, as_of=as_of) is None
            ]
            if excluded:
                conditions.append(Chunk.source_id.not_in(excluded))
        vector = await embedding
        candidates = min(max(limit * 4, 50), EF_SEARCH)
        fused = await _rank(db, vector, embedder, q=q, conditions=conditions, candidates=candidates)
        return KbSearchResponse(mode=_mode(vector), results=await _records(db, fused, limit=limit))
    finally:
        # A list that failed leaves the embedding call unawaited: it is not left running.
        embedding.cancel()


def _mode(vector: list[float] | None) -> Literal["hybrid", "fulltext"]:
    return "hybrid" if vector is not None else "fulltext"


UNIT_CATEGORIES = (
    SourceCategory.admin_act,
    SourceCategory.regulation,
    SourceCategory.general_letter,
)


def unit_label(category: SourceCategory, unit: str | None) -> str | None:
    """The unit as cited: a genelge section number "2.3" is "m.2.3" (`section_label`); a document
    unit is stored as cited; decisions and statutes have none here."""
    if unit is None or category not in UNIT_CATEGORIES:
        return None
    return section_label(unit) if category is SourceCategory.admin_act else unit


def kind_of(category: SourceCategory, kind: str | None) -> str | None:
    """The kind a hit of `category` carries: that of its document or genelge, "genelge" for a
    genelge section loaded before kinds were recorded; none for a statute or a decision."""
    if category not in UNIT_CATEGORIES:
        return None
    return kind or ("genelge" if category is SourceCategory.admin_act else None)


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
        .options(*_NOT_SHOWN)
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
    domain: KbDomain | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
    group_by_category: bool = False,
    limit_statute: Annotated[
        int,
        Query(ge=0, le=50, description="Quota of statutes; only with `group_by_category=true`."),
    ] = DEFAULT_LIMITS["statute"],
    limit_regulation: Annotated[
        int,
        Query(
            ge=0,
            le=50,
            description="Quota of yönetmelik and tebliğ units; only with `group_by_category=true`.",
        ),
    ] = DEFAULT_LIMITS["regulation"],
    limit_admin_act: Annotated[
        int,
        Query(
            ge=0,
            le=50,
            description="Quota of genelge sections; only with `group_by_category=true`.",
        ),
    ] = DEFAULT_LIMITS["admin_act"],
    limit_general_letter: Annotated[
        int,
        Query(
            ge=0,
            le=50,
            description="Quota of genel yazı units; only with `group_by_category=true`.",
        ),
    ] = DEFAULT_LIMITS["general_letter"],
    limit_decision: Annotated[
        int,
        Query(ge=0, le=50, description="Quota of decisions; only with `group_by_category=true`."),
    ] = DEFAULT_LIMITS["decision"],
    limit_statute_related: Annotated[
        int,
        Query(
            ge=0,
            le=50,
            description="Quota of the laws added after the core list (`statute_related`); only "
            "with `group_by_category=true`.",
        ),
    ] = DEFAULT_LIMITS[STATUTE_RELATED_GROUP],
    limit_statute_named: Annotated[
        int,
        Query(
            ge=0,
            le=50,
            description="Quota of each named law that is not core (`statute:<number>`); only "
            "with `group_by_category=true`.",
        ),
    ] = DEFAULT_LIMITS[STATUTE_NAMED_QUOTA],
    laws: Annotated[
        list[LawNumber] | None,
        Query(
            description="Law numbers the question names, besides those written in `q`. A named "
            "law that is not core is its own list; a repealed one is searched only when named "
            "or before its repeal (`as_of`)."
        ),
    ] = None,
    laws_from_query: Annotated[
        bool,
        Query(
            description="Also take the laws `q` names (by number or name). A caller that passes "
            "the question's laws itself (the agent) sends false, so the wording of a query it "
            "wrote opens no list of its own."
        ),
    ] = True,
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
        domain=domain,
        limit=limit,
        group_by_category=group_by_category,
        limits={
            "statute": limit_statute,
            "regulation": limit_regulation,
            "admin_act": limit_admin_act,
            "general_letter": limit_general_letter,
            "decision": limit_decision,
            STATUTE_RELATED_GROUP: limit_statute_related,
            STATUTE_NAMED_QUOTA: limit_statute_named,
        },
        laws=laws or (),
        laws_from_query=laws_from_query,
    )
