"""The waitlist of the closed beta (task 34): people who asked for an invitation."""

from datetime import datetime

from sqlalchemy import Index, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.common import Base, PgEnum, UuidPkMixin


class WaitlistProfession(PgEnum):
    mali_musavir = "mali_musavir"
    ik_uzmani = "ik_uzmani"
    avukat = "avukat"
    diger = "diger"


class WaitlistEntryStatus(PgEnum):
    new = "new"
    invited = "invited"
    declined = "declined"


# The migration (0026) repeats the labels literally; tests/test_orm_consistency.py checks them.
WAITLIST_ENUM_TYPES = {
    "waitlist_profession": WaitlistProfession,
    "waitlist_status": WaitlistEntryStatus,
}


class WaitlistEntry(UuidPkMixin, Base):
    __tablename__ = "waitlist_entry"
    __table_args__ = (
        # The per-IP hourly limit counts the newest rows of one hash.
        Index("ix_waitlist_entry_ip_hash_created_at", "ip_hash", "created_at"),
        Index("ix_waitlist_entry_created_at", "created_at"),
    )

    full_name: Mapped[str]
    # Stored lower-cased (hukuk_models.waitlist.Email); unique on that value.
    email: Mapped[str] = mapped_column(unique=True)
    profession: Mapped[WaitlistProfession] = mapped_column(
        WaitlistProfession.pg_type("waitlist_profession")
    )
    city: Mapped[str]
    # The privacy-notice version (`Settings.terms_version`) the person agreed to, and when.
    consent_version: Mapped[str]
    consented_at: Mapped[datetime]
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    # HMAC-SHA256 hex of the client IP under `WAITLIST_IP_SECRET`; the IP itself is never stored.
    # NULL when the request carried no client address.
    ip_hash: Mapped[str | None]
    status: Mapped[WaitlistEntryStatus] = mapped_column(
        WaitlistEntryStatus.pg_type("waitlist_status"), server_default=text("'new'")
    )
