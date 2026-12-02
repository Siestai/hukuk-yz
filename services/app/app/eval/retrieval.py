"""Retrieval eval (tasks 14, 25a): recall and MRR of `/kb/search` on the question set.

    python -m app.eval.retrieval [--file PATH] [--limit N] [--as-of DATE] [--per-category]
                                 [--category CAT] [--json PATH]

Per question, recall@k is the share of its expected sources found among the first k results; the
report is the mean over the questions, plus the misses. A source counts once however many chunks
or versions of it come back (`collapse`). The scoring functions are pure; only `expectation_status`
and `_run` touch the database.
"""

import argparse
import asyncio
import json
import re
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import ColumnElement, and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.chunk_index import EXTRACTION
from app.db import make_engine, make_session_factory
from app.embeddings import make_embedder
from app.models.chunk import Chunk
from app.models.common import Extraction, Source

# `_filters` is private to the search: the eval reads with the search's own filters. Task 25b keeps
# this name; rename it there and here together.
from app.search import (
    FILE_SHA256,
    GROUP_CATEGORIES,
    UNIT,
    UNIT_CATEGORIES,
    _filters,
    search,
    unit_label,
)
from app.settings import TestBand, get_settings

DEFAULT_FILE = Path(__file__).parents[4] / "eval" / "retrieval" / "questions.json"
KS = (5, 10, 20)
# Every type of the grouped search, each measured in its own list (task 27c).
CATEGORIES = GROUP_CATEGORIES
READABLE, NOT_READABLE, MISSING = "readable", "not_readable", "missing"
Status = Mapping[tuple[str, int], str]


def unit_matches(expected: str | None, found: str | None) -> bool:
    """A unit stands for the expected one when it is that unit, a part of it ("m.4/2" for "m.4")
    or a section below it ("m.2.5.1" for "m.2.5"); no expected unit: any unit of the document."""
    if expected is None:
        return True
    found = found or ""
    return found == expected or found.startswith((f"{expected}/", f"{expected}."))


def matches(expected: dict[str, Any], result: dict[str, Any]) -> bool:
    """Does the search result stand for the expected source? A document by its file
    (`{"category", "file_sha256", "unit"}`, task 27b: the unit as cited, "m.4", "b.2", or null
    for any unit of the document); a statute by its `ref`; a genelge section (`admin_act`) by its
    `ref` or by a section below it ("2020/8 m.2.5.1" stands for the expected "2020/8 m.2.5": the
    rule may sit in a subsection, as with the agent's `covers`); a decision by the chamber and
    the esas and karar numbers in its `ref`."""
    if result["category"] != expected["category"]:
        return False
    if "file_sha256" in expected:
        return result.get("file_sha256") == expected["file_sha256"] and unit_matches(
            expected.get("unit"), result.get("unit")
        )
    ref = result.get("ref") or ""
    if expected["category"] == "statute":
        return bool(ref == expected["ref"])
    if expected["category"] == "admin_act":
        return ref == expected["ref"] or ref.startswith(expected["ref"] + ".")
    return bool(
        re.search(rf"(?<!\d){re.escape(expected['chamber'])},", ref) is not None
        and f"E. {expected['esas']} " in f"{ref} "
        and f"K. {expected['karar']}" in ref
    )


def recall(expected: Sequence[dict[str, Any]], results: Sequence[dict[str, Any]], k: int) -> float:
    if not expected:
        return 1.0
    top = results[:k]
    return sum(any(matches(e, r) for r in top) for e in expected) / len(expected)


def label(e: dict[str, Any]) -> str:
    if "file_sha256" in e:
        return f"{e['category']} {e['file_sha256'][:12]} {e.get('unit') or '(any unit)'}"
    if e["category"] == "decision":
        return f"{e['chamber']} E. {e['esas']} K. {e['karar']}"
    return str(e["ref"])


def collapse(results: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """One hit per künye: the best-ranked result of the same category and `ref` stands for the
    article, section or decision; later chunks and versions of it are dropped."""
    seen: set[tuple[str, str]] = set()
    out: list[dict[str, Any]] = []
    for r in results:
        ref = r.get("ref") or ""
        if ref:  # a result without a ref has no künye: each counts separately
            if (r["category"], ref) in seen:
                continue
            seen.add((r["category"], ref))
        out.append(r)
    return out


def reciprocal_rank(expected: Sequence[dict[str, Any]], results: Sequence[dict[str, Any]]) -> float:
    """1 / rank of the first result that stands for any expected source; 0 when none does."""
    for i, r in enumerate(results, 1):
        if any(matches(e, r) for e in expected):
            return 1 / i
    return 0.0


def _readable(q: dict[str, Any], status: Status | None) -> list[dict[str, Any]]:
    return [
        e
        for i, e in enumerate(q["expected"])
        if status is None or status.get((q["id"], i)) == READABLE
    ]


def metrics(
    questions: Sequence[dict[str, Any]],
    ranked: Sequence[Sequence[dict[str, Any]]],
    *,
    category: str | None = None,
    status: Status | None = None,
    ks: Sequence[int] = KS,
) -> dict[str, Any]:
    """Mean recall@k and MRR over the questions that have an expected source (of `category`, and
    readable when `status` is given); the others do not count. Results are collapsed per künye."""
    recalls: dict[int, list[float]] = {k: [] for k in ks}
    rrs: list[float] = []
    for q, r in zip(questions, ranked, strict=True):
        exp = [e for e in _readable(q, status) if category in (None, e["category"])]
        if not exp:
            continue
        hits = collapse(r)
        for k in ks:
            recalls[k].append(recall(exp, hits, k))
        rrs.append(reciprocal_rank(exp, hits))
    n = len(rrs)
    return {
        "questions": n,
        "expected": sum(
            len([e for e in _readable(q, status) if category in (None, e["category"])])
            for q in questions
        ),
        **{f"recall@{k}": (sum(v) / n if n else None) for k, v in recalls.items()},
        "mrr": sum(rrs) / n if n else None,
    }


def category_share(ranked: Sequence[Sequence[dict[str, Any]]], k: int = 10) -> dict[str, float]:
    """Share of each category in the first `k` künye of every question, over all questions."""
    counts = Counter(r["category"] for hits in ranked for r in collapse(hits)[:k])
    total = sum(counts.values())
    return {c: counts[c] / total for c in CATEGORIES if total}


def unreadable(questions: Sequence[dict[str, Any]], status: Status) -> list[dict[str, str]]:
    """Expected sources the index cannot return: absent, or present but not in a readable band
    on the as-of date. Such a source caps recall below 1 whatever the ranking does."""
    return [
        {"question": q["id"], "source": label(e), "category": e["category"], "why": why}
        for q in questions
        for i, e in enumerate(q["expected"])
        if (why := status.get((q["id"], i), MISSING)) != READABLE
    ]


def report(
    questions: Sequence[dict[str, Any]], ranked: Sequence[Sequence[dict[str, Any]]]
) -> list[str]:
    lines: list[str] = []
    for k in KS[:2]:
        mean = sum(recall(q["expected"], r, k) for q, r in zip(questions, ranked, strict=True))
        share = mean / len(questions) if questions else 0.0
        lines.append(f"recall@{k}: {share:.3f} ({len(questions)} questions)")
    lines.append("misses at the last k:")
    for q, r in zip(questions, ranked, strict=True):
        missed = [e for e in q["expected"] if not any(matches(e, x) for x in r[: KS[1]])]
        for e in missed:
            lines.append(f"  {q['id']}: {label(e)}")
    return lines


def _fmt(v: float | None) -> str:
    return "  -  " if v is None else f"{v:.3f}"


def _row(name: str, m: dict[str, Any]) -> str:
    cells = " ".join(f"{k}={_fmt(m.get(k))}" for k in ("recall@5", "recall@10", "recall@20", "mrr"))
    return f"  {name:34s} {cells} (q={m['questions']}, expected={m['expected']})"


def summary(result: dict[str, Any]) -> list[str]:
    """The new report (task 25a), printed below the old lines."""
    lines = [f"as of {result['as_of']}", "all expected sources, one list:"]
    lines.append(_row("overall", result["overall"]))
    for c, m in result["by_category"].items():
        lines.append(_row(f"  {c} (in the one list)", m))
    if "in_type" in result:
        lines.append("readable expected sources only, each type searched on its own:")
        lines += [_row(c, m) for c, m in result["in_type"].items()]
    share = ", ".join(f"{c} {v:.0%}" for c, v in result["top10_share"].items())
    lines.append(f"top-10 category share (one list): {share}")
    bad = result["unreadable"]
    lines.append(f"unreadable expectations: {len(bad)}/{result['expected_total']}")
    lines += [f"  {b['question']}: {b['source']} ({b['why']})" for b in bad]
    return lines


async def expectation_status(
    db: AsyncSession,
    questions: Sequence[dict[str, Any]],
    *,
    as_of: date,
    bands: Sequence[TestBand],
) -> dict[tuple[str, int], str]:
    """Per expected source: `readable` when the search can return a chunk of it on `as_of` (the
    search's own filters: indexed source, readable band, version in force), `not_readable` when
    the index holds it but the search cannot return it, `missing` when it holds no chunk of it."""
    conditions = _filters(
        unreviewed_bands=bands,
        categories=None,
        as_of=as_of,
        court_level=None,
        date_from=None,
        date_to=None,
    )
    status: dict[tuple[str, int], str] = {}
    for q in questions:
        for i, e in enumerate(q["expected"]):
            # SQL prefilters only narrow the rows (a `_` in a ref is a LIKE wildcard and may
            # over-select); `matches()` below is the exact test.
            cond: ColumnElement[bool]
            if "file_sha256" in e:
                cond = Chunk.parent_id.in_(
                    select(Extraction.id).where(
                        Extraction.fields["file_sha256"].as_string() == e["file_sha256"]
                    )
                )
            elif e["category"] == "decision":
                cond = Chunk.ref.contains(f"E. {e['esas']}")
            elif e["category"] == "admin_act":
                cond = Chunk.ref.like(e["ref"].replace("%", "") + "%")
            else:
                cond = Chunk.ref == e["ref"]
            base = (
                select(
                    Chunk.ref, Chunk.category, FILE_SHA256.label("file_sha256"), UNIT.label("unit")
                )
                .outerjoin(
                    Extraction,
                    and_(Chunk.parent_kind == EXTRACTION, Extraction.id == Chunk.parent_id),
                )
                .where(Chunk.category == e["category"], cond)
            )
            held = [r for r in (await db.execute(base)).all() if matches(e, _as_result(r))]
            if not held:
                status[(q["id"], i)] = MISSING
                continue
            ok = (
                await db.execute(base.join(Source, Source.id == Chunk.source_id).where(*conditions))
            ).all()
            found = any(matches(e, _as_result(r)) for r in ok)
            status[(q["id"], i)] = READABLE if found else NOT_READABLE
    return status


def _as_result(row: Any) -> dict[str, Any]:
    category = row.category
    unit = row.unit if category in UNIT_CATEGORIES else None
    return {
        "category": category.value,
        "ref": row.ref,
        "file_sha256": row.file_sha256 if category in UNIT_CATEGORIES else None,
        "unit": unit_label(category, unit),
    }


async def _search_all(
    factory: Any,
    embedder: Any,
    questions: Sequence[dict[str, Any]],
    *,
    categories: list[str] | None,
    as_of: date,
    bands: Sequence[TestBand],
    limit: int,
) -> list[list[dict[str, Any]]]:
    ranked: list[list[dict[str, Any]]] = []
    for q in questions:
        async with factory() as session:
            found = await search(
                session,
                embedder,
                q=q["question"],
                unreviewed_bands=bands,
                categories=categories,
                as_of=as_of,
                limit=limit,
            )
        ranked.append([r.model_dump(mode="json") for r in found.results])
    return ranked


def build_result(
    questions: Sequence[dict[str, Any]],
    ranked: Sequence[Sequence[dict[str, Any]]],
    in_type: Mapping[str, Sequence[Sequence[dict[str, Any]]]],
    status: Status,
    as_of: date,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "as_of": as_of.isoformat(),
        "questions": len(questions),
        "overall": metrics(questions, ranked),
        "by_category": {c: metrics(questions, ranked, category=c) for c in CATEGORIES},
        "top10_share": category_share(ranked),
        "expected_total": sum(len(q["expected"]) for q in questions),
        "unreadable": unreadable(questions, status),
    }
    if in_type:
        result["in_type"] = {
            c: metrics(questions, r, category=c, status=status) for c, r in in_type.items()
        }
    return result


async def _run(args: argparse.Namespace) -> int:
    settings = get_settings()
    embedder = make_embedder(settings)
    if embedder is None:
        print("OPENAI_API_KEY is not set: the questions cannot be embedded")
        return 2
    as_of = date.fromisoformat(args.as_of) if args.as_of else date.today()
    questions = json.loads(Path(args.file).read_text(encoding="utf-8"))
    if args.category:
        questions = [
            {**q, "expected": [e for e in q["expected"] if e["category"] == args.category]}
            for q in questions
        ]
        questions = [q for q in questions if q["expected"]]
    if not questions:
        print(
            "no question left to run"
            + (f" for --category {args.category}" if args.category else "")
            + f" in {args.file}"
        )
        return 2
    bands = settings.kb_test_source_bands
    engine = make_engine(settings.database_url)
    try:
        factory = make_session_factory(engine)
        ranked = await _search_all(
            factory,
            embedder,
            questions,
            categories=[args.category] if args.category else None,
            as_of=as_of,
            bands=bands,
            limit=args.limit,
        )
        in_type: dict[str, list[list[dict[str, Any]]]] = {}
        if args.per_category or args.category:
            for c in [args.category] if args.category else CATEGORIES:
                in_type[c] = await _search_all(
                    factory,
                    embedder,
                    questions,
                    categories=[c],
                    as_of=as_of,
                    bands=bands,
                    limit=args.limit,
                )
        async with factory() as session:
            status = await expectation_status(session, questions, as_of=as_of, bands=bands)
    finally:
        await engine.dispose()
    result = build_result(questions, ranked, in_type, status, as_of)
    print("\n".join(report(questions, ranked)))
    print("\n".join(summary(result)))
    if args.json:
        Path(args.json).write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--file", default=str(DEFAULT_FILE))
    parser.add_argument("--limit", type=int, default=KS[-1], help="results per search (>= 20)")
    parser.add_argument("--as-of", help="YYYY-MM-DD, the day the law is read on (default today)")
    parser.add_argument(
        "--per-category", action="store_true", help="also search each source type on its own"
    )
    parser.add_argument("--category", choices=CATEGORIES, help="only this source type")
    parser.add_argument("--json", help="write the full result as JSON to this path")
    args = parser.parse_args(argv)
    if args.limit < KS[-1]:
        parser.error(f"--limit must be at least {KS[-1]} (recall@{KS[-1]} needs that many results)")
    return asyncio.run(_run(args))


if __name__ == "__main__":
    sys.exit(main())
