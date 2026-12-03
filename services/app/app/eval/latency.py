"""Search latency (task 27a): how long the grouped `/kb/search` call path and its vector step take.

    python -m app.eval.latency [--file PATH] [--runs 3] [--as-of DATE] [--json PATH]

Every question of the file (the retrieval set's format: a list of `{"question": ...}`) is embedded
once (that time is reported apart: it is the embedding API, not the database), then searched
`--runs` times with `search(..., group_by_category=True)` on the stored vector, and each list of
the search (task 27e: the laws split into lists) is timed step by step on its own with the same
filters: the full-text ranking, the vector ranking and the records (`_records`). It prints the
median and p95 in milliseconds of each. Read-only: it changes nothing and needs `OPENAI_API_KEY`
like the retrieval eval (one embedding request per question).
"""

import argparse
import asyncio
import json
import statistics
import sys
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db import make_engine, make_session_factory
from app.embeddings import Embedded, Embedder, make_embedder
from app.eval.retrieval import DEFAULT_FILE

# Private to the search, read here on purpose (as `app.eval.retrieval` reads `_filters`): the
# timing must run the very query the search runs.
from app.search import (
    GROUP_CANDIDATES,
    GROUP_RRF_WEIGHTS,
    _filters,
    _fulltext_ranking,
    _fuse,
    _kunye_key,
    _records,
    _vector_ranking,
    search,
    search_lists,
)
from app.settings import TestBand, get_settings


class _Stored:
    """An embedder that answers from the vectors embedded up front, so the timed search does not
    include the embedding API."""

    def __init__(self, model_id: str, vectors: dict[str, list[float]]) -> None:
        self.model_id = model_id
        self.vectors = vectors

    async def embed(self, texts: Sequence[str]) -> Embedded:
        return Embedded([self.vectors[t] for t in texts], 0)


@dataclass
class Timings:
    """Milliseconds per call: `embed` per question, `search` per run and `steps` per run and
    list ("fulltext statute", "vector statute", "records statute", ...)."""

    embed: list[float] = field(default_factory=list)
    search: list[float] = field(default_factory=list)
    steps: dict[str, list[float]] = field(default_factory=dict)

    def summary(self) -> dict[str, dict[str, float]]:
        rows = {"embed": self.embed, "search grouped": self.search, **self.steps}
        return {name: _stats(values) for name, values in rows.items() if values}

    def lines(self) -> list[str]:
        out = [f"{'step':30} {'n':>5} {'median ms':>10} {'p95 ms':>10}"]
        out += [
            f"{name:30} {int(s['n']):>5} {s['median']:>10.1f} {s['p95']:>10.1f}"
            for name, s in self.summary().items()
        ]
        return out


def _stats(values: Sequence[float]) -> dict[str, float]:
    ordered = sorted(values)
    # nearest-rank p95: the smallest value with at least 95% of the values at or below it
    rank = max(1, -(-95 * len(ordered) // 100))
    return {"n": len(ordered), "median": statistics.median(ordered), "p95": ordered[rank - 1]}


async def measure(
    factory: async_sessionmaker[AsyncSession],
    embedder: Embedder,
    questions: Sequence[str],
    *,
    bands: Sequence[TestBand],
    runs: int = 3,
    as_of: date | None = None,
) -> Timings:
    timings = Timings()
    vectors: dict[str, list[float]] = {}
    for q in questions:
        start = time.perf_counter()
        vectors[q] = (await embedder.embed([q])).vectors[0]
        timings.embed.append((time.perf_counter() - start) * 1000)
    stored = _Stored(embedder.model_id, vectors)
    for _ in range(runs):
        for q in questions:
            async with factory() as session:
                start = time.perf_counter()
                await search(
                    session,
                    stored,
                    q=q,
                    unreviewed_bands=bands,
                    as_of=as_of,
                    group_by_category=True,
                )
                timings.search.append((time.perf_counter() - start) * 1000)
            async with factory() as session:
                lists = await search_lists(session, q=q, as_of=as_of)
            for item in lists:
                conditions = item.conditions(
                    _filters(
                        unreviewed_bands=bands,
                        categories=[item.category],
                        as_of=as_of,
                        court_level=None,
                        date_from=None,
                        date_to=None,
                    )
                )
                async with factory() as session:
                    with _timed(timings, f"fulltext {item.key}"):
                        fulltext = await _fulltext_ranking(session, q, conditions, GROUP_CANDIDATES)
                    with _timed(timings, f"vector {item.key}"):
                        by_vector = await _vector_ranking(
                            session, vectors[q], embedder.model_id, conditions, GROUP_CANDIDATES
                        )
                    fused = _fuse(fulltext, by_vector, GROUP_RRF_WEIGHTS)
                    with _timed(timings, f"records {item.key}"):
                        await _records(session, fused, limit=item.quota, key=_kunye_key)
    return timings


@contextmanager
def _timed(timings: Timings, step: str) -> Iterator[None]:
    start = time.perf_counter()
    yield
    timings.steps.setdefault(step, []).append((time.perf_counter() - start) * 1000)


async def _run(args: argparse.Namespace) -> int:
    settings = get_settings()
    embedder = make_embedder(settings)
    if embedder is None:
        print("OPENAI_API_KEY is not set: the questions cannot be embedded")
        return 2
    questions = [q["question"] for q in json.loads(Path(args.file).read_text(encoding="utf-8"))]
    engine = make_engine(settings.database_url)
    try:
        timings = await measure(
            make_session_factory(engine),
            embedder,
            questions,
            bands=settings.kb_test_source_bands,
            runs=args.runs,
            as_of=date.fromisoformat(args.as_of) if args.as_of else None,
        )
    finally:
        await engine.dispose()
    print(f"{len(questions)} questions, {args.runs} runs")
    print("\n".join(timings.lines()))
    if args.json:
        result: dict[str, Any] = {"questions": len(questions), "runs": args.runs}
        result["timings_ms"] = timings.summary()
        Path(args.json).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--file", default=str(DEFAULT_FILE))
    parser.add_argument("--runs", type=int, default=3, help="searches per question (>= 1)")
    parser.add_argument("--as-of", help="YYYY-MM-DD, passed to the search (default: none)")
    parser.add_argument("--json", help="also write the summary here")
    args = parser.parse_args(argv)
    if args.runs < 1:
        parser.error("--runs must be at least 1")
    return asyncio.run(_run(args))


if __name__ == "__main__":
    sys.exit(main())
