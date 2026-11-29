"""Decision field of law (docs/tasks/25-search-read-stage-1b.md, 25b).

Adds the enum `decision_domain` (`sosyal_guvenlik`, `is_hukuku`, `karma`, `bilinmiyor`),
`decision.domain` (NOT NULL, default `bilinmiyor`) and `chunk.domain` (nullable: only decision
chunks have one). `chunk` carries its own copy, like `court_level` and `doc_date`, because the
search filters on chunks and a join to `decision` would miss the chunks of a record that is not
approved yet (they belong to an extraction). No index: the filter keeps well over a tenth of the
decisions and the vector search applies it after the HNSW scan anyway.

Both adds are metadata-only (a constant default), so the migration is instant. Existing rows
are not filled here: run `python -m app.loaders.decision_domain` (idempotent, `--dry-run`) after
the upgrade. Until then every decision reads `bilinmiyor` and a chunk reads null, which a
domain filter keeps (nothing disappears from search before the backfill).
"""

from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None

LABELS = ("sosyal_guvenlik", "is_hukuku", "karma", "bilinmiyor")


def upgrade() -> None:
    labels = ", ".join(f"'{label}'" for label in LABELS)
    op.execute(f"CREATE TYPE decision_domain AS ENUM ({labels})")
    op.execute(
        "ALTER TABLE decision ADD COLUMN domain decision_domain NOT NULL DEFAULT 'bilinmiyor'"
    )
    op.execute("ALTER TABLE chunk ADD COLUMN domain decision_domain")


def downgrade() -> None:
    op.execute("ALTER TABLE chunk DROP COLUMN domain")
    op.execute("ALTER TABLE decision DROP COLUMN domain")
    op.execute("DROP TYPE decision_domain")
