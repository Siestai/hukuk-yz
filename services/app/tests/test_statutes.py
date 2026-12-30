"""Statute API (task 11b). The database tests are skipped when DATABASE_URL is unset; CI sets it.

The corpus test at the end also needs a real `statutes.jsonl` (`hukuk-ingest statutes ...`); CI
has none and skips it. Run it with

    DATABASE_URL=... HUKUK_STATUTES_JSONL=data/work/statutes/statutes.jsonl \\
        uv run pytest services/app/tests/test_statutes.py -k golden
"""

import os
import uuid
from collections.abc import AsyncIterator, Callable, Iterator
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agent.kb import HttpKbClient
from app.auth import hash_password
from app.db import make_engine
from app.kb import reject_statute_article
from app.loaders import statutes as statute_loader
from app.loaders.statutes_report import StatuteCounts
from app.main import app
from app.models.user import AppUser, UserRole
from app.settings import Settings, get_settings
from app.statutes import normalize_article_no
from hukuk_ingest.statutes.golden import check_golden, load_golden
from hukuk_models import Band

PASSWORD = "correct horse battery"
Factory = async_sessionmaker[AsyncSession]


@pytest.mark.parametrize(
    ("raw", "canonical"),
    [
        ("18", "18"),
        ("18/A", "18/A"),
        ("18-a", "18/A"),
        ("Geçici 4", "Geçici 4"),
        ("gecici-4", "Geçici 4"),
        ("Gecici 4", "Geçici 4"),
        ("GECICI_4", "Geçici 4"),
        ("ek-2", "Ek 2"),
        ("Ek 2", "Ek 2"),
        ("ek-2-b", "Ek 2/B"),
        ("geçici 4", "Geçici 4"),
        ("GEÇİCİ 4", "Geçici 4"),
        ("GECİCİ 4", "Geçici 4"),
        ("Gecici-4", "Geçici 4"),
        ("EK 2", "Ek 2"),
        ("gecici-79-2", "Geçici 79 (2)"),
        ("Geçici 79 (2)", "Geçici 79 (2)"),
        ("GEÇİCİ 79(2)", "Geçici 79 (2)"),
        ("18-ı", "18/I"),
        ("18-i", "18/İ"),
        ("  Geçici   104 ", "Geçici 104"),
        ("madde 4", "madde 4"),  # not an alias: left to the lookup, which will not find it
    ],
)
def test_ascii_aliases_are_normalized_to_the_canonical_article_number(
    raw: str, canonical: str
) -> None:
    assert normalize_article_no(raw) == canonical


@pytest.fixture
async def client(database_url: str, kb_factory: Factory) -> AsyncIterator[httpx.AsyncClient]:
    app.state.engine = make_engine(database_url)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="https://test"
        ) as c:
            yield c
    finally:
        await app.state.engine.dispose()


@pytest.fixture
async def headers(client: httpx.AsyncClient, kb_factory: Factory) -> dict[str, str]:
    """A logged-in user without any review role: the API asks for a login only."""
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
    client.cookies.clear()  # the tests authenticate with the Bearer token only
    return {"Authorization": f"Bearer {response.json()['token']}"}


async def _get(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    article: str,
    as_of: str,
    number: str = "4857",
) -> httpx.Response:
    return await client.get(
        f"/statutes/{number}/articles/{article}", params={"as_of": as_of}, headers=headers
    )


# Golden queries of the reduced fixture (fixtures/statutes_fixture.jsonl): article, date,
# status, a phrase of the text for `found` / the stub for a repealed article.
FOUND = [
    ("18", "2016-05-13", "Madde 18 eski"),
    ("18", "2017-12-31", "Madde 18 eski"),
    ("18", "2018-01-01", "Madde 18 yeni"),
    ("Geçici 1", "2009-12-31", "Geçici Madde 1 geçerli"),
    ("Ek 2", "2016-05-13", "Ek Madde 2"),
]


@pytest.mark.parametrize(("article", "day", "phrase"), FOUND)
async def test_found_returns_the_text_in_force_on_the_date(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    statutes_published: dict[str, uuid.UUID],
    article: str,
    day: str,
    phrase: str,
) -> None:
    response = await _get(client, headers, article, day)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "found"
    assert phrase in body["version"]["text"]
    assert body["version"]["valid_from"] <= day
    assert body["confidence"] == body["version"]["confidence"]
    assert body["latest_snapshot_date"] == "2026-04-22"
    assert body["stale"] is False
    assert "reason" not in body and "gap" not in body
    assert body["review_status"] == "approved" and "band" not in body


async def test_a_found_version_carries_its_label_evidence_and_footnotes(
    client: httpx.AsyncClient, headers: dict[str, str], statutes_published: dict[str, uuid.UUID]
) -> None:
    body = (await _get(client, headers, "18", "2020-01-01")).json()
    version = body["version"]
    assert version["amending_ref"] == "7036 (12/10/2017)"
    assert version["heading"] == "Feshin geçerli sebebe dayandırılması"
    assert (version["valid_from"], version["valid_to"]) == ("2018-01-01", None)
    assert version["evidence"]["basis"] == "exception"
    assert version["evidence"]["amendments"][0]["law"] == "7036"
    assert version["footnotes"] == [{"marker": "1", "text": "Dipnot metni."}]
    assert (version["warnings"], body["confidence"]) == (["exception_effective"], "medium")
    low = (await _get(client, headers, "Ek 2", "2020-01-01")).json()
    assert low["confidence"] == "low"  # the consumer must see it


@pytest.mark.parametrize(
    ("article", "day", "start", "end"),
    [
        ("18", "2003-06-10", "2003-06-10", "2016-05-13"),
        ("18", "2014-01-01", "2003-06-10", "2016-05-13"),
        ("18", "2016-05-12", "2003-06-10", "2016-05-13"),
        ("Ek 2", "2010-01-01", None, "2016-05-13"),
    ],
)
async def test_a_gap_names_the_known_amendments_and_carries_no_text(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    statutes_published: dict[str, uuid.UUID],
    article: str,
    day: str,
    start: str | None,
    end: str,
) -> None:
    response = await _get(client, headers, article, day)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "gap"
    assert body["gap"]["from"] == start and body["gap"]["to"] == end
    assert body["gap"]["reason"] == "before_earliest_snapshot"
    assert set(body["gap"]) == {"from", "to", "reason", "known_amendments"}
    assert set(body) == {"status", "gap", "latest_snapshot_date", "stale", "review_status"}
    assert "text" not in response.text and "eski metin" not in response.text
    if article == "18":
        assert body["gap"]["known_amendments"] == [
            {"law": "6552", "date": "2014-09-10", "kind": "ek", "scope": "cümle"}
        ]


async def test_a_date_after_the_newest_snapshot_is_found_but_stale(
    client: httpx.AsyncClient, headers: dict[str, str], statutes_published: dict[str, uuid.UUID]
) -> None:
    body = (await _get(client, headers, "18", "2026-04-23")).json()
    assert (body["status"], body["stale"]) == ("found", True)
    assert "Madde 18 yeni" in body["version"]["text"]


async def test_not_in_force_before_the_article_existed_and_after_it_was_repealed(
    client: httpx.AsyncClient, headers: dict[str, str], statutes_published: dict[str, uuid.UUID]
) -> None:
    before = (await _get(client, headers, "18", "2003-06-09")).json()
    assert before["status"] == "not_in_force"
    assert set(before) == {"status", "latest_snapshot_date", "stale", "review_status"}
    repealed = (await _get(client, headers, "Geçici 1", "2010-01-01")).json()
    assert (repealed["status"], repealed["reason"]) == ("not_in_force", "repealed")
    assert repealed["version"]["change_kind"] == "repealed"
    assert "confidence" not in repealed


async def test_an_article_that_is_not_published_is_unknown_with_a_reason(
    client: httpx.AsyncClient, headers: dict[str, str], statutes_published: dict[str, uuid.UUID]
) -> None:
    for article in ("5", "99"):  # loaded but never approved; not in the fixture at all
        response = await _get(client, headers, article, "2020-01-01")
        assert response.status_code == 200
        assert response.json() == {"status": "unknown_article", "reason": "not_published"}


@pytest.fixture
def source_bands() -> Iterator[Callable[[tuple[str, ...]], None]]:
    """`source_bands(("high", "medium"))`: the app runs with that KB_TEST_SOURCE_BANDS."""

    def set_up(bands: tuple[str, ...]) -> None:
        configured = Settings.model_validate(
            {**get_settings().model_dump(), "kb_test_source_bands": bands}
        )
        app.dependency_overrides[get_settings] = lambda: configured

    yield set_up
    app.dependency_overrides.pop(get_settings, None)


async def test_an_unreviewed_article_is_read_only_in_a_listed_band(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    statutes_loaded: dict[str, uuid.UUID],
    source_bands: Callable[[tuple[str, ...]], None],
) -> None:
    # nothing of the statute is published: without the setting it does not exist for a reader
    assert (await _get(client, headers, "18", "2020-01-01")).status_code == 404
    source_bands(("high",))
    assert (await _get(client, headers, "18", "2020-01-01")).status_code == 404  # medium
    source_bands(("high", "medium"))
    body = (await _get(client, headers, "18", "2020-01-01")).json()
    assert (body["status"], body["review_status"], body["band"]) == ("found", "analyzed", "medium")
    version = body["version"]
    assert version["text"] == "Madde 18 yeni metin." and "id" not in version
    # no published row to name: the extraction that was read is the record to cite and open
    assert body["extraction_id"] == str(statutes_loaded["18"])
    assert (version["valid_from"], version["valid_to"]) == ("2018-01-01", None)
    assert version["amending_ref"] == "7036 (12/10/2017)"
    assert version["evidence"]["amendments"][0]["law"] == "7036"
    assert (body["confidence"], body["latest_snapshot_date"], body["stale"]) == (
        "medium",
        "2026-04-22",
        False,
    )
    # md.4: the version in force on the date (half-open: the new text starts on its first day),
    # a gap without text, nothing before the article
    old = (await _get(client, headers, "18", "2017-12-31")).json()
    assert old["version"]["text"] == "Madde 18 eski metin." and old["band"] == "medium"
    first_day = (await _get(client, headers, "18", "2018-01-01")).json()
    assert first_day["version"]["text"] == "Madde 18 yeni metin."
    gap = await _get(client, headers, "18", "2014-01-01")
    assert gap.json()["status"] == "gap" and "version" not in gap.json()
    assert (gap.json()["review_status"], gap.json()["band"]) == ("analyzed", "medium")
    assert "metin" not in gap.text
    assert (await _get(client, headers, "18", "2003-06-09")).json()["status"] == "not_in_force"
    repealed = (await _get(client, headers, "gecici-1", "2010-01-01")).json()
    assert (repealed["status"], repealed["reason"]) == ("not_in_force", "repealed")
    assert (repealed["review_status"], repealed["band"]) == ("analyzed", "high")
    # the low band is read only when the setting names it (task 38)
    assert (await _get(client, headers, "Ek 2", "2020-01-01")).status_code == 404
    source_bands(("high", "medium", "low"))
    ek2 = (await _get(client, headers, "Ek 2", "2020-01-01")).json()
    assert (ek2["review_status"], ek2["band"], ek2["status"]) == ("analyzed", "low", "found")


async def test_a_rejected_article_is_never_read(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    kb_factory: Factory,
    statutes_loaded: dict[str, uuid.UUID],
    reviewer: AppUser,
    source_bands: Callable[[tuple[str, ...]], None],
) -> None:
    source_bands(("high", "medium"))
    assert (await _get(client, headers, "5", "2020-01-01")).json()["status"] == "found"
    async with kb_factory() as session:
        await reject_statute_article(session, statutes_loaded["5"], reviewer.id, "wrong text")
        await session.commit()
    assert (await _get(client, headers, "5", "2020-01-01")).status_code == 404
    # a rejected article stays unread when `low` is read as well
    source_bands(("high", "medium", "low"))
    assert (await _get(client, headers, "5", "2020-01-01")).status_code == 404


async def test_a_published_article_wins_over_a_newer_unreviewed_extraction(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    kb_factory: Factory,
    statutes_published: dict[str, uuid.UUID],
    statute_record: dict[str, Any],
    source_bands: Callable[[tuple[str, ...]], None],
) -> None:
    newer = {**statute_record, "parser_version": "2"}
    newer["articles"] = [
        {**a, "versions": [{**v, "text": "Yeni çıkarım."} for v in a["versions"]]}
        for a in statute_record["articles"]
    ]
    await statute_loader.load(kb_factory, statute_loader.prepare([newer]), {}, StatuteCounts())
    source_bands(("high", "medium"))
    body = (await _get(client, headers, "18", "2020-01-01")).json()
    assert (body["review_status"], body["version"]["text"]) == ("approved", "Madde 18 yeni metin.")
    assert "band" not in body and uuid.UUID(body["version"]["id"])
    assert "extraction_id" not in body
    # published in the low band: still read, as before
    assert (await _get(client, headers, "Ek 2", "2020-01-01")).json()["status"] == "found"
    # never approved: its newest extraction is the readable one
    unreviewed = (await _get(client, headers, "5", "2020-01-01")).json()
    assert (unreviewed["review_status"], unreviewed["version"]["text"]) == (
        "analyzed",
        "Yeni çıkarım.",
    )


async def test_an_undated_unreviewed_version_never_reads_as_not_in_force(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    kb_factory: Factory,
    statute_record: dict[str, Any],
    source_bands: Callable[[tuple[str, ...]], None],
) -> None:
    """md.4: "start date unknown" is not "not in force". A day that no dated version and no gap
    of such a timeline covers is not answered at all."""
    undated = {**statute_record}
    undated["articles"] = [
        {**a, "versions": [{**a["versions"][0], "valid_from": None}, *a["versions"][1:]]}
        if a["article_no"] in ("5", "18")
        else a
        for a in statute_record["articles"]
    ]
    await statute_loader.load(kb_factory, statute_loader.prepare([undated]), {}, StatuteCounts())
    source_bands(("high", "medium"))
    # "5": its only version is undated
    assert (await _get(client, headers, "5", "2020-01-01")).status_code == 404
    # "18": the earlier version is undated; the dated one and the gap are still read
    found = (await _get(client, headers, "18", "2020-01-01")).json()
    assert (found["status"], found["version"]["text"]) == ("found", "Madde 18 yeni metin.")
    assert (await _get(client, headers, "18", "2014-01-01")).json()["status"] == "gap"
    for day in ("2003-06-09", "2017-06-01"):  # before the gap; where the undated version was
        response = await _get(client, headers, "18", day)
        assert response.status_code == 404, day
        assert "not_in_force" not in response.text


@pytest.mark.parametrize(
    "article",
    ["Ge%C3%A7ici%201", "Geçici 1", "gecici-1", "Gecici%201", "GECICI_1", "GEÇİCİ 1", "geçici 1"],
)
async def test_an_article_number_may_be_encoded_or_an_ascii_alias(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    statutes_published: dict[str, uuid.UUID],
    article: str,
) -> None:
    body = (await _get(client, headers, article, "2009-12-31")).json()
    assert body["status"] == "found"
    assert "Geçici Madde 1" in body["version"]["text"]
    ek = (await _get(client, headers, "ek-2", "2020-01-01")).json()
    assert "Ek Madde 2" in ek["version"]["text"]


async def test_errors_are_codes(
    client: httpx.AsyncClient, headers: dict[str, str], statutes_published: dict[str, uuid.UUID]
) -> None:
    unknown = await _get(client, headers, "18", "2020-01-01", number="9999")
    assert unknown.status_code == 404
    assert unknown.json() == {"error": {"code": "statute_not_found", "params": {"number": "9999"}}}
    for bad in ("2020-13-01", "20200101", "2020-1-1", "2014-W01-1", "yesterday", ""):
        response = await _get(client, headers, "18", bad)
        assert response.status_code == 422, bad
        assert response.json() == {"error": {"code": "invalid_date", "params": {"field": "as_of"}}}
    missing = await client.get("/statutes/4857/articles/18", headers=headers)
    assert (missing.status_code, missing.json()["error"]["code"]) == (422, "validation_error")


async def test_the_api_asks_for_a_login(
    client: httpx.AsyncClient, statutes_published: dict[str, uuid.UUID]
) -> None:
    response = await client.get("/statutes/4857/articles/18", params={"as_of": "2020-01-01"})
    assert (response.status_code, response.json()["error"]["code"]) == (401, "unauthorized")


GOLDEN = Path(__file__).parents[3] / "packages/ingest/tests/fixtures/statutes/golden.toml"
STATUTES_JSONL = os.environ.get("HUKUK_STATUTES_JSONL")


@pytest.mark.skipif(not STATUTES_JSONL, reason="HUKUK_STATUTES_JSONL (real statutes.jsonl) not set")
async def test_golden_queries_through_the_database_and_the_api(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    kb_factory: Factory,
    reviewer: AppUser,
) -> None:
    """The golden set of the ingest tests, but through load -> approve -> publish -> HTTP."""
    assert STATUTES_JSONL
    records, errors = statute_loader.read_records(Path(STATUTES_JSONL))
    assert not errors
    counts = StatuteCounts()
    await statute_loader.load(kb_factory, statute_loader.prepare(records), {}, counts)
    bands: tuple[Band, ...] = ("high", "medium", "low")
    for band in bands:
        await statute_loader.approve_band(kb_factory, band, reviewer.id, counts)
    failures = [f"publish failed {ref}: {reason}" for ref, reason in counts.publish_failed]
    for q in load_golden(GOLDEN):
        response = await _get(client, headers, q["article"], str(q["as_of"]), number=q["statute"])
        if response.status_code != 200:
            failures.append(f"{q['statute']} m.{q['article']}: HTTP {response.status_code}")
        elif failure := check_golden(q, response.json()):
            failures.append(failure)
    assert not failures, "\n".join(failures)


async def test_service_key_reads_full_published_article_without_session(
    client: httpx.AsyncClient,
    statutes_published: dict[str, uuid.UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = get_settings()
    configured = Settings.model_validate(
        {**original.model_dump(), "kb_service_key": SecretStr("test-kb-key-for-task-18")}
    )
    app.dependency_overrides[get_settings] = lambda: configured
    try:
        path = "/statutes/4857/articles/18?as_of=2020-01-01"
        assert (await client.get(path)).status_code == 401
        assert (await client.get(path, headers={"X-Service-Key": "wrong"})).status_code == 401
        response = await client.get(path, headers={"X-Service-Key": "test-kb-key-for-task-18"})
        assert response.status_code == 200
        assert response.json()["version"]["text"] == "Madde 18 yeni metin."
        assert uuid.UUID(response.json()["version"]["id"])
        assert (
            await client.get(
                "/review/decisions", headers={"X-Service-Key": "test-kb-key-for-task-18"}
            )
        ).status_code == 401
    finally:
        app.dependency_overrides.pop(get_settings, None)


class _Recording(httpx.AsyncBaseTransport):
    """The app over ASGI, remembering what the client asked and how the route answered."""

    def __init__(self) -> None:
        self.asgi = httpx.ASGITransport(app=app)
        self.seen: list[tuple[str, int]] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        response = await self.asgi.handle_async_request(request)
        self.seen.append((request.url.raw_path.decode(), response.status_code))
        return response


@pytest.mark.parametrize(
    ("article", "path", "found"),
    [
        ("Geçici 1", "/statutes/4857/articles/Ge%C3%A7ici%201", True),
        ("18/A", "/statutes/4857/articles/18/A", False),
        ("Geçici 79 (2)", "/statutes/4857/articles/Ge%C3%A7ici%2079%20%282%29", False),
    ],
)
async def test_the_agent_client_reaches_the_route_with_any_article_number(
    client: httpx.AsyncClient,
    statutes_published: dict[str, uuid.UUID],
    article: str,
    path: str,
    found: bool,
) -> None:
    configured = Settings.model_validate(
        {**get_settings().model_dump(), "kb_service_key": SecretStr("test-kb-key-for-task-18")}
    )
    app.dependency_overrides[get_settings] = lambda: configured
    transport = _Recording()
    kb = HttpKbClient(
        "https://test", SecretStr("test-kb-key-for-task-18"), 5.0, transport=transport
    )
    try:
        hits = await kb.read_article(f"4857 m.{article}", date(2009, 12, 31))
    finally:
        await kb.aclose()
        app.dependency_overrides.pop(get_settings, None)
    # 200 even for an article that is not published: the route took the number, not a 404 miss
    assert transport.seen == [(f"{path}?as_of=2009-12-31", 200)]
    assert bool(hits) is found
