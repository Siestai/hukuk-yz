"""source: categories `regulation` and `general_letter`, and the document legal status (task 27b)

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-01

Hand-written (docs/tasks/27-legislation-stage-2.md, 27b). `hukuk-ingest documents` loads
yönetmelik and tebliğ (`regulation`) and genel yazı (`general_letter`) as source types of their
own (md. 28; genelge, iç emri and talimat stay `admin_act`), and records whether a whole document
is in force:

- `source_category` gets the labels `regulation` and `general_letter` (`chunk.category` uses the
  same type);
- enum `legal_status` (`yururlukte`, `mulga`, `bilinmiyor`) and `source.legal_status`, not null,
  default `bilinmiyor`: every existing source is `bilinmiyor` (set only from an explicit
  statement in the file, `hukuk_ingest.documents.status`).

`ALTER TYPE ... ADD VALUE` may run in the migration's transaction (PostgreSQL 12+) as long as the
new labels are not used in it, and they are not. The column default is a constant: adding it does
not rewrite `source`.

Downgrade: Postgres cannot drop an enum label, so the type is swapped for one without the two
labels. Rows of the two categories cannot be expressed in it: their chunks are deleted (the index
is rebuilt from the records), and their sources become `admin_act` with status `withdrawn`, so
that nothing indexes or serves them; their extractions stay (parser `documents`). This loses the
category of those sources, as 0011 lost the `gorus` type.
"""

from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None

NEW_CATEGORIES = ("regulation", "general_letter")
# source_category as 0002 created it.
OLD_CATEGORIES = (
    "statute",
    "treaty",
    "decision",
    "admin_act",
    "collective_agreement",
    "case_document",
    "doctrine",
    "calc",
)
LEGAL_STATUSES = ("yururlukte", "mulga", "bilinmiyor")
DEFAULT_STATUS = "bilinmiyor"


def upgrade() -> None:
    for label in NEW_CATEGORIES:
        op.execute(f"ALTER TYPE source_category ADD VALUE '{label}'")
    labels = ", ".join(f"'{s}'" for s in LEGAL_STATUSES)
    op.execute(f"CREATE TYPE legal_status AS ENUM ({labels})")
    op.execute(
        "ALTER TABLE source ADD COLUMN legal_status legal_status NOT NULL "
        f"DEFAULT '{DEFAULT_STATUS}'"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE source DROP COLUMN legal_status")
    op.execute("DROP TYPE legal_status")
    new = ", ".join(f"'{c}'" for c in NEW_CATEGORIES)
    op.execute(f"DELETE FROM chunk WHERE category::text IN ({new})")
    op.execute(
        "UPDATE source SET category = 'admin_act', status = 'withdrawn' "
        f"WHERE category::text IN ({new})"
    )
    op.execute("ALTER TYPE source_category RENAME TO source_category_old")
    labels = ", ".join(f"'{c}'" for c in OLD_CATEGORIES)
    op.execute(f"CREATE TYPE source_category AS ENUM ({labels})")
    # The index of the review queue is on (category, status): it is rebuilt with the column.
    for table in ("source", "chunk"):
        op.execute(
            f"ALTER TABLE {table} ALTER COLUMN category TYPE source_category "
            "USING category::text::source_category"
        )
    op.execute("DROP TYPE source_category_old")
