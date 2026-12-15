"""Accounts opened by an admin with a one-time invitation link (task 36)."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

# `admin` is never offered: the first admin comes from the CLI (`python -m app.users`).
InviteRole = Literal["user", "reviewer"]
InviteRowStatus = Literal["created", "exists", "invalid"]
InviteState = Literal["pending", "expired", "accepted", "none"]

MAX_INVITE_ROWS = 50


class InviteRow(BaseModel):
    # Plain strings, checked row by row: one bad row must not refuse the other 49.
    email: str = Field(max_length=500)
    display_name: str = Field(max_length=500)


class InviteRequest(BaseModel):
    items: list[InviteRow] = Field(min_length=1, max_length=MAX_INVITE_ROWS)
    role: InviteRole = "user"


class InviteRowResult(BaseModel):
    email: str
    display_name: str
    status: InviteRowStatus
    user_id: uuid.UUID | None = None
    # Only on `created`, only in this response: the token is never stored, so it cannot be shown
    # again. `<WEB_BASE_URL>/davet/<token>`, or the bare path without `WEB_BASE_URL`.
    invite_url: str | None = None


class InviteResponse(BaseModel):
    items: list[InviteRowResult]
    web_base_url_configured: bool


class ReinviteResponse(BaseModel):
    invite_url: str
    expires_at: datetime
    web_base_url_configured: bool


class AdminUserOut(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str
    role: Literal["admin", "reviewer", "user"]
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None
    terms_accepted_at: datetime | None
    invite_status: InviteState


class AdminUserListResponse(BaseModel):
    total: int
    items: list[AdminUserOut]


class InviteInfo(BaseModel):
    email: str
    display_name: str


class AcceptInviteRequest(BaseModel):
    password: str = Field(max_length=1024)
