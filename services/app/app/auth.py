"""Login, logout and the session dependencies (task 08).

Sessions are server-side: the client holds an opaque token (cookie `hukuk_session` or
`Authorization: Bearer`), the database holds its SHA-256. The lifetime is fixed
(`SESSION_TTL_HOURS`) and not extended by use.

CSRF: a state-changing request authenticated by the cookie must declare
`Content-Type: application/json` (else 415). A cross-site HTML form cannot send that type, and
a cross-site `fetch` with it needs a CORS preflight, which this app never grants; SameSite=Lax
already keeps the cookie off cross-site POSTs. Together that is enough for Phase 1. Requests
authenticated by Bearer are exempt: the browser never adds that header by itself.

A file upload is `multipart/form-data`, a type a cross-site form can send. On the upload routes
only (`POST /files`, `POST /files/{id}/versions`) it is accepted by cookie with an
`X-Requested-With` header, which a page can add to a script request but a form cannot, and a
cross-site script request with it needs the same CORS preflight. Any other route or method keeps
the JSON rule.
"""

import asyncio
import hashlib
import hmac
import math
import re
import secrets
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy import ColumnElement, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import make_session_factory
from app.errors import ApiError
from app.models.user import AppUser, LoginAttempt, UserRole, UserSession
from app.settings import Settings, get_settings
from hukuk_models import AcceptTermsRequest, ErrorCode, LoginRequest, UserOut

COOKIE_NAME = "hukuk_session"
MIN_PASSWORD_LENGTH = 12
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
UPLOAD_HEADER = "x-requested-with"
UPLOAD_PATH = re.compile(r"/files(/[0-9a-f-]{36}/versions)?", re.IGNORECASE)
LAST_SEEN_INTERVAL = timedelta(minutes=5)

router = APIRouter(prefix="/auth", tags=["auth"])

# The stored password of an invited account that has not chosen one yet: not an argon2 hash, so
# no password verifies against it (task 36). `login` checks it explicitly and spends the same
# time as for an unknown e-mail.
UNUSABLE_PASSWORD_HASH = "!invited"

_hasher = PasswordHasher()
# Verified against when the e-mail is unknown, so that the response time does not tell.
_DUMMY_HASH = _hasher.hash("dummy password for timing")


class LoginResponse(BaseModel):
    user: UserOut
    token: str


def normalize_email(email: str) -> str:
    return email.strip().lower()


def hash_password(password: str) -> str:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"password must have at least {MIN_PASSWORD_LENGTH} characters")
    return _hasher.hash(password)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def terms_required(user: AppUser, settings: Settings) -> bool:
    """The one place that says whether `user` must accept the terms (task 32): the stored
    version is not the current one, or there is none."""
    return user.terms_version != settings.terms_version


def require_accepted_terms(user: AppUser, settings: Settings) -> None:
    """A `user` account asks nothing before it has accepted the current terms (403); `admin` and
    `reviewer` are not blocked, so the dashboard keeps working (the web still shows them the
    consent screen)."""
    if user.role == UserRole.user and terms_required(user, settings):
        raise ApiError(403, ErrorCode.terms_not_accepted)


def user_out(user: AppUser, settings: Settings) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=user.role.value,
        terms_accepted_at=user.terms_accepted_at,
        terms_version=user.terms_version,
        terms_current_version=settings.terms_version,
        terms_required=terms_required(user, settings),
    )


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    async with make_session_factory(request.app.state.engine)() as session:
        yield session


Db = Annotated[AsyncSession, Depends(get_db)]


def _unauthorized() -> ApiError:
    return ApiError(401, ErrorCode.unauthorized)


def _request_token(request: Request) -> str:
    """The session token of the request: Bearer first, else the cookie (CSRF-checked).

    When both are present, Bearer wins and the cookie is ignored: an invalid Bearer does not
    fall back to the cookie, and the CSRF check applies only to the cookie path.
    """
    scheme, _, bearer = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and bearer.strip():
        return bearer.strip()
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise _unauthorized()
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    upload = (
        request.method == "POST"
        and UPLOAD_PATH.fullmatch(request.url.path) is not None
        and content_type == "multipart/form-data"
        and UPLOAD_HEADER in request.headers
    )
    if request.method in UNSAFE_METHODS and content_type != "application/json" and not upload:
        raise ApiError(415, ErrorCode.unsupported_media_type)
    return token


async def current_session(
    token: Annotated[str, Depends(_request_token)], db: Db
) -> tuple[AppUser, UserSession]:
    now = datetime.now(UTC)
    row = (
        await db.execute(
            select(AppUser, UserSession)
            .join(UserSession, UserSession.user_id == AppUser.id)
            .where(
                UserSession.token_hash == token_hash(token),
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > now,
                AppUser.is_active.is_(True),
            )
        )
    ).one_or_none()
    if row is None:
        raise _unauthorized()
    user, session = row.tuple()
    if session.last_seen_at is None or now - session.last_seen_at > LAST_SEEN_INTERVAL:
        session.last_seen_at = now
    # Authentication must never retain a transaction for the lifetime of an SSE response.
    await db.commit()
    return user, session


CurrentSession = Annotated[tuple[AppUser, UserSession], Depends(current_session)]


async def current_user(auth: CurrentSession) -> AppUser:
    return auth[0]


CurrentUser = Annotated[AppUser, Depends(current_user)]


def require_role(role: Literal["admin", "reviewer"]) -> Callable[[AppUser], Awaitable[AppUser]]:
    """Dependency: 403 unless the user has `role`; an admin passes every role check."""
    required = UserRole(role)

    async def check(user: CurrentUser) -> AppUser:
        if user.role not in (required, UserRole.admin):
            raise ApiError(403, ErrorCode.forbidden)
        return user

    return check


async def login_retry_after(
    db: AsyncSession, email: str, ip: str | None, now: datetime, settings: Settings
) -> int | None:
    """Seconds until a login may be tried again, or None when it may be tried now.

    Blocked when, inside the window ending at `now`, the e-mail has `login_max_fails_per_email`
    failed attempts or the IP has `login_max_fails_per_ip`. A success does not clear them: the
    window just slides. The block lifts when the oldest failure that still counts leaves it.
    """
    window = timedelta(minutes=settings.login_window_minutes)
    scopes: list[tuple[ColumnElement[bool], int]] = [
        (LoginAttempt.email == email, settings.login_max_fails_per_email)
    ]
    if ip is not None:
        scopes.append((LoginAttempt.ip == ip, settings.login_max_fails_per_ip))
    waits: list[int] = []
    for scope, limit in scopes:
        newest_failures = (
            (
                await db.execute(
                    select(LoginAttempt.attempted_at)
                    .where(
                        scope,
                        LoginAttempt.succeeded.is_(False),
                        LoginAttempt.attempted_at > now - window,
                    )
                    .order_by(LoginAttempt.attempted_at.desc())
                    .limit(limit)
                )
            )
            .scalars()
            .all()
        )
        if len(newest_failures) >= limit:
            waits.append(max(1, math.ceil((newest_failures[-1] + window - now).total_seconds())))
    return max(waits) if waits else None


async def start_session(
    db: AsyncSession, user: AppUser, response: Response, settings: Settings, now: datetime
) -> str:
    """Open a session for `user`, commit, set the cookie and return the token (login and the
    acceptance of an invitation)."""
    user.last_login_at = now
    token = secrets.token_urlsafe(32)
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=token_hash(token),
            expires_at=now + timedelta(hours=settings.session_ttl_hours),
        )
    )
    await db.commit()
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=settings.session_ttl_hours * 3600,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
    )
    return token


@router.post("/login")
async def login(body: LoginRequest, request: Request, response: Response, db: Db) -> LoginResponse:
    settings = get_settings()
    email = normalize_email(body.email)
    ip = request.client.host if request.client else None
    now = datetime.now(UTC)
    # One login per e-mail at a time, from the count to the committed attempt row: concurrent
    # wrong passwords cannot all pass the count. Released by the commit (or the rollback).
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(lower(:email)))"), {"email": email}
    )
    retry_after = await login_retry_after(db, email, ip, now, settings)
    if retry_after is not None:
        raise ApiError(
            429,
            ErrorCode.too_many_attempts,
            {"retry_after": retry_after},
            {"Retry-After": str(retry_after)},
        )
    user = (await db.execute(select(AppUser).where(AppUser.email == email))).scalar_one_or_none()
    has_password = user is not None and user.password_hash != UNUSABLE_PASSWORD_HASH
    try:
        await asyncio.to_thread(
            _hasher.verify,
            user.password_hash if user and has_password else _DUMMY_HASH,
            body.password,
        )
        password_ok = True
    except (VerificationError, InvalidHashError):
        password_ok = False
    succeeded = user is not None and has_password and password_ok and user.is_active
    db.add(LoginAttempt(email=email, ip=ip, succeeded=succeeded, attempted_at=now))
    if user is None or not succeeded:
        await db.commit()
        raise _unauthorized()

    if _hasher.check_needs_rehash(user.password_hash):
        user.password_hash = await asyncio.to_thread(_hasher.hash, body.password)
    token = await start_session(db, user, response, settings, now)
    return LoginResponse(user=user_out(user, settings), token=token)


@router.post("/logout", status_code=204)
async def logout(response: Response, auth: CurrentSession, db: Db) -> None:
    auth[1].revoked_at = datetime.now(UTC)
    await db.commit()
    response.delete_cookie(
        COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=get_settings().cookie_secure,
    )


@router.get("/me")
async def me(user: CurrentUser, settings: Annotated[Settings, Depends(get_settings)]) -> UserOut:
    return user_out(user, settings)


@router.post("/accept-terms")
async def accept_terms(
    body: AcceptTermsRequest,
    user: CurrentUser,
    db: Db,
    settings: Annotated[Settings, Depends(get_settings)],
) -> UserOut:
    """Record the first-login consent. Only the current version can be accepted (409 otherwise:
    the page the user read is out of date). Accepting the current version again changes
    nothing: the first acceptance time stays."""
    if body.version != settings.terms_version:
        raise ApiError(409, ErrorCode.terms_version_mismatch)
    # One conditional UPDATE, not read-then-write: two concurrent accepts both see "required",
    # but only the first matches the WHERE; the second changes nothing, so the first
    # acceptance time is kept.
    await db.execute(
        update(AppUser)
        .where(
            AppUser.id == user.id,
            AppUser.terms_version.is_distinct_from(settings.terms_version),
        )
        .values(terms_accepted_at=datetime.now(UTC), terms_version=settings.terms_version)
    )
    await db.commit()
    await db.refresh(user)
    return user_out(user, settings)


async def kb_reader(
    request: Request, db: Db, settings: Annotated[Settings, Depends(get_settings)]
) -> None:
    """Only KB read routes accept the agent key; session access retains its role check."""
    key = request.headers.get("x-service-key")
    if key is not None:
        if settings.kb_service_key is None or not hmac.compare_digest(
            key.encode(), settings.kb_service_key.get_secret_value().encode()
        ):
            raise _unauthorized()
        return
    await current_session(_request_token(request), db)
