"""Accounts opened by an admin with an invitation link (task 36). The database tests are skipped
when DATABASE_URL is unset; CI sets it."""

import asyncio
import hashlib
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.accounts import MAX_FAILED_ATTEMPTS
from app.auth import UNUSABLE_PASSWORD_HASH, hash_password
from app.db import make_engine
from app.main import app
from app.models.user import AppUser, UserInvite, UserRole, UserSession
from app.settings import Settings, get_settings

PASSWORD = "correct horse battery"
NEW_PASSWORD = "a brand new passphrase"
BASE = "https://glarus.test"
Factory = async_sessionmaker[AsyncSession]


def make_settings(database_url: str, **values: Any) -> Settings:
    return Settings(database_url=database_url, terms_version="v1", **values)


@pytest.fixture
async def factory(users_factory: Factory) -> Factory:
    return users_factory


@pytest.fixture
async def client(database_url: str, factory: Factory) -> AsyncIterator[httpx.AsyncClient]:
    app.state.engine = make_engine(database_url)
    app.dependency_overrides[get_settings] = lambda: make_settings(database_url, web_base_url=BASE)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="https://test"
        ) as c:
            yield c
    finally:
        app.dependency_overrides.clear()
        await app.state.engine.dispose()


async def add_user(
    factory: Factory, email: str, role: UserRole = UserRole.admin, password: str | None = PASSWORD
) -> uuid.UUID:
    async with factory() as session:
        user = AppUser(
            email=email,
            display_name="Kişi",
            role=role,
            password_hash=hash_password(password) if password else UNUSABLE_PASSWORD_HASH,
        )
        session.add(user)
        await session.commit()
        return user.id


async def login(client: httpx.AsyncClient, email: str, password: str = PASSWORD) -> httpx.Response:
    return await client.post("/auth/login", json={"email": email, "password": password})


async def admin_headers(client: httpx.AsyncClient, factory: Factory) -> dict[str, str]:
    await add_user(factory, "admin@x.test")
    token = (await login(client, "admin@x.test")).json()["token"]
    return {"authorization": f"Bearer {token}"}


def rows(*pairs: tuple[str, str]) -> list[dict[str, str]]:
    return [{"email": e, "display_name": n} for e, n in pairs]


async def invite(
    client: httpx.AsyncClient, headers: dict[str, str], items: list[dict[str, str]], **body: Any
) -> httpx.Response:
    return await client.post("/admin/users/invite", json={"items": items, **body}, headers=headers)


def token_of(url: str) -> str:
    assert url.startswith(f"{BASE}/davet/")
    return url.removeprefix(f"{BASE}/davet/")


async def invite_one(
    client: httpx.AsyncClient, headers: dict[str, str], email: str = "yeni@x.test"
) -> str:
    response = await invite(client, headers, rows((email, "Yeni Kişi")))
    assert response.status_code == 200
    return token_of(response.json()["items"][0]["invite_url"])


async def user_by_email(factory: Factory, email: str) -> AppUser:
    async with factory() as session:
        return (await session.execute(select(AppUser).where(AppUser.email == email))).scalar_one()


# --- access -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/admin/users"),
        ("POST", "/admin/users/invite"),
        ("POST", f"/admin/users/{uuid.uuid4()}/reinvite"),
        ("POST", f"/admin/users/{uuid.uuid4()}/deactivate"),
    ],
)
async def test_the_admin_routes_need_a_session_and_the_admin_role(
    client: httpx.AsyncClient, factory: Factory, method: str, path: str
) -> None:
    anonymous = await client.request(method, path, json={})
    assert anonymous.status_code == 401
    await add_user(factory, "rev@x.test", UserRole.reviewer)
    await add_user(factory, "user@x.test", UserRole.user)
    for email in ("rev@x.test", "user@x.test"):
        token = (await login(client, email)).json()["token"]
        response = await client.request(
            method, path, json={}, headers={"authorization": f"Bearer {token}"}
        )
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "forbidden"


# --- bulk invite ------------------------------------------------------------------------------


async def test_a_bulk_invite_reports_each_row_and_opens_only_the_new_accounts(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    headers = await admin_headers(client, factory)
    response = await invite(
        client,
        headers,
        rows(
            ("Yeni@X.test", "  Yeni Kişi "),
            ("admin@x.test", "Admin"),
            ("bozuk", "Bozuk Satır"),
            ("yeni@x.test", "Yinelenen"),
            ("tek@x.test", "A"),
        ),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["web_base_url_configured"] is True
    assert [(i["email"], i["status"]) for i in body["items"]] == [
        ("yeni@x.test", "created"),
        ("admin@x.test", "exists"),
        ("bozuk", "invalid"),
        ("tek@x.test", "invalid"),
    ]
    created = body["items"][0]
    assert created["display_name"] == "Yeni Kişi"
    assert created["invite_url"].startswith(f"{BASE}/davet/")
    assert all(i["invite_url"] is None for i in body["items"][1:])
    admin = await user_by_email(factory, "admin@x.test")
    assert admin.display_name == "Kişi"  # an existing account does not change
    invited = await user_by_email(factory, "yeni@x.test")
    assert (invited.role, invited.is_active) == (UserRole.user, True)
    assert invited.password_hash == UNUSABLE_PASSWORD_HASH


async def test_the_role_is_user_or_reviewer_never_admin(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    headers = await admin_headers(client, factory)
    ok = await invite(client, headers, rows(("rev@x.test", "Denetçi")), role="reviewer")
    assert ok.status_code == 200
    assert (await user_by_email(factory, "rev@x.test")).role == UserRole.reviewer
    for body in ({"role": "admin"}, {"role": "root"}):
        refused = await invite(client, headers, rows(("a@x.test", "Ali Veli")), **body)
        assert refused.status_code == 422
        assert refused.json()["error"]["code"] == "validation_error"


async def test_a_bulk_invite_takes_one_to_fifty_rows(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    headers = await admin_headers(client, factory)
    assert (await invite(client, headers, [])).status_code == 422
    too_many = rows(*((f"k{i}@x.test", f"Kişi {i}") for i in range(51)))
    assert (await invite(client, headers, too_many)).status_code == 422
    fifty = await invite(client, headers, too_many[:50])
    assert [i["status"] for i in fifty.json()["items"]] == ["created"] * 50


async def test_the_link_is_the_bare_path_without_web_base_url(
    client: httpx.AsyncClient, factory: Factory, database_url: str
) -> None:
    app.dependency_overrides[get_settings] = lambda: make_settings(database_url)
    headers = await admin_headers(client, factory)
    body = (await invite(client, headers, rows(("a@x.test", "Ali Veli")))).json()
    assert body["web_base_url_configured"] is False
    assert body["items"][0]["invite_url"].startswith("/davet/")


async def test_only_the_hash_of_the_token_is_stored(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    headers = await admin_headers(client, factory)
    token = await invite_one(client, headers)
    async with factory() as session:
        stored = (await session.execute(select(UserInvite))).scalar_one()
        dump = (
            await session.execute(text("SELECT row_to_json(u)::text FROM user_invite u"))
        ).scalar_one()
    assert stored.token_hash == hashlib.sha256(token.encode()).hexdigest()
    assert token not in dump
    ttl = stored.expires_at - stored.created_at
    assert timedelta(days=6, hours=23) < ttl < timedelta(days=7, hours=1)


async def test_the_link_lives_invite_ttl_days(
    client: httpx.AsyncClient, factory: Factory, database_url: str
) -> None:
    app.dependency_overrides[get_settings] = lambda: make_settings(database_url, invite_ttl_days=2)
    headers = await admin_headers(client, factory)
    await invite(client, headers, rows(("a@x.test", "Ali Veli")))
    async with factory() as session:
        stored = (await session.execute(select(UserInvite))).scalar_one()
    assert (
        timedelta(days=1, hours=23)
        < stored.expires_at - stored.created_at
        < timedelta(days=2, hours=1)
    )


# --- the list ---------------------------------------------------------------------------------


async def test_the_list_derives_the_invitation_state(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    headers = await admin_headers(client, factory)
    pending = await invite_one(client, headers, "bekleyen@x.test")
    accepted = await invite_one(client, headers, "kabul@x.test")
    await invite_one(client, headers, "dolan@x.test")
    await client.post(f"/auth/invite/{accepted}", json={"password": NEW_PASSWORD})
    async with factory() as session:
        await session.execute(
            update(UserInvite)
            .where(UserInvite.user_id == (await user_by_email(factory, "dolan@x.test")).id)
            .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
        )
        await session.commit()
    response = await client.get("/admin/users", headers=headers)
    assert response.status_code == 200
    body = response.json()
    states = {i["email"]: i["invite_status"] for i in body["items"]}
    assert states == {
        "admin@x.test": "none",
        "bekleyen@x.test": "pending",
        "kabul@x.test": "accepted",
        "dolan@x.test": "expired",
    }
    assert body["total"] == 4
    assert {
        "id",
        "email",
        "display_name",
        "role",
        "is_active",
        "created_at",
        "last_login_at",
        "terms_accepted_at",
        "invite_status",
    } == set(body["items"][0])
    assert pending not in response.text


# --- the public link --------------------------------------------------------------------------


async def test_the_link_names_its_owner(client: httpx.AsyncClient, factory: Factory) -> None:
    token = await invite_one(client, await admin_headers(client, factory))
    response = await client.get(f"/auth/invite/{token}")
    assert response.status_code == 200
    assert response.json() == {"email": "yeni@x.test", "display_name": "Yeni Kişi"}


async def test_accepting_sets_the_password_and_signs_in_and_the_link_closes(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    token = await invite_one(client, await admin_headers(client, factory))
    response = await client.post(f"/auth/invite/{token}", json={"password": NEW_PASSWORD})
    assert response.status_code == 200
    body = response.json()
    assert body["user"]["email"] == "yeni@x.test"
    assert body["user"]["terms_required"] is True  # next stop: the consent screen
    assert "hukuk_session" in response.cookies
    me = await client.get("/auth/me", headers={"authorization": f"Bearer {body['token']}"})
    assert me.status_code == 200
    assert (await login(client, "yeni@x.test", NEW_PASSWORD)).status_code == 200
    assert (await user_by_email(factory, "yeni@x.test")).last_login_at is not None
    for again in (
        await client.get(f"/auth/invite/{token}"),
        await client.post(f"/auth/invite/{token}", json={"password": NEW_PASSWORD}),
    ):
        assert again.status_code == 404
        assert again.json()["error"]["code"] == "invite_invalid"


async def test_every_dead_link_answers_the_same(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    headers = await admin_headers(client, factory)
    expired = await invite_one(client, headers, "dolmus@x.test")
    revoked = await invite_one(client, headers, "iptal@x.test")
    inactive = await invite_one(client, headers, "pasif@x.test")
    async with factory() as session:
        await session.execute(
            update(UserInvite)
            .where(UserInvite.user_id == (await user_by_email(factory, "dolmus@x.test")).id)
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        await session.execute(
            update(UserInvite)
            .where(UserInvite.user_id == (await user_by_email(factory, "iptal@x.test")).id)
            .values(revoked_at=datetime.now(UTC))
        )
        await session.execute(
            update(AppUser).where(AppUser.email == "pasif@x.test").values(is_active=False)
        )
        await session.commit()
    for token in (expired, revoked, inactive, "unknown-token"):
        got = await client.get(f"/auth/invite/{token}")
        posted = await client.post(f"/auth/invite/{token}", json={"password": NEW_PASSWORD})
        assert {got.status_code, posted.status_code} == {404}
        assert {got.text, posted.text} == {'{"error":{"code":"invite_invalid","params":{}}}'}


async def test_the_password_rule_is_the_one_of_hash_password(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    token = await invite_one(client, await admin_headers(client, factory))
    short = await client.post(f"/auth/invite/{token}", json={"password": "x" * 11})
    assert short.status_code == 422
    assert short.json()["error"] == {"code": "validation_error", "params": {"fields": ["password"]}}
    assert (await client.get(f"/auth/invite/{token}")).status_code == 200  # still open
    ok = await client.post(f"/auth/invite/{token}", json={"password": "x" * 12})
    assert ok.status_code == 200


async def test_ten_refused_passwords_revoke_the_link(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    token = await invite_one(client, await admin_headers(client, factory))
    for _ in range(MAX_FAILED_ATTEMPTS):
        refused = await client.post(f"/auth/invite/{token}", json={"password": "kısa"})
        assert refused.status_code == 422
    dead = await client.post(f"/auth/invite/{token}", json={"password": NEW_PASSWORD})
    assert dead.status_code == 404
    assert dead.json()["error"]["code"] == "invite_invalid"
    async with factory() as session:
        stored = (await session.execute(select(UserInvite))).scalar_one()
    assert stored.revoked_at is not None
    assert stored.failed_attempts == MAX_FAILED_ATTEMPTS


async def test_parallel_acceptances_let_exactly_one_through(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    token = await invite_one(client, await admin_headers(client, factory))
    responses = await asyncio.gather(
        *(
            client.post(f"/auth/invite/{token}", json={"password": f"{NEW_PASSWORD} {i}"})
            for i in range(4)
        )
    )
    assert sorted(r.status_code for r in responses) == [200, 404, 404, 404]
    async with factory() as session:
        sessions = await session.scalar(
            select(func.count())
            .select_from(UserSession)
            .where(UserSession.user_id == (await user_by_email(factory, "yeni@x.test")).id)
        )
    assert sessions == 1


# --- login of an invited account --------------------------------------------------------------


async def test_an_invited_account_cannot_log_in_and_the_answer_is_the_ordinary_one(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    await add_user(factory, "bilinen@x.test")
    await invite_one(client, await admin_headers(client, factory))
    wrong = await login(client, "bilinen@x.test", "wrong password!!")
    attempts = [
        ("yeni@x.test", UNUSABLE_PASSWORD_HASH),
        ("yeni@x.test", ""),
        ("yeni@x.test", "dummy password for timing"),  # what an unknown e-mail is checked against
        ("yeni@x.test", PASSWORD),
    ]
    for email, password in attempts:
        response = await login(client, email, password)
        assert response.status_code == wrong.status_code == 401
        assert response.text == wrong.text
        assert "set-cookie" not in response.headers


# --- reinvite ---------------------------------------------------------------------------------


async def test_a_new_link_replaces_the_open_ones(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    headers = await admin_headers(client, factory)
    old = await invite_one(client, headers)
    user_id = (await user_by_email(factory, "yeni@x.test")).id
    response = await client.post(f"/admin/users/{user_id}/reinvite", headers=headers)
    assert response.status_code == 200
    body = response.json()
    new = token_of(body["invite_url"])
    assert new != old
    assert body["web_base_url_configured"] is True
    assert (await client.get(f"/auth/invite/{old}")).json()["error"]["code"] == "invite_invalid"
    assert (await client.get(f"/auth/invite/{new}")).status_code == 200
    async with factory() as session:
        open_links = await session.scalar(
            select(func.count()).select_from(UserInvite).where(UserInvite.revoked_at.is_(None))
        )
    assert open_links == 1


async def test_a_new_link_is_refused_for_an_account_that_has_a_password_or_is_off(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    headers = await admin_headers(client, factory)
    token = await invite_one(client, headers)
    await client.post(f"/auth/invite/{token}", json={"password": NEW_PASSWORD})
    set_up = (await user_by_email(factory, "yeni@x.test")).id
    off = await add_user(factory, "pasif@x.test", UserRole.user, password=None)
    async with factory() as session:
        await session.execute(update(AppUser).where(AppUser.id == off).values(is_active=False))
        await session.commit()
    for user_id in (set_up, off):
        response = await client.post(f"/admin/users/{user_id}/reinvite", headers=headers)
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "invite_not_applicable"
    missing = await client.post(f"/admin/users/{uuid.uuid4()}/reinvite", headers=headers)
    assert missing.status_code == 404


# --- deactivate -------------------------------------------------------------------------------


async def test_deactivating_ends_the_sessions_and_the_open_links(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    headers = await admin_headers(client, factory)
    await add_user(factory, "kisi@x.test", UserRole.user)
    victim = (await login(client, "kisi@x.test")).json()["token"]
    pending = await invite_one(client, headers)
    user_id = (await user_by_email(factory, "kisi@x.test")).id
    response = await client.post(f"/admin/users/{user_id}/deactivate", headers=headers)
    assert response.status_code == 200
    assert response.json()["is_active"] is False
    me = await client.get("/auth/me", headers={"authorization": f"Bearer {victim}"})
    assert me.status_code == 401
    assert (await login(client, "kisi@x.test")).status_code == 401
    invited_id = (await user_by_email(factory, "yeni@x.test")).id
    await client.post(f"/admin/users/{invited_id}/deactivate", headers=headers)
    assert (await client.get(f"/auth/invite/{pending}")).status_code == 404


async def test_an_admin_cannot_deactivate_themselves(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    headers = await admin_headers(client, factory)
    own = (await user_by_email(factory, "admin@x.test")).id
    response = await client.post(f"/admin/users/{own}/deactivate", headers=headers)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "cannot_deactivate_self"
    assert (await client.get("/auth/me", headers=headers)).status_code == 200
    missing = await client.post(f"/admin/users/{uuid.uuid4()}/deactivate", headers=headers)
    assert missing.status_code == 404


# --- lock order and the last admin ------------------------------------------------------------

RACES = 12


async def second_admin(
    client: httpx.AsyncClient, factory: Factory
) -> tuple[dict[str, str], uuid.UUID]:
    await add_user(factory, "admin2@x.test")
    token = (await login(client, "admin2@x.test")).json()["token"]
    return {"authorization": f"Bearer {token}"}, (await user_by_email(factory, "admin2@x.test")).id


async def active_admins(factory: Factory) -> int:
    async with factory() as session:
        return (
            await session.scalar(
                select(func.count())
                .select_from(AppUser)
                .where(AppUser.role == UserRole.admin, AppUser.is_active.is_(True))
            )
            or 0
        )


async def test_accepting_and_reinviting_in_parallel_never_deadlocks(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    headers = await admin_headers(client, factory)
    for i in range(RACES):
        email = f"davetli{i}@x.test"
        token = await invite_one(client, headers, email)
        user_id = (await user_by_email(factory, email)).id
        accept, reinvite = await asyncio.gather(
            client.post(f"/auth/invite/{token}", json={"password": f"{NEW_PASSWORD} {i}"}),
            client.post(f"/admin/users/{user_id}/reinvite", headers=headers),
        )
        outcome = (accept.status_code, reinvite.status_code)
        # Either the password was set first (the account then takes no new link), or the new
        # link replaced the old one before it was used.
        assert outcome in {(200, 409), (404, 200)}, outcome
        stored = await user_by_email(factory, email)
        assert (stored.password_hash != UNUSABLE_PASSWORD_HASH) == (outcome == (200, 409))


async def test_accepting_and_deactivating_in_parallel_never_deadlocks(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    headers = await admin_headers(client, factory)
    for i in range(RACES):
        email = f"davetli{i}@x.test"
        token = await invite_one(client, headers, email)
        user_id = (await user_by_email(factory, email)).id
        accept, deactivate = await asyncio.gather(
            client.post(f"/auth/invite/{token}", json={"password": f"{NEW_PASSWORD} {i}"}),
            client.post(f"/admin/users/{user_id}/deactivate", headers=headers),
        )
        assert deactivate.status_code == 200
        assert accept.status_code in {200, 404}, accept.status_code
        assert not (await user_by_email(factory, email)).is_active
        if accept.status_code == 200:
            # The session the acceptance opened is ended by the deactivation that followed.
            me = await client.get(
                "/auth/me", headers={"authorization": f"Bearer {accept.json()['token']}"}
            )
            assert me.status_code == 401
        assert (await client.get(f"/auth/invite/{token}")).status_code == 404


async def test_an_admin_can_be_deactivated_while_another_stays(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    headers = await admin_headers(client, factory)
    _, other = await second_admin(client, factory)
    response = await client.post(f"/admin/users/{other}/deactivate", headers=headers)
    assert response.status_code == 200
    assert await active_admins(factory) == 1


async def test_two_admins_deactivating_each_other_leave_one(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    for i in range(RACES):
        async with factory() as session:
            await session.execute(text("DELETE FROM user_session"))
            await session.execute(text("DELETE FROM user_invite"))
            await session.execute(text("DELETE FROM app_user"))
            await session.commit()
        first = await admin_headers(client, factory)
        second, second_id = await second_admin(client, factory)
        first_id = (await user_by_email(factory, "admin@x.test")).id
        a, b = await asyncio.gather(
            client.post(f"/admin/users/{second_id}/deactivate", headers=first),
            client.post(f"/admin/users/{first_id}/deactivate", headers=second),
        )
        # The one that comes second is refused: 409 when it was signed in before the first
        # committed, 401 when its session was already ended.
        assert sorted((a.status_code, b.status_code))[0] == 200, (i, a.text, b.text)
        assert sorted((a.status_code, b.status_code))[1] in {401, 409}, (i, a.text, b.text)
        assert await active_admins(factory) == 1


async def test_the_last_active_admin_is_refused_with_409(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    caller = await admin_headers(client, factory)
    _, last_id = await second_admin(client, factory)
    caller_id = (await user_by_email(factory, "admin@x.test")).id
    # The caller is signed in, then another request switches the caller off while this one
    # waits for the admin rows: what is left is the one admin the caller aims at.
    async with factory() as holder:
        await holder.execute(
            text("SELECT id FROM app_user WHERE role = 'admin' ORDER BY id FOR UPDATE")
        )
        request = asyncio.create_task(
            client.post(f"/admin/users/{last_id}/deactivate", headers=caller)
        )
        await asyncio.sleep(0.5)
        assert not request.done()
        await holder.execute(update(AppUser).where(AppUser.id == caller_id).values(is_active=False))
        await holder.commit()
    response = await request
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "last_admin"
    assert await active_admins(factory) == 1
    assert (await user_by_email(factory, "admin2@x.test")).is_active


async def test_accepting_locks_the_user_before_the_link(
    client: httpx.AsyncClient, factory: Factory
) -> None:
    """The order of reinvite and deactivate is user, then link; accept must take the same one,
    or a parallel pair can each hold what the other waits for."""
    token = await invite_one(client, await admin_headers(client, factory))
    user_id = (await user_by_email(factory, "yeni@x.test")).id
    async with factory() as holder:
        await holder.execute(
            text("SELECT id FROM app_user WHERE id = :i FOR UPDATE"), {"i": user_id}
        )
        request = asyncio.create_task(
            client.post(f"/auth/invite/{token}", json={"password": NEW_PASSWORD})
        )
        await asyncio.sleep(1.0)  # past the password hashing: now it waits for the user row
        assert not request.done()
        # The link row is still free: accept has not touched it before the user is its own.
        await holder.execute(
            text("SELECT id FROM user_invite WHERE user_id = :i FOR UPDATE NOWAIT"), {"i": user_id}
        )
        await holder.rollback()
    assert (await request).status_code == 200
