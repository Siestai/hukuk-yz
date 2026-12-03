"""The search latency script (task 27a): `app.eval.latency`. The database test is skipped when
DATABASE_URL is unset; CI sets it."""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.eval.latency import _stats, measure
from hukuk_models import KB_RESULT_ORDER
from tests.conftest import FakeEmbedder
from tests.test_chunk_index import load_decision
from tests.test_search import index_all


def test_stats_are_the_median_and_the_nearest_rank_p95() -> None:
    assert _stats([3.0, 1.0, 2.0]) == {"n": 3, "median": 2.0, "p95": 3.0}
    values = [float(v) for v in range(1, 101)]
    assert _stats(values) == {"n": 100, "median": 50.5, "p95": 95.0}


async def test_measure_times_every_run_and_category(
    kb_factory: async_sessionmaker[AsyncSession], fake_embedder: FakeEmbedder
) -> None:
    await load_decision(kb_factory)
    await index_all(kb_factory, fake_embedder, articles=False)
    timings = await measure(
        kb_factory, fake_embedder, ["işe iade kıdem", "fazla çalışma"], bands=("high",), runs=2
    )
    assert len(timings.embed) == 2 and len(timings.search) == 4
    # Every list of the search (task 27e: the laws in two lists), each step timed on its own.
    lists = [*KB_RESULT_ORDER]
    assert set(timings.steps) == {
        f"{s} {k}" for s in ("fulltext", "vector", "records") for k in lists
    }
    assert all(len(v) == 4 for v in timings.steps.values())
    lines = timings.lines()
    assert lines[0].split() == ["step", "n", "median", "ms", "p95", "ms"]
    assert any(line.startswith("vector decision") for line in lines)
    # the question was embedded once, not once per run
    assert len(fake_embedder.calls) == 1 + 2
