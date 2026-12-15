"""app_user: first-login consent, `terms_accepted_at` and `terms_version` (task 32)

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-15

Hand-written (docs/tasks/32-first-login-consent.md). The closed beta asks every user to accept
the terms of use and to confirm the privacy notice once, at the first login:

- `app_user.terms_accepted_at timestamptz NULL`: server time of the acceptance;
- `app_user.terms_version text NULL`: the `TERMS_VERSION` shown then.

Both are NULL for every existing user, so each of them sees the consent screen at the next login.
Both columns are nullable with no default: adding them does not rewrite `app_user`.

Downgrade drops the two columns (the acceptance record is lost).
"""

import sqlalchemy as sa

from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None

NEW_COLUMNS = ("terms_accepted_at", "terms_version")


def upgrade() -> None:
    op.add_column(
        "app_user", sa.Column("terms_accepted_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("app_user", sa.Column("terms_version", sa.Text(), nullable=True))


def downgrade() -> None:
    for name in reversed(NEW_COLUMNS):
        op.drop_column("app_user", name)
