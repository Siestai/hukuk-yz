"""The waitlist API (task 34). The database tests are skipped when DATABASE_URL is unset; CI sets
it."""

import re
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth import hash_password
from app.db import make_engine
from app.main import app
from app.models.user import AppUser, UserRole
from app.models.waitlist import WaitlistEntry, WaitlistEntryStatus, WaitlistProfession
from app.settings import Settings, get_settings
from app.waitlist import ip_hash

PASSWORD = "correct horse battery"
SECRET = "waitlist-test-secret-0123456789"
VERSION = "2026-12-test-1"
CLIENT_IP = "127.0.0.1"  # what httpx's ASGI transport reports as the client
Factory = async_sessionmaker[AsyncSession]


def make_settings(database_url: str, **values: Any) -> Settings:
    return Settings(
        database_url=database_url,
        terms_version=VERSION,
        waitlist_open=True,
        waitlist_ip_secret=SecretStr(SECRET),
        **values,
    )


@pytest.fixture
async def waitlist_factory(kb_factory: Factory) -> AsyncIterator[Factory]:
    """`kb_factory` (users emptied around the test) plus an empty `waitlist_entry`."""

    async def clean() -> None:
        async with kb_factory() as session:
            await session.execute(text("TRUNCATE waitlist_entry"))
            await session.commit()

    await clean()
    yield kb_factory
    await clean()


@pytest.fixture
async def client(database_url: str, waitlist_factory: Factory) -> AsyncIterator[httpx.AsyncClient]:
    app.state.engine = make_engine(database_url)
    app.dependency_overrides[get_settings] = lambda: make_settings(database_url)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="https://test"
        ) as c:
            yield c
    finally:
        app.dependency_overrides.clear()
        await app.state.engine.dispose()


async def login(client: httpx.AsyncClient, factory: Factory, role: UserRole) -> dict[str, str]:
    async with factory() as session:
        session.add(
            AppUser(
                email=f"{role.value}@x.test",
                display_name=role.value,
                role=role,
                password_hash=hash_password(PASSWORD),
            )
        )
        await session.commit()
    response = await client.post(
        "/auth/login", json={"email": f"{role.value}@x.test", "password": PASSWORD}
    )
    client.cookies.clear()
    return {"Authorization": f"Bearer {response.json()['token']}"}


def form(**overrides: Any) -> dict[str, Any]:
    return {
        "full_name": "Ayşe Yılmaz",
        "email": "ayse@example.test",
        "profession": "mali_musavir",
        "city": "Ankara",
        "consent": True,
        "consent_version": VERSION,
        **overrides,
    }


async def entries(factory: Factory) -> list[WaitlistEntry]:
    async with factory() as session:
        rows = await session.execute(select(WaitlistEntry).order_by(WaitlistEntry.created_at))
        return list(rows.scalars())


async def add_entry(factory: Factory, minutes_ago: int = 0, **values: Any) -> uuid.UUID:
    async with factory() as session:
        entry = WaitlistEntry(
            **{
                "full_name": "Kişi",
                "email": f"{uuid.uuid4().hex[:8]}@example.test",
                "profession": WaitlistProfession.diger,
                "city": "İzmir",
                "consent_version": VERSION,
                "consented_at": datetime.now(UTC) - timedelta(minutes=minutes_ago),
                "created_at": datetime.now(UTC) - timedelta(minutes=minutes_ago),
                **values,
            }
        )
        session.add(entry)
        await session.commit()
        return entry.id


# --- status and the closed form --------------------------------------------------------------


async def test_status_needs_no_session_and_reports_the_form_and_the_text_version(
    client: httpx.AsyncClient,
) -> None:
    response = await client.get("/waitlist/status")
    assert response.status_code == 200
    assert response.json() == {"open": True, "consent_version": VERSION}


async def test_the_form_is_closed_by_default(
    client: httpx.AsyncClient, database_url: str, waitlist_factory: Factory
) -> None:
    app.dependency_overrides[get_settings] = lambda: Settings(
        database_url=database_url, terms_version=VERSION
    )
    status = await client.get("/waitlist/status")
    assert status.json() == {"open": False, "consent_version": VERSION}
    response = await client.post("/waitlist", json=form())
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "waitlist_closed"
    assert await entries(waitlist_factory) == []


# --- the public form -------------------------------------------------------------------------


async def test_a_request_is_stored_with_a_normalized_email_and_a_hash_not_the_address(
    client: httpx.AsyncClient, waitlist_factory: Factory, database_url: str
) -> None:
    response = await client.post(
        "/waitlist", json=form(full_name="  Ayşe Yılmaz ", email=" Ayse@Example.TEST ")
    )
    assert response.status_code == 202
    assert response.json() == {"status": "received"}
    [entry] = await entries(waitlist_factory)
    assert (entry.full_name, entry.email, entry.city) == (
        "Ayşe Yılmaz",
        "ayse@example.test",
        "Ankara",
    )
    assert entry.profession is WaitlistProfession.mali_musavir
    assert entry.status is WaitlistEntryStatus.new
    assert entry.consent_version == VERSION
    assert entry.consented_at is not None
    assert entry.ip_hash == ip_hash(CLIENT_IP, make_settings(database_url))
    assert re.fullmatch(r"[0-9a-f]{64}", entry.ip_hash or "")
    async with waitlist_factory() as session:
        row = (await session.execute(text("SELECT w::text FROM waitlist_entry w"))).scalar_one()
    assert CLIENT_IP not in row


async def test_the_hash_depends_on_the_server_secret(database_url: str) -> None:
    one = make_settings(database_url)
    other = make_settings(database_url)
    other.waitlist_ip_secret = SecretStr("another-secret-0123456789ab")
    assert ip_hash(CLIENT_IP, one) != ip_hash(CLIENT_IP, other)
    assert ip_hash(None, one) != ip_hash(None, other)


async def test_the_same_email_answers_the_same_and_adds_no_row(
    client: httpx.AsyncClient, waitlist_factory: Factory
) -> None:
    first = await client.post("/waitlist", json=form())
    again = await client.post(
        "/waitlist", json=form(full_name="Başka Ad", email="AYSE@example.test", city="Bursa")
    )
    assert (again.status_code, again.json()) == (first.status_code, first.json())
    [entry] = await entries(waitlist_factory)
    assert (entry.full_name, entry.city) == ("Ayşe Yılmaz", "Ankara")


async def test_a_filled_honeypot_gets_the_same_answer_and_no_record(
    client: httpx.AsyncClient, waitlist_factory: Factory
) -> None:
    ok = await client.post("/waitlist", json=form(email="a@example.test"))
    bot = await client.post("/waitlist", json=form(email="b@example.test", website="http://spam"))
    assert (bot.status_code, bot.json()) == (ok.status_code, ok.json())
    assert [e.email for e in await entries(waitlist_factory)] == ["a@example.test"]


async def test_a_stale_text_version_is_a_conflict(
    client: httpx.AsyncClient, waitlist_factory: Factory
) -> None:
    response = await client.post("/waitlist", json=form(consent_version="2020-eski"))
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "waitlist_version_mismatch"
    assert await entries(waitlist_factory) == []


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"consent": False}, "consent"),
        ({"full_name": " a "}, "full_name"),
        ({"full_name": "x" * 121}, "full_name"),
        ({"full_name": "Ay\x00se"}, "full_name"),
        ({"email": "yok"}, "email"),
        ({"email": "a b@example.test"}, "email"),
        ({"email": "a@b"}, "email"),
        ({"email": "a" * 250 + "@x.test"}, "email"),
        ({"profession": "doktor"}, "profession"),
        ({"city": " "}, "city"),
        ({"city": "x" * 81}, "city"),
        ({"website": "x" * 501}, "website"),
    ],
)
async def test_an_invalid_field_is_a_validation_error(
    client: httpx.AsyncClient, waitlist_factory: Factory, overrides: dict[str, Any], field: str
) -> None:
    response = await client.post("/waitlist", json=form(**overrides))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert field in response.json()["error"]["params"]["fields"]
    assert await entries(waitlist_factory) == []


async def test_a_missing_consent_is_refused(
    client: httpx.AsyncClient, waitlist_factory: Factory
) -> None:
    body = form()
    del body["consent"]
    assert (await client.post("/waitlist", json=body)).status_code == 422
    assert await entries(waitlist_factory) == []


async def test_one_ip_may_make_five_entries_an_hour(
    client: httpx.AsyncClient, waitlist_factory: Factory
) -> None:
    for n in range(5):
        assert (
            await client.post("/waitlist", json=form(email=f"k{n}@example.test"))
        ).status_code == 202
    blocked = await client.post("/waitlist", json=form(email="k5@example.test"))
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "waitlist_rate_limited"
    retry_after = blocked.json()["error"]["params"]["retry_after"]
    assert 3590 <= retry_after <= 3600
    assert blocked.headers["retry-after"] == str(retry_after)
    assert len(await entries(waitlist_factory)) == 5


async def test_an_entry_older_than_an_hour_does_not_count(
    client: httpx.AsyncClient, waitlist_factory: Factory, database_url: str
) -> None:
    hashed = ip_hash(CLIENT_IP, make_settings(database_url))
    for _ in range(5):
        await add_entry(waitlist_factory, minutes_ago=61, ip_hash=hashed)
    assert (await client.post("/waitlist", json=form())).status_code == 202
    for _ in range(4):
        await add_entry(waitlist_factory, minutes_ago=10, ip_hash=hashed)
    assert (await client.post("/waitlist", json=form(email="x@example.test"))).status_code == 429


async def test_another_ip_has_its_own_allowance(
    client: httpx.AsyncClient, waitlist_factory: Factory
) -> None:
    for _ in range(5):
        await add_entry(waitlist_factory, ip_hash="f" * 64)
    assert (await client.post("/waitlist", json=form())).status_code == 202


# --- the admin list --------------------------------------------------------------------------


async def test_the_list_is_admin_only(client: httpx.AsyncClient, waitlist_factory: Factory) -> None:
    assert (await client.get("/admin/waitlist")).status_code == 401
    reviewer = await login(client, waitlist_factory, UserRole.reviewer)
    assert (await client.get("/admin/waitlist", headers=reviewer)).status_code == 403
    entry_id = await add_entry(waitlist_factory)
    patch = await client.patch(
        f"/admin/waitlist/{entry_id}", json={"status": "invited"}, headers=reviewer
    )
    assert patch.status_code == 403
    assert (await entries(waitlist_factory))[0].status is WaitlistEntryStatus.new
    user = await login(client, waitlist_factory, UserRole.user)
    assert (await client.get("/admin/waitlist", headers=user)).status_code == 403


async def test_the_list_is_paged_newest_first_filtered_and_without_the_ip_hash(
    client: httpx.AsyncClient, waitlist_factory: Factory
) -> None:
    admin = await login(client, waitlist_factory, UserRole.admin)
    ids = [
        await add_entry(waitlist_factory, minutes_ago=m, ip_hash="a" * 64, full_name=f"K{m}")
        for m in (30, 10, 20)
    ]
    declined = await add_entry(
        waitlist_factory, minutes_ago=40, status=WaitlistEntryStatus.declined
    )
    body = (await client.get("/admin/waitlist", params={"limit": 3}, headers=admin)).json()
    assert body["total"] == 4
    assert [i["id"] for i in body["items"]] == [str(ids[1]), str(ids[2]), str(ids[0])]
    assert set(body["items"][0]) == {
        "id",
        "full_name",
        "email",
        "profession",
        "city",
        "consent_version",
        "consented_at",
        "created_at",
        "status",
    }
    assert "a" * 64 not in str(body)
    rest = (
        await client.get("/admin/waitlist", params={"limit": 3, "offset": 3}, headers=admin)
    ).json()
    assert [i["id"] for i in rest["items"]] == [str(declined)]
    only = (
        await client.get("/admin/waitlist", params={"status": "declined"}, headers=admin)
    ).json()
    assert (only["total"], [i["id"] for i in only["items"]]) == (1, [str(declined)])


async def test_an_admin_changes_the_status(
    client: httpx.AsyncClient, waitlist_factory: Factory
) -> None:
    admin = await login(client, waitlist_factory, UserRole.admin)
    entry_id = await add_entry(waitlist_factory, ip_hash="a" * 64)
    response = await client.patch(
        f"/admin/waitlist/{entry_id}", json={"status": "invited"}, headers=admin
    )
    assert response.status_code == 200
    assert response.json()["status"] == "invited"
    assert "ip_hash" not in response.json()
    assert (await entries(waitlist_factory))[0].status is WaitlistEntryStatus.invited
    back = await client.patch(f"/admin/waitlist/{entry_id}", json={"status": "new"}, headers=admin)
    assert back.json()["status"] == "new"


async def test_a_bad_status_or_an_unknown_entry_is_refused(
    client: httpx.AsyncClient, waitlist_factory: Factory
) -> None:
    admin = await login(client, waitlist_factory, UserRole.admin)
    entry_id = await add_entry(waitlist_factory)
    bad = await client.patch(
        f"/admin/waitlist/{entry_id}", json={"status": "deleted"}, headers=admin
    )
    assert bad.status_code == 422
    missing = await client.patch(
        f"/admin/waitlist/{uuid.uuid4()}", json={"status": "invited"}, headers=admin
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"


async def test_a_request_without_a_client_address_is_still_limited(
    waitlist_factory: Factory, database_url: str
) -> None:
    """`request.client` is None: one fixed bucket, not a way around the limit."""
    settings = make_settings(database_url)
    assert ip_hash(None, settings) is not None
    assert ip_hash(None, settings) != ip_hash(CLIENT_IP, settings)
    assert ip_hash(None, Settings(database_url=database_url)) is None

    app.state.engine = make_engine(database_url)
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, client=None),  # type: ignore[arg-type]
            base_url="https://test",
        ) as c:
            for n in range(5):
                assert (
                    await c.post("/waitlist", json=form(email=f"n{n}@example.test"))
                ).status_code == 202
            blocked = await c.post("/waitlist", json=form(email="n5@example.test"))
    finally:
        app.dependency_overrides.clear()
        await app.state.engine.dispose()
    assert blocked.status_code == 429
    assert len(await entries(waitlist_factory)) == 5
