"""Accounts opened by an admin and the one-time invitation link (task 36).

Admin only (`require_role("admin")`):

    GET  /admin/users                   the users with their invitation state
    POST /admin/users/invite            up to 50 rows: opens the accounts, returns the links once
    POST /admin/users/{id}/reinvite     replaces the open links of an account with no password yet
    POST /admin/users/{id}/deactivate   switches the account off and ends its sessions

No session needed (the link is the credential):

    GET  /auth/invite/{token}           who the link is for
    POST /auth/invite/{token}           chooses the password, signs in

The raw token exists only in the link: the database keeps its SHA-256. A link that does not work
(unknown, expired, used, revoked) always answers 404 `invite_invalid`. An invited account is a
real `app_user` row whose password is `UNUSABLE_PASSWORD_HASH` until the link is used; its
invitation state is derived from `user_invite`, `app_user` has no column for it.
"""

import asyncio
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import ColumnElement, and_, case, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import (
    UNUSABLE_PASSWORD_HASH,
    Db,
    LoginResponse,
    hash_password,
    require_role,
    start_session,
    token_hash,
    user_out,
)
from app.errors import ApiError
from app.models.user import AppUser, UserInvite, UserRole, UserSession
from app.settings import Settings, get_settings
from hukuk_models import ErrorCode
from hukuk_models.invite import (
    AcceptInviteRequest,
    AdminUserListResponse,
    AdminUserOut,
    InviteInfo,
    InviteRequest,
    InviteResponse,
    InviteRowResult,
    InviteState,
    ReinviteResponse,
)
from hukuk_models.waitlist import Email, Name

# Refused passwords one link takes before it is revoked.
MAX_FAILED_ATTEMPTS = 10

router = APIRouter(prefix="/admin/users", tags=["users"])
public_router = APIRouter(prefix="/auth/invite", tags=["auth"])

AdminUser = Annotated[AppUser, Depends(require_role("admin"))]
AppSettings = Annotated[Settings, Depends(get_settings)]

_EMAIL = TypeAdapter(Email)
_NAME = TypeAdapter(Name)


async def revoke_sessions(session: AsyncSession, user: AppUser) -> None:
    await session.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )


async def revoke_open_invites(session: AsyncSession, user_id: uuid.UUID) -> None:
    await session.execute(
        update(UserInvite)
        .where(UserInvite.user_id == user_id, UserInvite.used_at.is_(None))
        .where(UserInvite.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )


async def deactivate_user(session: AsyncSession, user: AppUser) -> None:
    """Switch the account off, end its sessions and revoke its open links; the caller commits.
    The CLI (`python -m app.users deactivate`) and `POST /admin/users/{id}/deactivate` both come
    here."""
    user.is_active = False
    await revoke_sessions(session, user)
    await revoke_open_invites(session, user.id)


def _invite_url(token: str, settings: Settings) -> str:
    path = f"/davet/{token}"
    return f"{settings.web_base_url}{path}" if settings.web_base_url else path


def _new_invite(
    db: AsyncSession, user_id: uuid.UUID, admin_id: uuid.UUID, settings: Settings
) -> tuple[str, UserInvite]:
    token = secrets.token_urlsafe(32)
    invite = UserInvite(
        user_id=user_id,
        token_hash=token_hash(token),
        created_by=admin_id,
        expires_at=datetime.now(UTC) + timedelta(days=settings.invite_ttl_days),
    )
    db.add(invite)
    return token, invite


def _state(user: AppUser, used: bool, open_: bool) -> InviteState:
    if used:
        return "accepted"
    if user.password_hash == UNUSABLE_PASSWORD_HASH:
        return "pending" if open_ else "expired"
    return "none"


def _admin_out(user: AppUser, used: bool, open_: bool) -> AdminUserOut:
    return AdminUserOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=user.role.value,
        is_active=user.is_active,
        created_at=user.created_at,
        last_login_at=user.last_login_at,
        terms_accepted_at=user.terms_accepted_at,
        invite_status=_state(user, used, open_),
    )


@router.get("")
async def list_users(db: Db, _: AdminUser) -> AdminUserListResponse:
    now = datetime.now(UTC)
    flags = {
        row.user_id: (row.used, row.open)
        for row in await db.execute(
            select(
                UserInvite.user_id,
                func.bool_or(UserInvite.used_at.is_not(None)).label("used"),
                func.bool_or(_is_open(now)).label("open"),
            ).group_by(UserInvite.user_id)
        )
    }
    users = (
        (await db.execute(select(AppUser).order_by(AppUser.created_at.desc(), AppUser.email)))
        .scalars()
        .all()
    )
    return AdminUserListResponse(
        total=len(users), items=[_admin_out(u, *flags.get(u.id, (False, False))) for u in users]
    )


@router.post("/invite")
async def invite_users(
    body: InviteRequest, db: Db, admin: AdminUser, settings: AppSettings
) -> InviteResponse:
    """One result per distinct e-mail, in the order sent; each row is its own transaction, so a
    bad or existing row does not stop the others. A repeated e-mail is handled once."""
    admin_id = admin.id
    role = UserRole(body.role)
    seen: set[str] = set()
    results: list[InviteRowResult] = []
    for row in body.items:
        try:
            email = _EMAIL.validate_python(row.email)
            name = _NAME.validate_python(row.display_name)
        except ValidationError:
            results.append(
                InviteRowResult(
                    email=row.email.strip(), display_name=row.display_name.strip(), status="invalid"
                )
            )
            continue
        if email in seen:
            continue
        seen.add(email)
        user = AppUser(
            email=email,
            display_name=name,
            role=role,
            password_hash=UNUSABLE_PASSWORD_HASH,
            is_active=True,
        )
        if not await _add_if_new(db, user):
            results.append(InviteRowResult(email=email, display_name=name, status="exists"))
            continue
        user_id = user.id
        token, _ = _new_invite(db, user_id, admin_id, settings)
        await db.commit()
        results.append(
            InviteRowResult(
                email=email,
                display_name=name,
                status="created",
                user_id=user_id,
                invite_url=_invite_url(token, settings),
            )
        )
    return InviteResponse(items=results, web_base_url_configured=settings.web_base_url is not None)


async def _add_if_new(db: AsyncSession, user: AppUser) -> bool:
    """Add `user` unless the e-mail is registered; False then (the account does not change)."""
    if await db.scalar(select(AppUser.id).where(AppUser.email == user.email)) is not None:
        return False
    db.add(user)
    try:
        await db.flush()
    except IntegrityError:  # opened by a parallel request since the lookup
        await db.rollback()
        return False
    return True


async def _user_or_404(db: AsyncSession, user_id: uuid.UUID) -> AppUser:
    user = (
        await db.execute(select(AppUser).where(AppUser.id == user_id).with_for_update())
    ).scalar_one_or_none()
    if user is None:
        raise ApiError(404, ErrorCode.not_found)
    return user


@router.post("/{user_id}/reinvite")
async def reinvite_user(
    user_id: uuid.UUID, db: Db, admin: AdminUser, settings: AppSettings
) -> ReinviteResponse:
    admin_id = admin.id
    user = await _user_or_404(db, user_id)
    if not user.is_active or user.password_hash != UNUSABLE_PASSWORD_HASH:
        raise ApiError(409, ErrorCode.invite_not_applicable)
    await revoke_open_invites(db, user.id)
    token, invite = _new_invite(db, user.id, admin_id, settings)
    await db.commit()
    return ReinviteResponse(
        invite_url=_invite_url(token, settings),
        expires_at=invite.expires_at,
        web_base_url_configured=settings.web_base_url is not None,
    )


@router.post("/{user_id}/deactivate")
async def deactivate(user_id: uuid.UUID, db: Db, admin: AdminUser) -> AdminUserOut:
    if user_id == admin.id:
        raise ApiError(409, ErrorCode.cannot_deactivate_self)
    # The active admins are locked first, in id order, then the target: two admins switching
    # each other off in parallel take turns (no lock cycle) and the second one sees one admin.
    active_admins = (
        (
            await db.execute(
                select(AppUser.id)
                .where(AppUser.role == UserRole.admin, AppUser.is_active.is_(True))
                .order_by(AppUser.id)
                .with_for_update()
            )
        )
        .scalars()
        .all()
    )
    user = await _user_or_404(db, user_id)
    if user.role == UserRole.admin and user.is_active and len(active_admins) <= 1:
        raise ApiError(409, ErrorCode.last_admin)
    await deactivate_user(db, user)
    await db.commit()
    await db.refresh(user)
    used, open_ = await _invite_flags(db, user.id)
    return _admin_out(user, used, open_)


async def _invite_flags(db: AsyncSession, user_id: uuid.UUID) -> tuple[bool, bool]:
    row = (
        await db.execute(
            select(
                func.coalesce(func.bool_or(UserInvite.used_at.is_not(None)), False),
                func.coalesce(func.bool_or(_is_open(datetime.now(UTC))), False),
            ).where(UserInvite.user_id == user_id)
        )
    ).one()
    return bool(row[0]), bool(row[1])


def _is_open(now: datetime) -> ColumnElement[bool]:
    """The link has not been used, revoked or outlived."""
    return and_(
        UserInvite.used_at.is_(None), UserInvite.revoked_at.is_(None), UserInvite.expires_at > now
    )


async def _invited_person(
    db: AsyncSession, hashed: str, now: datetime
) -> tuple[uuid.UUID, str, str]:
    row = (
        await db.execute(
            select(AppUser.id, AppUser.email, AppUser.display_name)
            .join(UserInvite, UserInvite.user_id == AppUser.id)
            .where(
                UserInvite.token_hash == hashed,
                _is_open(now),
                AppUser.is_active.is_(True),
                AppUser.password_hash == UNUSABLE_PASSWORD_HASH,
            )
        )
    ).one_or_none()
    if row is None:
        raise ApiError(404, ErrorCode.invite_invalid)
    return row.id, row.email, row.display_name


@public_router.get("/{token}")
async def invite_info(token: str, db: Db) -> InviteInfo:
    _, email, name = await _invited_person(db, token_hash(token), datetime.now(UTC))
    return InviteInfo(email=email, display_name=name)


async def _count_failure(db: AsyncSession, hashed: str, now: datetime) -> None:
    attempts = UserInvite.failed_attempts + 1
    await db.execute(
        update(UserInvite)
        .where(
            UserInvite.token_hash == hashed,
            UserInvite.used_at.is_(None),
            UserInvite.revoked_at.is_(None),
        )
        .values(
            failed_attempts=attempts,
            revoked_at=case((attempts >= MAX_FAILED_ATTEMPTS, now), else_=UserInvite.revoked_at),
        )
    )
    await db.commit()


@public_router.post("/{token}")
async def accept_invite(
    token: str, body: AcceptInviteRequest, response: Response, db: Db, settings: AppSettings
) -> LoginResponse:
    now = datetime.now(UTC)
    hashed = token_hash(token)
    await _invited_person(db, hashed, now)
    try:
        password_hash = await asyncio.to_thread(hash_password, body.password)
    except ValueError:
        await _count_failure(db, hashed, now)
        raise ApiError(422, ErrorCode.validation_error, {"fields": ["password"]}) from None
    # Lock order is user, then link: the same as reinvite and deactivate (`_user_or_404`), so
    # a parallel accept and reinvite / deactivate wait for each other and cannot deadlock.
    owner_id = (
        await db.execute(select(UserInvite.user_id).where(UserInvite.token_hash == hashed))
    ).scalar_one_or_none()
    locked = (
        None
        if owner_id is None
        else (
            await db.execute(select(AppUser).where(AppUser.id == owner_id).with_for_update())
        ).scalar_one_or_none()
    )
    if locked is None or not locked.is_active or locked.password_hash != UNUSABLE_PASSWORD_HASH:
        await db.rollback()
        raise ApiError(404, ErrorCode.invite_invalid)
    # Closing the link is one conditional UPDATE, not read-then-write: the user row is held, so
    # a second submission waits for it, then finds the password set and matches nothing.
    closed = (
        await db.execute(
            update(UserInvite)
            .where(UserInvite.token_hash == hashed, _is_open(now))
            .values(used_at=now)
            .returning(UserInvite.id)
        )
    ).scalar_one_or_none()
    if closed is None:
        await db.rollback()
        raise ApiError(404, ErrorCode.invite_invalid)
    locked.password_hash = password_hash
    await db.flush()
    user_id = locked.id
    user = await db.get(AppUser, user_id)
    assert user is not None
    session_token = await start_session(db, user, response, settings, now)
    return LoginResponse(user=user_out(user, settings), token=session_token)
