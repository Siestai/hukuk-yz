"""The waitlist of the closed beta (task 34).

Public (no session):

    GET  /waitlist/status   {open, consent_version}
    POST /waitlist          a request for an invitation

Admin only:

    GET   /admin/waitlist        the entries, newest first, paged
    PATCH /admin/waitlist/{id}   new / invited / declined

The form is off until `WAITLIST_OPEN` is set (403 `waitlist_closed`). What a caller can learn is
kept small: an e-mail already on the list gets the same 202 as a new one, and a filled honeypot
field gets it too, with no record. The per-IP hourly limit counts the entries one IP hash made in
the last hour (`ip_hash`, HMAC-SHA256 of the address under `WAITLIST_IP_SECRET`: the address itself
is never stored), so there is no extra table; the count and the insert run under one advisory
lock per hash, so parallel requests cannot all pass the count.
"""

import hashlib
import hmac
import math
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert

from app.auth import Db, require_role
from app.errors import ApiError
from app.models.waitlist import WaitlistEntry, WaitlistEntryStatus
from app.review_common import Limit, Offset, page
from app.settings import Settings, get_settings
from hukuk_models import ErrorCode
from hukuk_models.waitlist import (
    WaitlistAccepted,
    WaitlistEntryOut,
    WaitlistListResponse,
    WaitlistRequest,
    WaitlistStatus,
    WaitlistStatusResponse,
    WaitlistStatusUpdate,
)

HOUR = timedelta(hours=1)

router = APIRouter(prefix="/waitlist", tags=["waitlist"])
admin_router = APIRouter(
    prefix="/admin/waitlist", tags=["waitlist"], dependencies=[Depends(require_role("admin"))]
)

AppSettings = Annotated[Settings, Depends(get_settings)]


# The bucket of a request with no client address: the limit still counts, as one shared counter.
UNKNOWN_CLIENT = "unknown"


def ip_hash(ip: str | None, settings: Settings) -> str | None:
    """HMAC-SHA256 hex of the client address; None only without a key (a closed form).

    A request with no client address (`request.client is None`) falls into one fixed bucket instead
    of skipping the limit."""
    if settings.waitlist_ip_secret is None:
        return None
    key = settings.waitlist_ip_secret.get_secret_value().encode()
    return hmac.new(key, (ip or UNKNOWN_CLIENT).encode(), hashlib.sha256).hexdigest()


@router.get("/status")
async def waitlist_status(settings: AppSettings) -> WaitlistStatusResponse:
    return WaitlistStatusResponse(
        open=settings.waitlist_open, consent_version=settings.terms_version
    )


@router.post("", status_code=202)
async def join_waitlist(
    body: WaitlistRequest, request: Request, db: Db, settings: AppSettings
) -> WaitlistAccepted:
    if not settings.waitlist_open:
        raise ApiError(403, ErrorCode.waitlist_closed)
    if body.website.strip():
        return WaitlistAccepted()
    if body.consent_version != settings.terms_version:
        raise ApiError(409, ErrorCode.waitlist_version_mismatch)

    now = datetime.now(UTC)
    hashed = ip_hash(request.client.host if request.client else None, settings)
    if hashed is not None:
        await db.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:hash, 0))"),
            {"hash": f"waitlist:{hashed}"},
        )
        newest = (
            (
                await db.execute(
                    select(WaitlistEntry.created_at)
                    .where(WaitlistEntry.ip_hash == hashed, WaitlistEntry.created_at > now - HOUR)
                    .order_by(WaitlistEntry.created_at.desc())
                    .limit(settings.waitlist_max_per_ip_hour)
                )
            )
            .scalars()
            .all()
        )
        if len(newest) >= settings.waitlist_max_per_ip_hour:
            retry_after = max(1, math.ceil((newest[-1] + HOUR - now).total_seconds()))
            raise ApiError(
                429,
                ErrorCode.waitlist_rate_limited,
                {"retry_after": retry_after},
                {"Retry-After": str(retry_after)},
            )
    # An address already on the list changes nothing and answers the same.
    await db.execute(
        insert(WaitlistEntry)
        .values(
            full_name=body.full_name,
            email=body.email,
            profession=body.profession,
            city=body.city,
            consent_version=body.consent_version,
            consented_at=now,
            ip_hash=hashed,
        )
        .on_conflict_do_nothing(index_elements=["email"])
    )
    await db.commit()
    return WaitlistAccepted()


def _out(entry: WaitlistEntry) -> WaitlistEntryOut:
    return WaitlistEntryOut(
        id=entry.id,
        full_name=entry.full_name,
        email=entry.email,
        profession=entry.profession.value,
        city=entry.city,
        consent_version=entry.consent_version,
        consented_at=entry.consented_at,
        created_at=entry.created_at,
        status=entry.status.value,
    )


@admin_router.get("")
async def list_waitlist(
    db: Db,
    limit: Limit = 50,
    offset: Offset = 0,
    status: Annotated[WaitlistStatus | None, Query()] = None,
) -> WaitlistListResponse:
    stmt = select(WaitlistEntry).order_by(WaitlistEntry.created_at.desc(), WaitlistEntry.id)
    if status is not None:
        stmt = stmt.where(WaitlistEntry.status == WaitlistEntryStatus(status))
    total, rows = await page(db, stmt, limit, offset)
    return WaitlistListResponse(total=total, items=[_out(row.WaitlistEntry) for row in rows])


@admin_router.patch("/{entry_id}")
async def update_waitlist_entry(
    entry_id: uuid.UUID, body: WaitlistStatusUpdate, db: Db
) -> WaitlistEntryOut:
    entry = await db.get(WaitlistEntry, entry_id)
    if entry is None:
        raise ApiError(404, ErrorCode.not_found)
    entry.status = WaitlistEntryStatus(body.status)
    await db.commit()
    return _out(entry)
