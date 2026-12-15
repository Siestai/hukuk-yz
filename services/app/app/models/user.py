"""Users and server-side sessions (data-model.md §3, task 08)."""

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, Index, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.common import Base, PgEnum, UuidPkMixin


class UserRole(PgEnum):
    admin = "admin"
    reviewer = "reviewer"
    user = "user"  # the closed beta chat (task 15): /chat/* only


# The migrations (0005, 0015) repeat the labels literally; tests/test_orm_consistency.py checks
# them.
USER_ROLE_TYPE = "user_role"


class AppUser(UuidPkMixin, Base):
    __tablename__ = "app_user"

    # Stored lower-cased (app.auth.normalize_email); unique on that value.
    email: Mapped[str] = mapped_column(unique=True)
    display_name: Mapped[str]
    role: Mapped[UserRole] = mapped_column(UserRole.pg_type(USER_ROLE_TYPE))
    password_hash: Mapped[str]
    is_active: Mapped[bool] = mapped_column(server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    last_login_at: Mapped[datetime | None]
    # The first-login consent (task 32): when the user accepted which version of the terms.
    terms_accepted_at: Mapped[datetime | None]
    terms_version: Mapped[str | None]


class UserSession(UuidPkMixin, Base):
    __tablename__ = "user_session"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"), index=True)
    # SHA-256 hex of the opaque token; the raw token is never stored.
    token_hash: Mapped[str] = mapped_column(unique=True)
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]
    last_seen_at: Mapped[datetime | None]


class LoginAttempt(UuidPkMixin, Base):
    """One call of `POST /auth/login` (task 10a); the rate limit counts the failed ones in a
    window. A table, not a counter in memory, because several `app` replicas may run."""

    __tablename__ = "login_attempt"
    __table_args__ = (
        Index("ix_login_attempt_email_attempted_at", "email", "attempted_at"),
        Index("ix_login_attempt_ip_attempted_at", "ip", "attempted_at"),
        Index("ix_login_attempt_attempted_at", "attempted_at"),
    )

    # As sent, normalized (app.auth.normalize_email); the user need not exist.
    email: Mapped[str]
    ip: Mapped[str | None]
    succeeded: Mapped[bool]
    attempted_at: Mapped[datetime] = mapped_column(server_default=text("now()"))


class UserInvite(UuidPkMixin, Base):
    """A one-time link that lets an invited person choose a password (task 36). The state
    (pending, expired, accepted) is derived from `expires_at`, `used_at` and `revoked_at`."""

    __tablename__ = "user_invite"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"), index=True)
    # SHA-256 hex of the opaque token in the link; the raw token is never stored.
    token_hash: Mapped[str] = mapped_column(unique=True)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]
    # Passwords refused on this link; at `INVITE_MAX_FAILED_ATTEMPTS` the link is revoked.
    failed_attempts: Mapped[int] = mapped_column(server_default=text("0"))
