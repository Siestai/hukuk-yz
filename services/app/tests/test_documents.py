"""Yönetmelik, tebliğ and genel yazı API (task 27b). The database tests are skipped when
DATABASE_URL is unset; CI sets it."""

import copy

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.documents import normalize_unit
from app.models.common import Extraction, Review, ReviewDecision
from app.models.user import AppUser
from tests.conftest import Allow
from tests.test_loaders_documents import (
    LETTER_KEY,
    LETTER_SHA,
    REG_KEY,
    letter,
    load,
    low_regulation,
    regulation,
)

Factory = async_sessionmaker[AsyncSession]


@pytest.mark.parametrize(
    ("raw", "units"),
    [
        ("4", ["4", "m.4"]),
        ("m.4", ["m.4"]),
        (" b.2 ", ["b.2"]),
        ("geçici 1", ["geçici 1", "Geçici 1"]),
        ("GEÇİCİ 1", ["GEÇİCİ 1", "Geçici 1"]),
        ("1.1", ["1.1", "m.1.1"]),
    ],
)
def test_unit_aliases(raw: str, units: list[str]) -> None:
    assert normalize_unit(raw) == units


async def _get(client: httpx.AsyncClient, key: str, unit: str, as_of: str) -> httpx.Response:
    return await client.get(f"/documents/{key}/units/{unit}", params={"as_of": as_of})


async def test_nothing_is_readable_while_the_setting_is_empty(
    client: httpx.AsyncClient, kb_factory: Factory
) -> None:
    await load(kb_factory, regulation())
    response = await _get(client, REG_KEY, "m.1", "2024-01-01")
    assert response.status_code == 404
    assert response.json() == {"error": {"code": "not_found", "params": {"key": REG_KEY}}}


async def test_found_returns_text_label_status_date_and_kind(
    client: httpx.AsyncClient, kb_factory: Factory, allow: Allow
) -> None:
    await load(kb_factory, regulation(), letter())
    allow("high", "medium")
    response = await _get(client, REG_KEY, "4", "2024-01-01")  # no unit "4": "4" is "m.4"
    assert response.status_code == 200
    body = response.json()
    assert {k: body[k] for k in ("status", "key", "unit", "citation", "label", "kind")} == {
        "status": "found",
        "key": REG_KEY,
        "unit": "m.4",
        "citation": f"{REG_KEY} m.4",
        "label": "Elle Taşıma İşleri Yönetmeliği m.4",
        "kind": "yonetmelik",
    }
    assert (body["category"], body["legal_status"], body["doc_date"]) == (
        "regulation",
        "bilinmiyor",
        None,  # a document without a date is in force on any day
    )
    assert body["heading"] == "Elle taşıma işi"
    assert body["text"].startswith("(1) Elle taşıma işi;")
    assert (body["review_status"], body["band"]) == ("analyzed", "high")

    mail = (await _get(client, LETTER_KEY, "b.1", "2026-02-01")).json()
    assert (mail["status"], mail["doc_date"], mail["band"]) == ("found", "2026-01-15", "medium")
    assert mail["label"] == (
        "SGK genel yazısı 15.01.2026 tarih ve E-51592363-010.99-133880180 sayılı, b.1"
    )
    assert mail["file_sha256"] == LETTER_SHA


async def test_an_exact_unit_wins_over_its_alias(
    client: httpx.AsyncClient, kb_factory: Factory, allow: Allow
) -> None:
    """A document with both a unit "4" and a unit "m.4": "4" reads "4", "m.4" reads "m.4"."""
    record = regulation()
    heading = copy.deepcopy(record["units"][3])
    heading.update(unit="4", ordinal=len(record["units"]), text="Numaralı başlık metni.")
    record["units"].append(heading)
    await load(kb_factory, record)
    allow("high", "medium")
    assert (await _get(client, REG_KEY, "4", "2024-01-01")).json()["unit"] == "4"
    assert (await _get(client, REG_KEY, "m.4", "2024-01-01")).json()["unit"] == "m.4"


async def test_a_part_of_a_long_unit_is_read_by_its_slash_kunye(
    client: httpx.AsyncClient, kb_factory: Factory, allow: Allow
) -> None:
    """Task 27c: the unit is a path, so a part ("m.4/2") reaches the route."""
    record = regulation()
    unit = next(u for u in record["units"] if u["unit"] == "m.4")
    record["units"] = [u for u in record["units"] if u["unit"] != "m.4"] + [
        {**unit, "unit": "m.4/1", "ordinal": 90},
        {**unit, "unit": "m.4/2", "ordinal": 91, "text": "(2) İkinci parça."},
    ]
    await load(kb_factory, record)
    allow("high", "medium")

    body = (await _get(client, REG_KEY, "m.4/2", "2024-01-01")).json()

    assert (body["status"], body["unit"], body["citation"]) == (
        "found",
        "m.4/2",
        f"{REG_KEY} m.4/2",
    )
    assert body["text"] == "(2) İkinci parça."
    whole = (await _get(client, REG_KEY, "m.4", "2024-01-01")).json()
    assert whole["status"] == "unknown_unit"
    listed = (await client.get(f"/documents/{REG_KEY}/units")).json()["units"]
    assert {"m.4/1", "m.4/2"} <= {u["unit"] for u in listed}


async def test_a_day_before_the_document_is_not_in_force(
    client: httpx.AsyncClient, kb_factory: Factory, allow: Allow
) -> None:
    await load(kb_factory, letter())
    allow("medium")
    body = (await _get(client, LETTER_KEY, "b.1", "2025-12-31")).json()
    assert body["status"] == "not_in_force"
    assert "text" not in body


async def test_a_band_outside_the_setting_and_a_low_band_are_not_readable(
    client: httpx.AsyncClient, kb_factory: Factory, allow: Allow
) -> None:
    await load(kb_factory, regulation(), letter(), low_regulation())
    allow("high")
    # the letter's only unit is medium: nothing of it is readable
    assert (await _get(client, LETTER_KEY, "b.1", "2026-02-01")).status_code == 404
    allow("high", "medium")  # `low` cannot even be set
    low_key = "yonetmelik-taranmis-yonetmelik"
    assert (await _get(client, low_key, "m.1", "2026-02-01")).status_code == 404
    assert (await client.get(f"/documents/{low_key}/units")).status_code == 404
    # a unit that does not exist in a readable document
    missing = (await _get(client, REG_KEY, "m.99", "2026-02-01")).json()
    assert missing == {"status": "unknown_unit", "reason": "not_published"}


async def test_a_rejected_unit_is_not_readable(
    client: httpx.AsyncClient, kb_factory: Factory, allow: Allow, reviewer: AppUser
) -> None:
    await load(kb_factory, regulation())
    allow("high")
    async with kb_factory() as session:
        extraction = (
            await session.execute(
                select(Extraction).where(Extraction.fields["unit"].as_string() == "m.2")
            )
        ).scalar_one()
        session.add(
            Review(
                extraction_id=extraction.id,
                reviewer_id=reviewer.id,
                decision=ReviewDecision.reject,
            )
        )
        await session.commit()
    assert (await _get(client, REG_KEY, "m.2", "2026-02-01")).json()["status"] == "unknown_unit"
    assert (await _get(client, REG_KEY, "m.3", "2026-02-01")).json()["status"] == "found"


async def test_the_legal_status_of_the_document_is_returned(
    client: httpx.AsyncClient, kb_factory: Factory, allow: Allow
) -> None:
    record = copy.deepcopy(regulation())
    record["legal_status"] = "mulga"
    await load(kb_factory, record)
    allow("high")
    assert (await _get(client, REG_KEY, "m.1", "2026-02-01")).json()["legal_status"] == "mulga"
    listing = (await client.get(f"/documents/{REG_KEY}/units")).json()
    assert listing["legal_status"] == "mulga"


async def test_the_list_names_the_readable_units_in_order(
    client: httpx.AsyncClient, kb_factory: Factory, allow: Allow
) -> None:
    await load(kb_factory, regulation())
    allow("high")
    response = await client.get(f"/documents/{REG_KEY}/units")
    assert response.status_code == 200
    body = response.json()
    assert (body["key"], body["kind"], body["category"], body["doc_date"]) == (
        REG_KEY,
        "yonetmelik",
        "regulation",
        None,
    )
    assert [u["unit"] for u in body["units"]] == [f"m.{n}" for n in range(1, 13)]
    assert body["units"][0] == {
        "unit": "m.1",
        "heading": "Amaç",
        "citation": f"{REG_KEY} m.1",
        "label": "Elle Taşıma İşleri Yönetmeliği m.1",
        "review_status": "analyzed",
        "band": "high",
        "extraction_id": body["units"][0]["extraction_id"],
    }
    assert (await client.get("/documents/yok/units")).status_code == 404


async def test_a_reload_reads_the_newest_load(
    client: httpx.AsyncClient, kb_factory: Factory, allow: Allow
) -> None:
    await load(kb_factory, regulation())
    newer = regulation(sha256="6f" * 32)
    newer["units"] = newer["units"][:3]  # the newer file has three articles only
    await load(kb_factory, newer)
    allow("high")
    listing = (await client.get(f"/documents/{REG_KEY}/units")).json()
    assert [u["unit"] for u in listing["units"]] == ["m.1", "m.2", "m.3"]
    assert (await _get(client, REG_KEY, "m.4", "2026-02-01")).json()["status"] == "unknown_unit"
