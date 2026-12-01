"""`GET /kb/search?group_by_category=true` (task 25b): each source type searched on its own,
a quota of each, one hit per künye; task 27c: regulations and general letters are their own
lists. The database tests are skipped when DATABASE_URL is unset; CI sets it."""

import uuid
from collections.abc import AsyncIterator
from datetime import date
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth import hash_password
from app.db import make_engine
from app.embeddings import Embedder, get_embedder
from app.main import app
from app.models.user import AppUser, UserRole
from app.search import GROUP_CATEGORIES, _filters, _vector_ranking
from app.search import search as search_kb
from app.settings import Settings, get_settings
from tests.conftest import FakeEmbedder
from tests.test_chunk_index import SUMMARY, load_decision
from tests.test_search import TEST_BANDS, index_all

Factory = async_sessionmaker[AsyncSession]
PASSWORD = "correct horse battery"
Q = "kıdem tazminatı"


async def add(
    factory: Factory,
    category: str,
    ref: str,
    body: str = "kıdem tazminatı hakkı",
    *,
    domain: str | None = None,
    parent_id: uuid.UUID | None = None,
    valid_from: str | None = None,
    court_level: str | None = None,
) -> None:
    """One approved chunk of `category` with the künye `ref`."""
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
                "ordinal, char_start, char_end, text, text_hash, title, ref, domain, valid_from, "
                "court_level) VALUES (:c, 'decision', :p, :s, 'body', 'public', 0, 0, 5, :b, :h, "
                ":t, :r, CAST(:d AS decision_domain), CAST(:v AS date), "
                "CAST(:l AS court_level))"
            ),
            {
                "c": category,
                "p": parent_id or uuid.uuid4(),
                "s": source_id,
                "b": body,
                "h": f"{ref}-{uuid.uuid4()}",
                "t": ref,
                "r": ref,
                "d": domain,
                "v": date.fromisoformat(valid_from) if valid_from else None,
                "l": court_level,
            },
        )
        await session.commit()


async def grouped(factory: Factory, **kwargs: Any) -> dict[str, list[str | None]]:
    async with factory() as session:
        found = await search_kb(
            session, None, q=Q, unreviewed_bands=(), group_by_category=True, **kwargs
        )
    assert found.groups is not None
    # `results` is the groups one after the other
    assert [r.ref for r in found.results] == [r.ref for rs in found.groups.values() for r in rs]
    return {category: [r.ref for r in rs] for category, rs in found.groups.items()}


REG = "yonetmelik-yillik-ucretli-izin-yonetmeligi"
LETTER = "genel-yazi-2024-11-19-106354419"


async def fill(factory: Factory) -> None:
    for n in range(8):
        await add(factory, "statute", f"4857 m.{n + 1}")
    for n in range(4):
        await add(factory, "regulation", f"{REG} m.{n + 1}")
    for n in range(6):
        await add(factory, "admin_act", f"2020/8 m.{n + 1}")
    for n in range(4):
        await add(factory, "general_letter", f"{LETTER} b.{n + 1}")
    for n in range(6):
        await add(factory, "decision", f"Yargıtay 9. HD, E. 2020/{n + 1}")


async def test_each_category_has_its_own_list_with_its_own_quota(kb_factory: Factory) -> None:
    await fill(kb_factory)
    lists = await grouped(kb_factory)
    # K10 order, the decisions apart (task 27c).
    assert list(lists) == ["statute", "regulation", "admin_act", "general_letter", "decision"]
    assert [len(v) for v in lists.values()] == [4, 2, 3, 2, 3]  # the defaults
    assert all((ref or "").startswith("4857") for ref in lists["statute"])
    assert all((ref or "").startswith(REG) for ref in lists["regulation"])
    assert all((ref or "").startswith("2020/8") for ref in lists["admin_act"])
    assert all((ref or "").startswith(LETTER) for ref in lists["general_letter"])
    assert all((ref or "").startswith("Yargıtay") for ref in lists["decision"])

    lists = await grouped(
        kb_factory,
        limits={"statute": 6, "regulation": 3, "admin_act": 1, "general_letter": 0, "decision": 0},
    )
    assert [len(lists["statute"]), len(lists["regulation"]), len(lists["admin_act"])] == [6, 3, 1]
    assert "decision" not in lists and "general_letter" not in lists  # a quota of 0 skips it


async def test_many_general_letters_do_not_push_statutes_or_genelges_out(
    kb_factory: Factory,
) -> None:
    """Task 27c: a new type is its own list. Thirty letters that match better than every statute
    and genelge section fill their own two slots and nothing else."""
    for n in range(30):
        await add(kb_factory, "general_letter", f"{LETTER} b.{n + 1}", "kıdem tazminatı " * 4)
    for n in range(10):
        await add(kb_factory, "regulation", f"{REG} m.{n + 1}", "kıdem tazminatı " * 3)
    await add(kb_factory, "statute", "4857 m.1", "tazminat")
    await add(kb_factory, "statute", "1475 m.14", "kıdem")
    await add(kb_factory, "admin_act", "2020/8 m.1", "tazminat")
    async with kb_factory() as session:
        single = await search_kb(session, None, q=Q, unreviewed_bands=(), limit=10)
    assert {r.category for r in single.results} <= {"general_letter", "regulation"}

    lists = await grouped(kb_factory)

    assert sorted(lists["statute"], key=str) == ["1475 m.14", "4857 m.1"]
    assert lists["admin_act"] == ["2020/8 m.1"]
    assert len(lists["general_letter"]) == 2 and len(lists["regulation"]) == 2
    assert all((ref or "").startswith(LETTER) for ref in lists["general_letter"])


async def test_a_strong_category_does_not_push_the_others_out(kb_factory: Factory) -> None:
    for n in range(12):
        await add(kb_factory, "statute", f"4857 m.{n + 1}", "kıdem tazminatı kıdem tazminatı")
    await add(kb_factory, "decision", "Yargıtay 9. HD, E. 2020/1", "tazminat")
    async with kb_factory() as session:
        single = await search_kb(session, None, q=Q, unreviewed_bands=(), limit=5)
    assert {r.category for r in single.results} == {"statute"}
    assert (await grouped(kb_factory))["decision"] == ["Yargıtay 9. HD, E. 2020/1"]


async def test_the_category_filter_limits_the_searched_categories(kb_factory: Factory) -> None:
    await fill(kb_factory)
    assert list(await grouped(kb_factory, categories=["decision", "statute"])) == [
        "statute",
        "decision",
    ]


async def test_one_hit_per_kunye_whatever_the_version_or_the_chunk(kb_factory: Factory) -> None:
    article = uuid.uuid4()
    # Two versions of one article and a second chunk of the same version: one künye.
    await add(kb_factory, "statute", "4857 m.18", valid_from="2016-05-13", parent_id=article)
    await add(kb_factory, "statute", "4857 m.18", valid_from="2018-01-01", parent_id=article)
    await add(
        kb_factory, "statute", "4857 m.18", "kıdem", valid_from="2018-01-01", parent_id=article
    )
    await add(kb_factory, "statute", "4857 m.17")
    assert sorted((await grouped(kb_factory))["statute"], key=str) == ["4857 m.17", "4857 m.18"]
    async with kb_factory() as session:
        single = await search_kb(session, None, q=Q, unreviewed_bands=(), categories=["statute"])
    assert [r.ref for r in single.results].count(
        "4857 m.18"
    ) > 1  # the single list repeats the künye


async def test_the_default_response_has_no_groups(kb_factory: Factory) -> None:
    await fill(kb_factory)
    async with kb_factory() as session:
        found = await search_kb(session, None, q=Q, unreviewed_bands=(), limit=20)
    assert found.groups is None and len(found.results) == 20


async def test_the_domain_filter_applies_to_the_decision_list_only(kb_factory: Factory) -> None:
    await add(kb_factory, "decision", "SS", domain="sosyal_guvenlik")
    await add(kb_factory, "decision", "LAB", domain="is_hukuku")
    await add(kb_factory, "decision", "MIX", domain="karma")
    await add(kb_factory, "statute", "5510 m.1")
    lists = await grouped(kb_factory, domain="sosyal_guvenlik")
    assert sorted(lists["decision"], key=str) == ["MIX", "SS"]
    assert lists["statute"] == ["5510 m.1"]


async def test_authority_weights_still_order_the_decision_list(kb_factory: Factory) -> None:
    await add(kb_factory, "decision", "daire", court_level="daire")
    await add(kb_factory, "decision", "AYM", court_level="aym")
    await add(kb_factory, "decision", "ilk", court_level="ilk_derece")
    assert (await grouped(kb_factory))["decision"] == ["AYM", "daire", "ilk"]


async def test_grouped_search_equals_each_category_searched_alone(kb_factory: Factory) -> None:
    await fill(kb_factory)
    both = await grouped(kb_factory)
    for category in GROUP_CATEGORIES:
        alone = await grouped(kb_factory, categories=[category])
        assert alone == {category: both[category]}


async def test_a_category_with_fewer_hits_than_its_quota_keeps_empty_slots(
    kb_factory: Factory,
) -> None:
    await add(kb_factory, "statute", "4857 m.1")
    await add(kb_factory, "statute", "4857 m.2")
    for n in range(8):
        await add(kb_factory, "decision", f"Yargıtay 9. HD, E. 2020/{n + 1}")
    lists = await grouped(kb_factory)
    # 2 statutes against a quota of 4: the two slots go to no other category.
    assert [len(lists["statute"]), len(lists["decision"])] == [2, 3]


async def test_a_filtered_vector_query_returns_statutes_though_decisions_are_closer(
    kb_factory: Factory,
) -> None:
    for n in range(60):
        await add(kb_factory, "decision", f"Yargıtay 9. HD, E. 2020/{n + 1}", Q)
    for n in range(3):
        await add(kb_factory, "statute", f"4857 m.{n + 1}", "tamamen başka konu")
    embedder = FakeEmbedder()
    async with kb_factory() as session:
        rows = (await session.execute(text("SELECT id, text FROM chunk"))).all()
        for chunk_id, body in rows:
            vector = (await embedder.embed([body])).vectors[0]
            await session.execute(
                text(
                    "UPDATE chunk SET embedding = CAST(:v AS vector), embedding_model = :m "
                    "WHERE id = :i"
                ),
                {"v": str(vector), "m": embedder.model_id, "i": chunk_id},
            )
        await session.commit()
        query = (await embedder.embed([Q])).vectors[0]
        conditions = _filters(
            unreviewed_bands=(),
            categories=["statute"],
            as_of=None,
            court_level=None,
            date_from=None,
            date_to=None,
        )
        found = await _vector_ranking(session, query, embedder.model_id, conditions, 10)
    assert len(found) == 3


# --- through the API ---------------------------------------------------------------------------


@pytest.fixture
async def client(database_url: str, kb_factory: Factory) -> AsyncIterator[httpx.AsyncClient]:
    app.state.engine = make_engine(database_url)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="https://test"
        ) as c:
            yield c
    finally:
        app.dependency_overrides.clear()
        await app.state.engine.dispose()


@pytest.fixture
async def headers(client: httpx.AsyncClient, kb_factory: Factory) -> dict[str, str]:
    async with kb_factory() as session:
        session.add(
            AppUser(
                email="user@x.test",
                display_name="User",
                role=UserRole.reviewer,
                password_hash=hash_password(PASSWORD),
            )
        )
        await session.commit()
    response = await client.post("/auth/login", json={"email": "user@x.test", "password": PASSWORD})
    assert response.status_code == 200
    client.cookies.clear()
    return {"Authorization": f"Bearer {response.json()['token']}"}


async def test_the_api_returns_groups_and_hides_the_editorial_summary(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    kb_factory: Factory,
    fake_embedder: FakeEmbedder,
) -> None:
    app.dependency_overrides[get_settings] = lambda: Settings(kb_test_source_bands=TEST_BANDS)
    embedder: Embedder = fake_embedder
    app.dependency_overrides[get_embedder] = lambda: embedder
    await load_decision(kb_factory)
    await index_all(kb_factory, fake_embedder, articles=False)
    await add(kb_factory, "statute", "4857 m.18", "kıdem şartı madde 18")

    response = await client.get(
        "/kb/search",
        params={
            "q": "Editoryal özet kıdem şartı madde 18",
            "group_by_category": "true",
            "limit_statute": 2,
            "limit_decision": 1,
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] == "hybrid"
    assert set(body["groups"]) <= set(GROUP_CATEGORIES)
    assert len(body["groups"]["statute"]) == 1 and len(body["groups"]["decision"]) == 1
    assert body["results"] == [r for g in body["groups"].values() for r in g]
    assert SUMMARY not in response.text  # the internal_only summary stays hidden
    plain = (await client.get("/kb/search", params={"q": "kıdem"}, headers=headers)).json()
    assert plain["groups"] is None


async def test_the_api_takes_a_quota_for_regulations_and_general_letters(
    client: httpx.AsyncClient, headers: dict[str, str], kb_factory: Factory
) -> None:
    await fill(kb_factory)

    response = await client.get(
        "/kb/search",
        params={
            "q": Q,
            "group_by_category": "true",
            "limit_regulation": 1,
            "limit_general_letter": 3,
            "limit_decision": 0,
        },
        headers=headers,
    )

    assert response.status_code == 200, response.text
    groups = response.json()["groups"]
    assert list(groups) == ["statute", "regulation", "admin_act", "general_letter"]
    assert [len(groups[c]) for c in groups] == [4, 1, 3, 3]
    for bad in ({"limit_regulation": -1}, {"limit_general_letter": 51}):
        rejected = await client.get(
            "/kb/search", params={"q": Q, "group_by_category": "true", **bad}, headers=headers
        )
        assert rejected.status_code == 422
