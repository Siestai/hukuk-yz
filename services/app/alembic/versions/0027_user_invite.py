"""user_invite: one-time invitation links for accounts opened by an admin (task 36)

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-15

Hand-written (docs/tasks/36-invite-accounts.md). The closed beta has no open sign-up: an admin
opens the account and passes a link on. One row per link:

- `token_hash`: SHA-256 hex of the link's token (unique); the raw token is never stored;
- `user_id`: the account the link sets the password of; `created_by`: the admin who made it;
- `expires_at`: creation time plus `INVITE_TTL_DAYS`;
- `used_at` / `revoked_at`: set once the password is chosen / the link is replaced or given up;
- `failed_attempts`: refused passwords on this link; ten revoke it.

The state of an invitation (pending, expired, accepted) is derived from these rows, `app_user`
gets no new column. Indexes: the unique `token_hash` serves the link lookup, `user_id` the user
list, `created_by` the lookup of the links one admin made.

Downgrade drops the table (the links are lost; accounts stay).
"""

import sqlalchemy as sa

from alembic import op

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_invite",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failed_attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_user_invite"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["app_user.id"], name="fk_user_invite_user_id_app_user"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["app_user.id"], name="fk_user_invite_created_by_app_user"
        ),
        sa.UniqueConstraint("token_hash", name="uq_user_invite_token_hash"),
    )
    op.create_index("ix_user_invite_user_id", "user_invite", ["user_id"])
    # Both FKs keep the default RESTRICT: there is no user deletion, accounts are only switched off.
    op.create_index("ix_user_invite_created_by", "user_invite", ["created_by"])


def downgrade() -> None:
    op.drop_table("user_invite")
