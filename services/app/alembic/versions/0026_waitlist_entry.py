"""waitlist_entry: the waitlist of the closed beta (task 34)

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-15

Hand-written (docs/tasks/34-landing-waitlist.md). Adds the enums `waitlist_profession` and
`waitlist_status` and the table `waitlist_entry`: name, e-mail (lower-cased, unique), profession,
city, the privacy-notice version the person agreed to and when, the HMAC of the client IP (never
the IP), and the admin's status (default 'new').

Indexes: (`ip_hash`, `created_at`) serves the hourly per-IP limit, `created_at` the admin list.

The downgrade drops the table and the two enums (the list is lost).
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None

ENUMS = {
    "waitlist_profession": ("mali_musavir", "ik_uzmani", "avukat", "diger"),
    "waitlist_status": ("new", "invited", "declined"),
}


def _enum(name: str) -> pg.ENUM:
    return pg.ENUM(*ENUMS[name], name=name, create_type=False)


def upgrade() -> None:
    for name, labels in ENUMS.items():
        pg.ENUM(*labels, name=name).create(op.get_bind(), checkfirst=False)
    op.create_table(
        "waitlist_entry",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("full_name", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("profession", _enum("waitlist_profession"), nullable=False),
        sa.Column("city", sa.Text(), nullable=False),
        sa.Column("consent_version", sa.Text(), nullable=False),
        sa.Column("consented_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("ip_hash", sa.Text(), nullable=True),
        sa.Column(
            "status", _enum("waitlist_status"), server_default=sa.text("'new'"), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name="pk_waitlist_entry"),
        sa.UniqueConstraint("email", name="uq_waitlist_entry_email"),
    )
    op.create_index(
        "ix_waitlist_entry_ip_hash_created_at", "waitlist_entry", ["ip_hash", "created_at"]
    )
    op.create_index("ix_waitlist_entry_created_at", "waitlist_entry", ["created_at"])


def downgrade() -> None:
    op.drop_table("waitlist_entry")
    for name in reversed(list(ENUMS)):
        pg.ENUM(name=name).drop(op.get_bind(), checkfirst=False)
