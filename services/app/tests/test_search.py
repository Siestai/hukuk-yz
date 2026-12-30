"""`GET /kb/search` (task 14). The database tests are skipped when DATABASE_URL is unset; CI sets
it. Embeddings come from a fake client."""

import uuid
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx
import pytest
from sqlalchemy import select, text, true, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth import hash_password
from app.chunk_index import (
    embed_pending,
    sync_admin_act_section,
    sync_decision,
    sync_statute_article,
)
from app.db import make_engine
from app.embeddings import Embedder, get_embedder
from app.kb import approve_extraction, approve_statute_article, reject_statute_article
from app.loaders import statutes as statute_loader
from app.loaders.statutes_report import StatuteCounts
from app.main import app
from app.models.chunk import Chunk
from app.models.common import (
    Extraction,
    License,
    RecordStatus,
    Review,
    ReviewDecision,
    Source,
)
from app.models.user import AppUser, UserRole
from app.search import STOP_WORDS, _query_words, _tsquery
from app.search import search as search_kb
from app.searchable import refresh_bands
from app.settings import Settings, get_settings
from tests.conftest import FakeEmbedder
from tests.test_chunk_index import SUMMARY, load_decision
from tests.test_loaders_admin_acts import TEXT, TEXT_WITHOUT_1_2, act_record, load_acts
from tests.test_loaders_documents import LETTER_SHA, REG_KEY, REG_SHA, letter, regulation
from tests.test_loaders_documents import load as load_documents

PASSWORD = "correct horse battery"
Factory = async_sessionmaker[AsyncSession]
SettingsFor = Callable[[tuple[str, ...]], None]
OFF: tuple[str, ...] = ()
TEST_BANDS = ("high", "medium")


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


@pytest.fixture
def configure(fake_embedder: FakeEmbedder) -> SettingsFor:
    def set_up(bands: tuple[str, ...]) -> None:
        app.dependency_overrides[get_settings] = lambda: Settings(kb_test_source_bands=bands)
        embedder: Embedder = fake_embedder
        app.dependency_overrides[get_embedder] = lambda: embedder

    return set_up


async def index_all(factory: Factory, embedder: FakeEmbedder, *, articles: bool = True) -> None:
    async with factory() as session:
        for source_id in (await session.execute(select(Source.id))).scalars().all():
            if not articles:
                await sync_decision(session, source_id)
        if articles:
            for article in ("18", "Geçici 1", "Ek 2", "5"):
                await sync_statute_article(session, "4857", article)
        await session.commit()
        await embed_pending(session, embedder)


async def search(
    client: httpx.AsyncClient, headers: dict[str, str], **params: Any
) -> list[dict[str, Any]]:
    response = await client.get("/kb/search", params=params, headers=headers)
    assert response.status_code == 200, response.text
    results: list[dict[str, Any]] = response.json()["results"]
    return results


def test_the_tsquery_folds_turkish_capitals() -> None:
    assert _tsquery("İşe iade") == "işe | iade"
    assert _tsquery("ISIK") == "ısık"
    assert _tsquery("işe iade, işe") == "işe | iade"


async def test_search_needs_a_login(client: httpx.AsyncClient) -> None:
    assert (await client.get("/kb/search", params={"q": "kıdem"})).status_code == 401


async def test_a_statute_search_returns_the_version_in_force_on_as_of(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    kb_factory: Factory,
    statutes_loaded: dict[str, uuid.UUID],
    fake_embedder: FakeEmbedder,
    configure: SettingsFor,
) -> None:
    configure(TEST_BANDS)
    await index_all(kb_factory, fake_embedder)

    async def eighteen(as_of: str) -> list[tuple[str, str, str | None]]:
        found = await search(client, headers, q="Madde 18 metin", category="statute", as_of=as_of)
        return [
            (r["matches"][0]["text"], r["valid_from"], r["valid_to"])
            for r in found
            if r["ref"] == "4857 m.18"
        ]

    assert await eighteen("2017-06-01") == [("Madde 18 eski metin.", "2016-05-13", "2018-01-01")]
    assert await eighteen("2020-01-01") == [("Madde 18 yeni metin.", "2018-01-01", None)]
    # a day in the gap before the first version: the article has no version in force
    assert await eighteen("2015-01-01") == []


async def set_band(factory: Factory, band: str) -> None:
    """The confidence band of every loaded extraction, as the loader (or a rescore) would have
    set it: the chunks follow, as on every write path (task 27a)."""
    async with factory() as session:
        await session.execute(update(Extraction).values(confidence={"band": band, "reasons": []}))
        await refresh_bands(session, true())
        await session.commit()


async def test_unreviewed_records_show_only_in_the_listed_bands(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    kb_factory: Factory,
    fake_embedder: FakeEmbedder,
    configure: SettingsFor,
) -> None:
    await load_decision(kb_factory)
    await index_all(kb_factory, fake_embedder, articles=False)
    await set_band(kb_factory, "medium")
    configure(OFF)
    assert await search(client, headers, q="işe iade kıdem") == []
    configure(("high",))
    assert await search(client, headers, q="işe iade kıdem") == []
    configure(TEST_BANDS)
    results = await search(client, headers, q="işe iade kıdem")
    assert len(results) == 1 and results[0]["category"] == "decision"
    assert (results[0]["review_status"], results[0]["band"]) == ("analyzed", "medium")
    await set_band(kb_factory, "low")
    assert await search(client, headers, q="işe iade kıdem") == []
    configure((*TEST_BANDS, "low"))  # task 38: the test phase reads the low band too
    results = await search(client, headers, q="işe iade kıdem")
    assert [(r["review_status"], r["band"]) for r in results] == [("analyzed", "low")]


async def test_unreviewed_articles_are_searched_by_band_and_never_when_rejected(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    kb_factory: Factory,
    statutes_loaded: dict[str, uuid.UUID],
    reviewer: AppUser,
    fake_embedder: FakeEmbedder,
    configure: SettingsFor,
) -> None:
    await index_all(kb_factory, fake_embedder)

    async def articles() -> dict[str, tuple[str, str | None]]:
        found = await search(client, headers, q="Madde metin metni", category="statute")
        return {r["ref"]: (r["review_status"], r["band"]) for r in found}

    configure(OFF)
    assert await articles() == {}
    configure(TEST_BANDS)
    # "Ek 2" is in the low band: indexed, never returned
    assert await articles() == {
        "4857 m.18": ("analyzed", "medium"),
        "4857 m.5": ("analyzed", "high"),
        "4857 Geçici 1": ("analyzed", "high"),
    }
    async with kb_factory() as session:
        await reject_statute_article(session, statutes_loaded["5"], reviewer.id, "wrong text")
        await approve_statute_article(session, statutes_loaded["18"], reviewer.id)
        await session.commit()
    assert await articles() == {
        "4857 m.18": ("approved", None),
        "4857 Geçici 1": ("analyzed", "high"),
    }
    # task 38: with `low` named, "Ek 2" is returned; the rejected m.5 still is not
    configure((*TEST_BANDS, "low"))
    with_low = await articles()
    low_refs = [ref for ref, (_, band) in with_low.items() if band == "low"]
    assert [r.rsplit(" ", 2)[-2:] for r in low_refs] == [["Ek", "2"]]
    assert "4857 m.5" not in with_low
    configure(TEST_BANDS)
    configure(OFF)
    assert await articles() == {"4857 m.18": ("approved", None)}


async def test_a_superseded_or_rejected_extraction_is_not_searched_once_the_bands_are_refreshed(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    kb_factory: Factory,
    statutes_loaded: dict[str, uuid.UUID],
    statute_record: dict[str, Any],
    reviewer: AppUser,
    fake_embedder: FakeEmbedder,
    configure: SettingsFor,
) -> None:
    await index_all(kb_factory, fake_embedder)
    configure(TEST_BANDS)

    async def refs() -> set[str]:
        found = await search(client, headers, q="Madde metin metni", category="statute")
        return {r["ref"] for r in found}

    assert await refs() == {"4857 m.18", "4857 m.5", "4857 Geçici 1"}
    # a reject review without the chunks being rebuilt: only the review facts are refreshed, as
    # every write path does (task 27a)
    async with kb_factory() as session:
        session.add(
            Review(
                extraction_id=statutes_loaded["5"],
                reviewer_id=reviewer.id,
                decision=ReviewDecision.reject,
            )
        )
        await session.flush()
        await refresh_bands(session, true())
        await session.commit()
    assert await refs() == {"4857 m.18", "4857 Geçici 1"}
    # a newer extraction in the low band; the loader does not touch the index
    newer = {**statute_record, "parser_version": "2"}
    newer["articles"] = [{**a, "confidence": "low"} for a in statute_record["articles"]]
    await statute_loader.load(kb_factory, statute_loader.prepare([newer]), {}, StatuteCounts())
    assert await refs() == set()


async def test_approved_records_show_with_the_setting_off(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    kb_factory: Factory,
    reviewer: AppUser,
    fake_embedder: FakeEmbedder,
    configure: SettingsFor,
) -> None:
    await load_decision(kb_factory)
    await index_all(kb_factory, fake_embedder, articles=False)
    async with kb_factory() as session:
        extraction_id = (await session.execute(select(Extraction.id))).scalars().one()
        await approve_extraction(session, extraction_id, reviewer.id)
        await session.commit()
    configure(OFF)
    results = await search(client, headers, q="işe iade kıdem")
    assert len(results) == 1
    assert (results[0]["review_status"], results[0]["band"]) == ("approved", None)
    assert results[0]["verification"] is not None


async def test_a_rejected_status_is_not_searched_even_if_a_chunk_is_left(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    kb_factory: Factory,
    fake_embedder: FakeEmbedder,
    configure: SettingsFor,
) -> None:
    await load_decision(kb_factory)
    await index_all(kb_factory, fake_embedder, articles=False)
    async with kb_factory() as session:
        await session.execute(update(Source).values(status=RecordStatus.rejected))
        await session.commit()
    configure(TEST_BANDS)
    assert await search(client, headers, q="işe iade kıdem") == []


async def test_internal_only_text_is_never_returned(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    kb_factory: Factory,
    fake_embedder: FakeEmbedder,
    configure: SettingsFor,
) -> None:
    await load_decision(kb_factory)
    await index_all(kb_factory, fake_embedder, articles=False)
    configure(TEST_BANDS)
    # only the editorial summary has these words
    results = await search(client, headers, q="Editoryal özet")
    assert len(results) == 1
    shown = results[0]["matches"]
    assert shown and all(m["text"] != SUMMARY for m in shown)
    async with kb_factory() as session:
        internal = (
            (await session.execute(select(Chunk.id).where(Chunk.license == License.internal_only)))
            .scalars()
            .all()
        )
    assert internal and not {m["chunk_id"] for m in shown} & {str(i) for i in internal}
    assert (
        SUMMARY
        not in (
            await client.get("/kb/search", params={"q": "Editoryal özet"}, headers=headers)
        ).text
    )


async def test_filters_and_validation(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    kb_factory: Factory,
    fake_embedder: FakeEmbedder,
    configure: SettingsFor,
) -> None:
    await load_decision(kb_factory)
    await index_all(kb_factory, fake_embedder, articles=False)
    configure(TEST_BANDS)
    assert await search(client, headers, q="işe iade", category="statute") == []
    assert len(await search(client, headers, q="işe iade", category="decision")) == 1
    assert await search(client, headers, q="işe iade", as_of="1990-01-01") == []
    assert await search(client, headers, q="işe iade", date_from="2999-01-01") == []
    assert (
        await client.get("/kb/search", params={"q": "x", "limit": 51}, headers=headers)
    ).status_code == 422
    assert (await client.get("/kb/search", headers=headers)).status_code == 422


async def test_without_an_embedder_the_search_is_full_text_only(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    kb_factory: Factory,
    fake_embedder: FakeEmbedder,
) -> None:
    await load_decision(kb_factory)
    await index_all(kb_factory, fake_embedder, articles=False)
    app.dependency_overrides[get_settings] = lambda: Settings(kb_test_source_bands=TEST_BANDS)
    app.dependency_overrides[get_embedder] = lambda: None
    response = await client.get("/kb/search", params={"q": "işe iade"}, headers=headers)
    assert response.json()["mode"] == "fulltext" and len(response.json()["results"]) == 1


async def test_a_capital_dotted_i_query_finds_the_lowercase_text(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    kb_factory: Factory,
    fake_embedder: FakeEmbedder,
    configure: SettingsFor,
) -> None:
    await load_decision(kb_factory)
    await index_all(kb_factory, fake_embedder, articles=False)
    configure(TEST_BANDS)
    app.dependency_overrides[get_embedder] = lambda: None
    assert len(await search(client, headers, q="İADE")) == 1


async def test_search_service_key_is_scoped_to_kb(
    client: httpx.AsyncClient,
    configure: SettingsFor,
) -> None:
    from pydantic import SecretStr

    from app.settings import get_settings

    configure(OFF)
    original = app.dependency_overrides[get_settings]()
    original.kb_service_key = SecretStr("test-kb-key-18")
    app.dependency_overrides[get_settings] = lambda: original
    assert (
        await client.get("/kb/search?q=test", headers={"X-Service-Key": "wrong"})
    ).status_code == 401
    response = await client.get("/kb/search?q=test", headers={"X-Service-Key": "test-kb-key-18"})
    assert response.status_code == 200
    assert response.json()["results"] == []


async def _index_sections(factory: Factory, embedder: FakeEmbedder) -> None:
    async with factory() as session:
        for section in ("1", "1.1", "1.2", "1.4", "2"):
            await sync_admin_act_section(session, "2020/8", section)
        await session.commit()
        await embed_pending(session, embedder)


async def test_unreviewed_genelge_sections_are_searched_by_band_and_never_when_rejected(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    kb_factory: Factory,
    reviewer: AppUser,
    fake_embedder: FakeEmbedder,
    configure: SettingsFor,
) -> None:
    await load_acts(kb_factory)
    await _index_sections(kb_factory, fake_embedder)

    async def sections() -> dict[str, tuple[str, str | None]]:
        found = await search(
            client, headers, q="idari para cezaları bildirge numara işlem", category="admin_act"
        )
        return {r["ref"]: (r["review_status"], r["band"]) for r in found}

    configure(OFF)
    assert await sections() == {}
    configure(("high",))
    assert await sections() == {
        "2020/8 m.1": ("analyzed", "high"),
        "2020/8 m.2": ("analyzed", "high"),
    }
    configure(TEST_BANDS)
    # "1.4" is in the low band: indexed, never returned ("1.1" is repealed and has no chunk)
    assert await sections() == {
        "2020/8 m.1": ("analyzed", "high"),
        "2020/8 m.1.2": ("analyzed", "medium"),
        "2020/8 m.2": ("analyzed", "high"),
    }
    async with kb_factory() as session:
        extraction_id = (
            await session.execute(
                select(Extraction.id).where(Extraction.fields["section_no"].as_string() == "2")
            )
        ).scalar_one()
        # no review path for a section yet: the reject review and the refresh any path must do
        session.add(
            Review(
                extraction_id=extraction_id, reviewer_id=reviewer.id, decision=ReviewDecision.reject
            )
        )
        await session.flush()
        await refresh_bands(session, true())
        await session.commit()
    assert set(await sections()) == {"2020/8 m.1", "2020/8 m.1.2"}


async def test_the_old_chunk_of_a_reloaded_genelge_section_is_not_served(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    kb_factory: Factory,
    fake_embedder: FakeEmbedder,
    configure: SettingsFor,
) -> None:
    await load_acts(kb_factory)
    await _index_sections(kb_factory, fake_embedder)
    configure(TEST_BANDS)
    before = await search(client, headers, q="bildirge on gün içinde", category="admin_act")
    assert "2020/8 m.1.2" in {r["ref"] for r in before}

    # a reload with a changed section adds a newer extraction; the loader points the index at it
    await load_acts(kb_factory, act_record(TEXT.replace("on gün", "on beş gün")))

    after = await search(client, headers, q="bildirge on gün içinde", category="admin_act")
    assert all("on gün" not in m["text"] for r in after for m in r["matches"])
    again = await search(client, headers, q="bildirge on beş gün içinde", category="admin_act")
    (hit,) = [r for r in again if r["ref"] == "2020/8 m.1.2"]
    assert "on beş gün" in hit["matches"][0]["text"]


async def test_a_genelge_section_the_newest_load_no_longer_has_is_not_searched(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    kb_factory: Factory,
    fake_embedder: FakeEmbedder,
    configure: SettingsFor,
) -> None:
    await load_acts(kb_factory)
    await _index_sections(kb_factory, fake_embedder)
    configure(TEST_BANDS)

    await load_acts(kb_factory, act_record(TEXT_WITHOUT_1_2, sha256="b9" * 32))
    await _index_sections(kb_factory, fake_embedder)  # the old extraction of 1.2 keeps its chunk

    found = await search(
        client, headers, q="bildirge on gün içinde idari para cezaları", category="admin_act"
    )
    assert {r["ref"] for r in found} == {"2020/8 m.1", "2020/8 m.2"}


def test_question_words_and_short_parts_leave_the_query_but_numbers_stay() -> None:
    assert _tsquery("5510 102. Maddesine göre işyeri bildirgesi cezası nedir") == (
        "5510 | 102 | maddesine | işyeri | bildirgesi | cezası"
    )
    assert _query_words("Yaşlılık aylığı hak kazanma koşulları nelerdir?") == [
        "yaşlılık",
        "aylığı",
        "hak",
        "kazanma",
        "koşulları",
    ]
    assert _query_words("4857 m.18 a ve 28 mi") == ["4857", "18", "28"]
    assert _query_words("nedir? mı bu şu") == []
    assert STOP_WORDS.isdisjoint({"madde", "kanun", "ceza", "5510"})
    # Two-character tokens are kept: "iş", "sm", "ek" can be the subject.
    assert _query_words("iş ek") == ["iş", "ek"]


# The ranking tests set the chunk ids: the last tie-break is `Chunk.id`, so the row that must
# LOSE gets the smaller id (and is inserted first). If the ranks tied, it would win; only the
# ranking can put the other row first.
LOSER, WINNER = uuid.UUID(int=1), uuid.UUID(int=2)


async def _rank_source(factory: Factory) -> uuid.UUID:
    async with factory() as session:
        found = await session.execute(
            text(
                "INSERT INTO source (category, title, source_rank, status) "
                "VALUES ('statute', 's', 'official_primary', 'approved') RETURNING id"
            )
        )
        await session.commit()
        return uuid.UUID(str(found.scalar_one()))


async def _add_chunk(
    factory: Factory,
    source_id: uuid.UUID,
    chunk_id: uuid.UUID,
    *,
    ref: str,
    title: str,
    body: str,
    header: str | None = None,
) -> None:
    async with factory() as session:
        await session.execute(
            text(
                "INSERT INTO chunk (id, category, parent_kind, parent_id, source_id, kind, "
                "license, ordinal, char_start, char_end, header, text, text_hash, title, ref) "
                "VALUES (:id, 'statute', 'statute_article', gen_random_uuid(), :s, 'body', "
                "'public', 0, 0, 5, :h, :t, 'h', :ti, :r)"
            ),
            {"id": chunk_id, "s": source_id, "h": header, "t": body, "ti": title, "r": ref},
        )
        await session.commit()


async def _refs(factory: Factory, q: str) -> list[str | None]:
    async with factory() as session:
        found = await search_kb(session, None, q=q, unreviewed_bands=())
    return [r.ref for r in found.results]


async def test_a_title_word_ranks_before_a_body_only_match(kb_factory: Factory) -> None:
    source = await _rank_source(kb_factory)
    await _add_chunk(
        kb_factory,
        source,
        LOSER,
        ref="9 m.1",
        title="Konu A",
        body="Fazla çalışma ücreti hakkında.",
    )
    await _add_chunk(
        kb_factory, source, WINNER, ref="9 m.2", title="Fazla çalışma", body="Başka bir konu."
    )
    assert await _refs(kb_factory, "fazla çalışma") == ["9 m.2", "9 m.1"]


async def test_a_question_with_the_article_number_finds_that_article_first(
    kb_factory: Factory,
) -> None:
    source = await _rank_source(kb_factory)
    body = "İşyeri bildirgesi ve sigortalı işe giriş bildirgesi verilmesi ceza idari para."
    await _add_chunk(
        kb_factory, source, uuid.UUID(int=1), ref="5510 m.11", title="5510 m.11", body=body
    )
    await _add_chunk(
        kb_factory, source, uuid.UUID(int=2), ref="5510 m.12", title="5510 m.12", body=body
    )
    await _add_chunk(
        kb_factory,
        source,
        uuid.UUID(int=4),
        ref="5510 m.102",
        title="5510 m.102 · İdari para cezaları",
        body="Bildirge verilmezse ceza uygulanır.",
    )
    await _add_chunk(
        kb_factory,
        source,
        uuid.UUID(int=3),
        ref="4857 m.102",
        title="4857 m.102",
        body="Başka kanun.",
    )
    assert (await _refs(kb_factory, "5510 102. madde"))[0] == "5510 m.102"
    got = await _refs(kb_factory, "5510 102. Maddesine göre işyeri bildirgesi ceza nedir")
    assert got[0] == "5510 m.102"


async def test_a_long_generic_chunk_does_not_beat_a_short_exact_one(kb_factory: Factory) -> None:
    source = await _rank_source(kb_factory)
    sparse = "işçi işveren sözleşme fesih süre ücret izin iş yeri çalışma saat hafta gün " * 4
    filler = " ".join([f"{sparse} kıdem tazminatı ihbar tazminatı"] * 6)
    await _add_chunk(kb_factory, source, LOSER, ref="x m.1", title="Genel", body=filler)
    await _add_chunk(
        kb_factory,
        source,
        WINNER,
        ref="x m.2",
        title="Kısa",
        body="Kıdem tazminatı ihbar tazminatı.",
    )
    assert (await _refs(kb_factory, "kıdem tazminatı ihbar tazminatı"))[0] == "x m.2"


async def test_more_matched_words_beat_one_repeated_word(kb_factory: Factory) -> None:
    source = await _rank_source(kb_factory)
    await _add_chunk(kb_factory, source, LOSER, ref="y m.1", title="A", body="işçi " * 10)
    await _add_chunk(
        kb_factory, source, WINNER, ref="y m.2", title="B", body="işçi ücret izin konu"
    )
    assert (await _refs(kb_factory, "işçi ücret izin"))[0] == "y m.2"


async def test_words_the_dictionary_drops_do_not_count_in_the_share_found(
    kb_factory: Factory,
) -> None:
    # "diye" and "belki" make no lexeme, so they can match nothing. If they counted, the share
    # found would be 1/3 for both chunks alike; the order must not depend on them, and the
    # chunk with both real words still comes first.
    source = await _rank_source(kb_factory)
    await _add_chunk(kb_factory, source, LOSER, ref="w m.1", title="A", body="ücret ücret ücret")
    await _add_chunk(kb_factory, source, WINNER, ref="w m.2", title="B", body="ücret izin")
    assert (await _refs(kb_factory, "ücret izin diye belki"))[0] == "w m.2"
    assert await _refs(kb_factory, "ücret izin diye belki") == await _refs(kb_factory, "ücret izin")


async def test_the_trigger_follows_ref_title_and_header(kb_factory: Factory) -> None:
    source = await _rank_source(kb_factory)
    await _add_chunk(
        kb_factory, source, LOSER, ref="z m.1", title="Eski", body="gövde", header="başlık"
    )
    async with kb_factory() as session:
        await session.execute(text("UPDATE chunk SET title = 'Yeni ad', header = 'yeniüstbilgi'"))
        await session.commit()
        tsv = (await session.execute(text("SELECT tsv::text FROM chunk"))).scalar_one()
    assert "'ad':" in tsv and "'yeniustbilgi':10B" in tsv
    assert "'eski'" not in tsv


async def test_document_units_carry_their_status_file_and_unit_and_an_undated_one_passes_as_of(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    kb_factory: Factory,
    fake_embedder: FakeEmbedder,
    configure: SettingsFor,
) -> None:
    """Task 27b: a yönetmelik without a date has chunks without `valid_from`, which the `as_of`
    filter lets through; a genel yazı dated 15.01.2026 is not in force before it. A hit names
    the document's legal status, its file and its unit."""
    mulga = regulation()
    mulga["legal_status"] = "mulga"
    await load_documents(kb_factory, mulga, letter())
    async with kb_factory() as session:
        await embed_pending(session, fake_embedder)
    configure(TEST_BANDS)

    found = await search(client, headers, q="elle taşıma yük", category="regulation")
    assert found and found[0]["category"] == "regulation"
    assert (found[0]["legal_status"], found[0]["file_sha256"]) == ("mulga", REG_SHA)
    assert found[0]["unit"].startswith("m.")
    assert found[0]["ref"] == f"{REG_KEY} {found[0]['unit']}"
    assert found[0]["kind"] == "yonetmelik"  # task 27c
    early = await search(client, headers, q="elle taşıma yük", as_of="1990-01-01")
    assert {r["category"] for r in early} == {"regulation"}

    mail = await search(client, headers, q="katma değer vergisi mahsup", as_of="2026-02-01")
    assert ("general_letter", LETTER_SHA, "b.1", "bilinmiyor", "genel_yazi") in {
        (r["category"], r["file_sha256"], r["unit"], r["legal_status"], r["kind"]) for r in mail
    }
    before = await search(client, headers, q="katma değer vergisi mahsup", as_of="2025-12-31")
    assert "general_letter" not in {r["category"] for r in before}
