"""Auth endpoints and dependencies (task 08). Skipped when DATABASE_URL is unset; CI sets it."""

import asyncio
import hashlib
import uuid
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Literal

import httpx
import pytest
from argon2 import PasswordHasher
from fastapi import Depends, FastAPI
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app import auth, errors
from app.auth import hash_password, login_retry_after, require_role
from app.auth import router as auth_router
from app.db import make_engine
from app.main import app
from app.models.user import AppUser, LoginAttempt, UserRole, UserSession
from app.settings import Settings, get_settings

PASSWORD = "correct horse battery"
SessionFactory = async_sessionmaker[AsyncSession]


@asynccontextmanager
async def _client(target: FastAPI, database_url: str) -> AsyncIterator[httpx.AsyncClient]:
    target.state.engine = make_engine(database_url)
    try:
        # https, so that the Secure session cookie is sent back by the client's cookie jar
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=target), base_url="https://test"
        ) as client:
            yield client
    finally:
        await target.state.engine.dispose()


@pytest.fixture
async def client(
    database_url: str, users_factory: SessionFactory
) -> AsyncIterator[httpx.AsyncClient]:
    async with _client(app, database_url) as c:
        yield c


@pytest.fixture
async def admin_only_client(
    database_url: str, users_factory: SessionFactory
) -> AsyncIterator[httpx.AsyncClient]:
    guarded = FastAPI()
    errors.install(guarded)
    guarded.include_router(auth_router)

    @guarded.get("/admin-only", dependencies=[Depends(require_role("admin"))])
    async def admin_only() -> dict[str, bool]:
        return {"ok": True}

    async with _client(guarded, database_url) as c:
        yield c


async def _add_user(
    factory: SessionFactory,
    email: str = "orhan@x.test",
    role: UserRole = UserRole.admin,
    is_active: bool = True,
    password_hash: str | None = None,
) -> uuid.UUID:
    async with factory() as session:
        user = AppUser(
            email=email,
            display_name="Orhan",
            role=role,
            password_hash=password_hash or hash_password(PASSWORD),
            is_active=is_active,
        )
        session.add(user)
        await session.commit()
        return user.id


async def _login(client: httpx.AsyncClient, email: str = "orhan@x.test") -> str:
    response = await client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200
    token: str = response.json()["token"]
    return token


JSON = {"content-type": "application/json"}


async def test_login_sets_cookie_and_me_works_with_cookie_and_bearer(
    client: httpx.AsyncClient, users_factory: SessionFactory
) -> None:
    await _add_user(users_factory)
    response = await client.post(
        "/auth/login", json={"email": "orhan@x.test", "password": PASSWORD}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["user"]["email"] == "orhan@x.test"
    assert body["user"]["role"] == "admin"
    cookie = response.headers["set-cookie"]
    assert f"hukuk_session={body['token']}" in cookie
    for flag in ("HttpOnly", "SameSite=lax", "Path=/", "Secure"):
        assert flag in cookie

    by_cookie = await client.get("/auth/me")
    assert by_cookie.status_code == 200
    assert by_cookie.json()["email"] == "orhan@x.test"
    assert set(by_cookie.json()) == {
        "id",
        "email",
        "display_name",
        "role",
        "terms_accepted_at",
        "terms_version",
        "terms_current_version",
        "terms_required",
    }

    client.cookies.clear()
    by_bearer = await client.get("/auth/me", headers={"authorization": f"Bearer {body['token']}"})
    assert by_bearer.status_code == 200
    assert by_bearer.json() == by_cookie.json()

    async with users_factory() as session:
        last_login = (await session.execute(select(AppUser.last_login_at))).scalar_one()
    assert last_login is not None


async def test_wrong_password_unknown_email_and_inactive_user_get_the_same_401(
    client: httpx.AsyncClient, users_factory: SessionFactory
) -> None:
    await _add_user(users_factory)
    await _add_user(users_factory, email="pasif@x.test", is_active=False)
    attempts = [
        ("orhan@x.test", "wrong password!!"),
        ("nobody@x.test", PASSWORD),
        ("pasif@x.test", PASSWORD),
    ]
    responses = [
        await client.post("/auth/login", json={"email": e, "password": p}) for e, p in attempts
    ]
    assert {r.status_code for r in responses} == {401}
    assert {r.text for r in responses} == {'{"error":{"code":"unauthorized","params":{}}}'}
    assert all("set-cookie" not in r.headers for r in responses)


async def test_expired_session_is_401(
    client: httpx.AsyncClient, users_factory: SessionFactory
) -> None:
    await _add_user(users_factory)
    token = await _login(client)
    async with users_factory() as session:
        await session.execute(
            text("UPDATE user_session SET expires_at = :t"),
            {"t": datetime.now(UTC) - timedelta(seconds=1)},
        )
        await session.commit()
    response = await client.get("/auth/me", headers={"authorization": f"Bearer {token}"})
    assert response.status_code == 401


async def test_revoked_session_is_401(
    client: httpx.AsyncClient, users_factory: SessionFactory
) -> None:
    await _add_user(users_factory)
    token = await _login(client)
    async with users_factory() as session:
        await session.execute(text("UPDATE user_session SET revoked_at = now()"))
        await session.commit()
    response = await client.get("/auth/me", headers={"authorization": f"Bearer {token}"})
    assert response.status_code == 401


async def test_logout_revokes_the_session_and_clears_the_cookie(
    client: httpx.AsyncClient, users_factory: SessionFactory
) -> None:
    await _add_user(users_factory)
    token = await _login(client)
    response = await client.post("/auth/logout", headers=JSON)
    assert response.status_code == 204
    assert "hukuk_session=" in response.headers["set-cookie"]
    assert "Max-Age=0" in response.headers["set-cookie"]

    again = await client.get("/auth/me", headers={"authorization": f"Bearer {token}"})
    assert again.status_code == 401
    async with users_factory() as session:
        revoked_at = (await session.execute(select(UserSession.revoked_at))).scalar_one()
    assert revoked_at is not None


async def test_deactivated_user_loses_access(
    client: httpx.AsyncClient, users_factory: SessionFactory
) -> None:
    await _add_user(users_factory)
    token = await _login(client)
    async with users_factory() as session:
        await session.execute(text("UPDATE app_user SET is_active = false"))
        await session.commit()
    response = await client.get("/auth/me", headers={"authorization": f"Bearer {token}"})
    assert response.status_code == 401


async def test_me_without_a_token_is_401(client: httpx.AsyncClient) -> None:
    assert (await client.get("/auth/me")).status_code == 401


async def test_require_role_admin_rejects_a_reviewer_with_403(
    admin_only_client: httpx.AsyncClient, users_factory: SessionFactory
) -> None:
    await _add_user(users_factory, email="admin@x.test", role=UserRole.admin)
    await _add_user(users_factory, email="baran@x.test", role=UserRole.reviewer)

    reviewer = await _login(admin_only_client, "baran@x.test")
    response = await admin_only_client.get(
        "/admin-only", headers={"authorization": f"Bearer {reviewer}"}
    )
    assert response.status_code == 403

    admin = await _login(admin_only_client, "admin@x.test")
    response = await admin_only_client.get(
        "/admin-only", headers={"authorization": f"Bearer {admin}"}
    )
    assert response.status_code == 200


async def test_cookie_post_without_json_content_type_is_415_but_bearer_is_exempt(
    client: httpx.AsyncClient, users_factory: SessionFactory
) -> None:
    await _add_user(users_factory)
    token = await _login(client)

    by_cookie = await client.post(
        "/auth/logout", content="x", headers={"content-type": "text/plain"}
    )
    assert by_cookie.status_code == 415

    client.cookies.clear()
    by_bearer = await client.post(
        "/auth/logout",
        content="x",
        headers={"content-type": "text/plain", "authorization": f"Bearer {token}"},
    )
    assert by_bearer.status_code != 415
    assert by_bearer.status_code == 204


async def test_database_holds_neither_the_token_nor_the_password(
    client: httpx.AsyncClient, users_factory: SessionFactory
) -> None:
    await _add_user(users_factory)
    token = await _login(client)
    async with users_factory() as session:
        stored = (await session.execute(select(UserSession.token_hash))).scalar_one()
        password_hash = (await session.execute(select(AppUser.password_hash))).scalar_one()
    assert stored != token
    assert stored == hashlib.sha256(token.encode()).hexdigest()
    assert PASSWORD not in password_hash
    assert password_hash.startswith("$argon2id$")


async def test_login_normalizes_the_email_case(
    client: httpx.AsyncClient, users_factory: SessionFactory
) -> None:
    await _add_user(users_factory)
    response = await client.post(
        "/auth/login", json={"email": " ORHAN@x.test ", "password": PASSWORD}
    )
    assert response.status_code == 200


async def test_login_upgrades_an_outdated_hash(
    client: httpx.AsyncClient, users_factory: SessionFactory
) -> None:
    weak = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1).hash(PASSWORD)
    await _add_user(users_factory, password_hash=weak)
    await _login(client)
    async with users_factory() as session:
        stored = (await session.execute(select(AppUser.password_hash))).scalar_one()
    assert stored != weak
    assert not PasswordHasher().check_needs_rehash(stored)


async def test_a_malformed_stored_hash_is_the_same_401_as_a_wrong_password(
    client: httpx.AsyncClient, users_factory: SessionFactory
) -> None:
    await _add_user(users_factory, password_hash="not an argon2 hash")
    wrong = await client.post(
        "/auth/login", json={"email": "nobody@x.test", "password": "wrong password!!"}
    )
    broken = await client.post("/auth/login", json={"email": "orhan@x.test", "password": PASSWORD})
    assert broken.status_code == 401
    assert broken.text == wrong.text
    assert "set-cookie" not in broken.headers


async def test_an_unknown_email_is_verified_against_the_dummy_hash(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    verified: list[str] = []

    # PasswordHasher has __slots__, so the module's hasher is replaced by a spying subclass.
    class SpyHasher(PasswordHasher):
        def verify(self, hash: str | bytes, password: str | bytes) -> Literal[True]:
            verified.append(str(hash))
            return super().verify(hash, password)

    monkeypatch.setattr(auth, "_hasher", SpyHasher())
    response = await client.post(
        "/auth/login", json={"email": "nobody@x.test", "password": PASSWORD}
    )
    assert response.status_code == 401
    assert verified == [auth._DUMMY_HASH]


async def test_bearer_wins_over_the_cookie_without_fallback(
    client: httpx.AsyncClient, users_factory: SessionFactory
) -> None:
    await _add_user(users_factory)
    token = await _login(client)  # the cookie jar now holds a valid session cookie

    valid_bearer = await client.get("/auth/me", headers={"authorization": f"Bearer {token}"})
    assert valid_bearer.status_code == 200

    client.cookies.clear()
    client.cookies.set("hukuk_session", "not a session", domain="test")
    assert (
        await client.get("/auth/me", headers={"authorization": f"Bearer {token}"})
    ).status_code == 200

    client.cookies.clear()
    client.cookies.set("hukuk_session", token, domain="test")
    invalid_bearer = await client.get("/auth/me", headers={"authorization": "Bearer nope"})
    assert invalid_bearer.status_code == 401


async def test_last_seen_is_written_only_when_older_than_the_interval(
    client: httpx.AsyncClient, users_factory: SessionFactory
) -> None:
    await _add_user(users_factory)
    token = await _login(client)
    headers = {"authorization": f"Bearer {token}"}

    async def last_seen() -> datetime | None:
        async with users_factory() as session:
            return (await session.execute(select(UserSession.last_seen_at))).scalar_one()

    assert await last_seen() is None
    await client.get("/auth/me", headers=headers)
    first = await last_seen()
    assert first is not None
    await client.get("/auth/me", headers=headers)
    assert await last_seen() == first

    stale = first - auth.LAST_SEEN_INTERVAL - timedelta(seconds=1)
    async with users_factory() as session:
        await session.execute(text("UPDATE user_session SET last_seen_at = :t"), {"t": stale})
        await session.commit()
    await client.get("/auth/me", headers=headers)
    refreshed = await last_seen()
    assert refreshed is not None
    assert refreshed > stale


# --- login rate limit (task 10a) --------------------------------------------------------------

IP = "203.0.113.7"
SETTINGS = Settings(database_url="unused")


async def _fail(client: httpx.AsyncClient, email: str = "orhan@x.test") -> httpx.Response:
    return await client.post("/auth/login", json={"email": email, "password": "wrong password!!"})


async def _record(
    factory: SessionFactory,
    email: str,
    at: datetime,
    ip: str | None = IP,
    succeeded: bool = False,
) -> None:
    async with factory() as session:
        session.add(LoginAttempt(email=email, ip=ip, succeeded=succeeded, attempted_at=at))
        await session.commit()


async def _retry_after(factory: SessionFactory, email: str, ip: str, now: datetime) -> int | None:
    async with factory() as session:
        return await login_retry_after(session, email, ip, now, SETTINGS)


async def test_the_fifth_failure_blocks_the_email_with_retry_after(
    client: httpx.AsyncClient, users_factory: SessionFactory
) -> None:
    await _add_user(users_factory)
    for _ in range(5):
        assert (await _fail(client)).status_code == 401
    blocked = await _fail(client)
    assert blocked.status_code == 429
    retry_after = blocked.json()["error"]["params"]["retry_after"]
    assert blocked.json()["error"]["code"] == "too_many_attempts"
    assert 890 <= retry_after <= 900
    assert blocked.headers["retry-after"] == str(retry_after)
    # the correct password gets no better at the limit
    right = await client.post("/auth/login", json={"email": "orhan@x.test", "password": PASSWORD})
    assert right.status_code == 429
    assert "set-cookie" not in right.headers


async def test_other_emails_from_one_ip_pass_until_the_ip_limit(
    client: httpx.AsyncClient, users_factory: SessionFactory
) -> None:
    await _add_user(users_factory)
    for n in range(20):  # a different e-mail each time: none reaches 5, the IP reaches 20
        assert (await _fail(client, f"nobody{n}@x.test")).status_code == 401
    blocked = await _fail(client, "another@x.test")
    assert blocked.status_code == 429
    assert (
        await client.post("/auth/login", json={"email": "orhan@x.test", "password": PASSWORD})
    ).status_code == 429


async def test_unknown_emails_count_like_known_ones(
    client: httpx.AsyncClient, users_factory: SessionFactory
) -> None:
    for _ in range(5):
        await _fail(client, "nobody@x.test")
    assert (await _fail(client, "Nobody@X.test")).status_code == 429


async def test_a_success_does_not_reset_the_count(
    client: httpx.AsyncClient, users_factory: SessionFactory
) -> None:
    await _add_user(users_factory)
    for _ in range(4):
        await _fail(client)
    await _login(client)
    assert (await _fail(client)).status_code == 401  # the 5th failure
    assert (await _fail(client)).status_code == 429


async def test_failures_outside_the_window_are_not_counted(
    users_factory: SessionFactory,
) -> None:
    now = datetime(2026, 10, 3, 12, 0, tzinfo=UTC)
    for minutes in (16, 20, 30, 60, 120):
        await _record(users_factory, "orhan@x.test", now - timedelta(minutes=minutes))
    assert await _retry_after(users_factory, "orhan@x.test", IP, now) is None
    # four inside the window and one older: still under the limit
    for minutes in (1, 2, 3, 4):
        await _record(users_factory, "orhan@x.test", now - timedelta(minutes=minutes))
    assert await _retry_after(users_factory, "orhan@x.test", IP, now) is None


async def test_the_block_lifts_when_the_oldest_counted_failure_leaves_the_window(
    users_factory: SessionFactory,
) -> None:
    now = datetime(2026, 10, 3, 12, 0, tzinfo=UTC)
    for minutes in (14, 10, 8, 5, 1):
        await _record(users_factory, "orhan@x.test", now - timedelta(minutes=minutes))
    assert await _retry_after(users_factory, "orhan@x.test", IP, now) == 60
    assert (
        await _retry_after(users_factory, "orhan@x.test", IP, now + timedelta(seconds=61)) is None
    )
    assert await _retry_after(users_factory, "other@x.test", "198.51.100.1", now) is None


async def test_successful_attempts_do_not_count_as_failures(
    users_factory: SessionFactory,
) -> None:
    now = datetime(2026, 10, 3, 12, 0, tzinfo=UTC)
    for minutes in range(1, 8):
        await _record(
            users_factory, "orhan@x.test", now - timedelta(minutes=minutes), succeeded=True
        )
    assert await _retry_after(users_factory, "orhan@x.test", IP, now) is None


async def _attempt_count(factory: SessionFactory) -> int:
    async with factory() as session:
        return (await session.execute(select(func.count()).select_from(LoginAttempt))).scalar_one()


async def test_old_failures_do_not_block_a_login_through_the_endpoint(
    client: httpx.AsyncClient, users_factory: SessionFactory
) -> None:
    await _add_user(users_factory)
    old = datetime.now(UTC) - timedelta(minutes=SETTINGS.login_window_minutes + 1)
    for _ in range(5):
        await _record(users_factory, "orhan@x.test", old)
    assert (await _fail(client)).status_code == 401  # not 429: the five are outside the window
    for _ in range(4):
        await _fail(client)
    assert (await _fail(client)).status_code == 429  # five recent ones now count


async def test_concurrent_wrong_passwords_for_one_email_cannot_pass_the_limit(
    client: httpx.AsyncClient, users_factory: SessionFactory
) -> None:
    await _add_user(users_factory)
    responses = await asyncio.gather(*(_fail(client) for _ in range(20)))
    statuses = sorted(r.status_code for r in responses)
    assert statuses == [401] * 5 + [429] * 15
    assert await _attempt_count(users_factory) == 5


async def test_over_long_login_input_is_a_422_and_writes_no_attempt(
    client: httpx.AsyncClient, users_factory: SessionFactory
) -> None:
    long_email = "a" * 250 + "@x.test"
    for body in (
        {"email": long_email, "password": "x"},
        {"email": "orhan@x.test", "password": "x" * 1025},
    ):
        response = await client.post("/auth/login", json=body)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"
    assert await _attempt_count(users_factory) == 0


async def _behind_proxy(
    database_url: str, trusted: str, peer: str, forwarded: list[str]
) -> list[int]:
    """Status of one wrong login per `forwarded` client, all arriving from the same `peer`."""
    app.state.engine = make_engine(database_url)
    try:
        proxied = ProxyHeadersMiddleware(app, trusted_hosts=trusted)  # type: ignore[arg-type]
        transport = httpx.ASGITransport(app=proxied, client=(peer, 5000))  # type: ignore[arg-type]
        async with httpx.AsyncClient(transport=transport, base_url="https://test") as client:
            statuses = []
            for n, ip in enumerate(forwarded):
                response = await client.post(
                    "/auth/login",
                    json={"email": f"nobody{n}@x.test", "password": "wrong password!!"},
                    headers={"x-forwarded-for": ip},
                )
                statuses.append(response.status_code)
            return statuses
    finally:
        await app.state.engine.dispose()


async def test_the_ip_limit_keys_on_the_forwarded_client_when_the_peer_is_trusted(
    database_url: str, users_factory: SessionFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    tight = Settings(database_url="unused", login_max_fails_per_ip=2)
    monkeypatch.setattr("app.auth.get_settings", lambda: tight)
    # one browser fails twice and is blocked; another browser behind the same proxy is not
    statuses = await _behind_proxy(
        database_url, "10.0.0.5", "10.0.0.5", ["198.51.100.1"] * 3 + ["198.51.100.2"]
    )
    assert statuses == [401, 401, 429, 401]


async def test_the_forwarded_address_is_ignored_when_the_peer_is_not_trusted(
    database_url: str, users_factory: SessionFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    tight = Settings(database_url="unused", login_max_fails_per_ip=2)
    monkeypatch.setattr("app.auth.get_settings", lambda: tight)
    # a client cannot dodge the limit by changing X-Forwarded-For: all share the peer address
    statuses = await _behind_proxy(
        database_url, "10.0.0.5", "203.0.113.9", ["198.51.100.1", "198.51.100.2", "198.51.100.3"]
    )
    assert statuses == [401, 401, 429]


CURRENT_TERMS = Settings(database_url="postgresql+asyncpg://unused").terms_version


@pytest.fixture
def terms_version(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[str], None]]:
    """Changes the current terms version of the app (read through the cached settings)."""

    def set_version(version: str) -> None:
        monkeypatch.setenv("TERMS_VERSION", version)
        get_settings.cache_clear()

    yield set_version
    monkeypatch.undo()
    get_settings.cache_clear()


async def test_me_asks_for_the_terms_until_the_current_version_is_accepted(
    client: httpx.AsyncClient, users_factory: SessionFactory
) -> None:
    await _add_user(users_factory, role=UserRole.user)
    login = await client.post("/auth/login", json={"email": "orhan@x.test", "password": PASSWORD})
    assert login.json()["user"]["terms_required"] is True
    me = (await client.get("/auth/me")).json()
    assert (me["terms_accepted_at"], me["terms_version"], me["terms_required"]) == (
        None,
        None,
        True,
    )

    before = datetime.now(UTC)
    accepted = await client.post("/auth/accept-terms", json={"version": CURRENT_TERMS})
    assert accepted.status_code == 200
    body = accepted.json()
    assert (body["terms_version"], body["terms_required"]) == (CURRENT_TERMS, False)
    assert datetime.fromisoformat(body["terms_accepted_at"]) >= before
    assert (await client.get("/auth/me")).json() == body


async def test_accepting_twice_keeps_the_first_acceptance_time(
    client: httpx.AsyncClient, users_factory: SessionFactory
) -> None:
    await _add_user(users_factory, role=UserRole.user)
    await _login(client)
    first = (await client.post("/auth/accept-terms", json={"version": CURRENT_TERMS})).json()
    again = await client.post("/auth/accept-terms", json={"version": CURRENT_TERMS})
    assert again.status_code == 200
    assert again.json() == first


async def test_concurrent_accepts_keep_one_acceptance_time(
    client: httpx.AsyncClient, users_factory: SessionFactory
) -> None:
    user_id = await _add_user(users_factory, role=UserRole.user)
    await _login(client)
    responses = await asyncio.gather(
        *(client.post("/auth/accept-terms", json={"version": CURRENT_TERMS}) for _ in range(4))
    )
    assert {r.status_code for r in responses} == {200}
    times = {r.json()["terms_accepted_at"] for r in responses}
    assert len(times) == 1
    async with users_factory() as session:
        stored = (await session.get(AppUser, user_id)).terms_accepted_at  # type: ignore[union-attr]
    assert stored is not None
    assert datetime.fromisoformat(times.pop()) == stored


async def test_accepting_another_version_is_a_409_and_stores_nothing(
    client: httpx.AsyncClient, users_factory: SessionFactory
) -> None:
    await _add_user(users_factory, role=UserRole.user)
    await _login(client)
    response = await client.post("/auth/accept-terms", json={"version": "eski-surum"})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "terms_version_mismatch"
    me = (await client.get("/auth/me")).json()
    assert (me["terms_accepted_at"], me["terms_version"], me["terms_required"]) == (
        None,
        None,
        True,
    )


async def test_accept_terms_needs_a_session_and_a_version(
    client: httpx.AsyncClient, users_factory: SessionFactory
) -> None:
    unauthenticated = await client.post("/auth/accept-terms", json={"version": CURRENT_TERMS})
    assert unauthenticated.status_code == 401
    await _add_user(users_factory, role=UserRole.user)
    await _login(client)
    assert (await client.post("/auth/accept-terms", json={})).status_code == 422


async def test_a_new_terms_version_asks_every_role_again(
    client: httpx.AsyncClient,
    users_factory: SessionFactory,
    terms_version: Callable[[str], None],
) -> None:
    await _add_user(users_factory, role=UserRole.admin)
    await _login(client)
    assert (await client.get("/auth/me")).json()["terms_required"] is True
    await client.post("/auth/accept-terms", json={"version": CURRENT_TERMS})
    assert (await client.get("/auth/me")).json()["terms_required"] is False

    terms_version("2027-01-taslak-2")
    me = (await client.get("/auth/me")).json()
    assert (me["terms_version"], me["terms_current_version"], me["terms_required"]) == (
        CURRENT_TERMS,
        "2027-01-taslak-2",
        True,
    )
    old = await client.post("/auth/accept-terms", json={"version": CURRENT_TERMS})
    assert old.status_code == 409
    renewed = await client.post("/auth/accept-terms", json={"version": "2027-01-taslak-2"})
    assert (renewed.json()["terms_version"], renewed.json()["terms_required"]) == (
        "2027-01-taslak-2",
        False,
    )
