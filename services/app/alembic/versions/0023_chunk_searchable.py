"""chunk: review facts on the chunk and a partial HNSW index the search can use (task 27a)

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-01

Hand-written (docs/tasks/27-legislation-stage-2.md, 27a; analysis 2026-11-29, PR-F). The search
read only approved records and records waiting for review in a test band, decided by three
sub-queries per search (newest decision extraction; newest statute extraction neither live nor
rejected; readable genelge section). The planner cannot use the HNSW index under them, so the
vector step was an exact scan of every chunk. Their result is now stored on the chunk:

- enum `confidence_band` (`high`, `medium`, `low`) and `chunk.band`: the band of the extraction
  when it is one that waits for review (in any band), else null (and null for an approved
  parent). Backfilled here with the same logic in SQL (`app.searchable` is the reference; the
  app keeps it current on every write path, `python -m app.loaders.chunks --check-searchable`
  compares);
- `chunk.searchable`, generated: `parent_kind IN ('decision', 'statute_article') OR band IS NOT
  NULL`;
- `ix_chunk_embedding` (HNSW over the whole table, unused under the old filter) is replaced by
  `ix_chunk_embedding_searchable`, the same HNSW (`m = 16`, `ef_construction = 64`) on
  `WHERE searchable AND embedding IS NOT NULL`; the vector query repeats that predicate.

Locks and time (live: ~48k chunks, vector(1024)). Alembic runs the upgrade in one transaction,
so the ACCESS EXCLUSIVE lock the table rewrite takes (the stored generated column) is held until
the commit, through the index build: `/kb/search` and every chunk write wait for the whole
upgrade. Measured on a local copy (48k chunks, random clustered vectors, PostgreSQL 16 +
pgvector 0.8.5, 2 cores): backfill 2.8 s, rewrite 4.0 s, serial HNSW build 47 s with the default
`maintenance_work_mem` (64 MB; pgvector notes the graph no longer fits), about 60 s in all;
about 26 s in all with 256 MB (`ALTER DATABASE ... SET maintenance_work_mem = '256MB'` before,
`RESET` after). The new index is ~360 MB. The build is serial on purpose (`_build_hnsw`). Run it
in a quiet moment, with no loader or embedding job writing. The downgrade drops the columns and
the type and rebuilds the full-table index (same build time).
"""

from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None

BANDS = ("high", "medium", "low")

# The extractions that wait for review in any band, as `app.searchable._waiting(ALL_BANDS)`
# computes them on 2026-12-01 (a frozen copy: a migration does not import the app).
WAITING = """
SELECT e.id, e.confidence ->> 'band' AS band FROM extraction e
WHERE e.confidence ->> 'band' IN ('high', 'medium', 'low') AND (
  e.id IN (  -- the newest decision extraction of its source
    SELECT DISTINCT ON (x.source_id) x.id
    FROM extraction x
    JOIN ingest_file f ON f.id = x.file_id
    JOIN ingest_job j ON j.id = f.job_id
    JOIN source s ON s.id = x.source_id
    WHERE x.parser_name = 'decisions' AND s.category = 'decision'
    ORDER BY x.source_id, x.extracted_at DESC, x.id
  )
  OR e.id IN (  -- the newest extraction of a statute article, neither live nor rejected
    SELECT n.id FROM (
      SELECT DISTINCT ON (x.fields ->> 'statute_number', x.fields ->> 'article_no') x.id
      FROM extraction x
      WHERE x.parser_name = 'statutes'
      ORDER BY x.fields ->> 'statute_number', x.fields ->> 'article_no', x.extracted_at DESC, x.id
    ) n
    WHERE NOT EXISTS (
      SELECT 1 FROM statute_article_version v
      WHERE v.extraction_id = n.id AND v.superseded_at IS NULL
    )
    AND NOT EXISTS (SELECT 1 FROM review r WHERE r.extraction_id = n.id AND r.decision = 'reject')
  )
  OR (  -- a genelge section of the newest load, its newest extraction, not low, not rejected
    e.id IN (
      SELECT DISTINCT ON (x.fields ->> 'act_ref', x.fields ->> 'section_no') x.id
      FROM extraction x
      JOIN (
        SELECT DISTINCT ON (y.fields ->> 'act_ref')
          y.fields ->> 'act_ref' AS ref, y.fields ->> 'file_sha256' AS sha, y.parser_version
        FROM extraction y
        WHERE y.parser_name = 'admin_acts'
        ORDER BY y.fields ->> 'act_ref', y.extracted_at DESC, y.id
      ) load ON load.ref = x.fields ->> 'act_ref' AND load.sha = x.fields ->> 'file_sha256'
        AND load.parser_version = x.parser_version
      WHERE x.parser_name = 'admin_acts'
      ORDER BY x.fields ->> 'act_ref', x.fields ->> 'section_no', x.extracted_at DESC, x.id
    )
    AND e.confidence ->> 'band' <> 'low'
    AND NOT EXISTS (SELECT 1 FROM review r WHERE r.extraction_id = e.id AND r.decision = 'reject')
  )
)
"""

SEARCHABLE = "parent_kind IN ('decision', 'statute_article') OR band IS NOT NULL"
INDEX_WHERE = "searchable AND embedding IS NOT NULL"


def _build_hnsw(name: str, where: str) -> None:
    # Serial: a parallel HNSW build puts the graph in a shared memory segment as large as
    # `maintenance_work_mem`, more than a container's default /dev/shm (64 MB) holds ("could not
    # resize shared memory segment"). Alembic cannot express the operator class: raw SQL (0014).
    op.execute("SET LOCAL max_parallel_maintenance_workers = 0")
    op.execute(
        f"CREATE INDEX {name} ON chunk USING hnsw (embedding vector_cosine_ops) "
        f"WITH (m = 16, ef_construction = 64) {where}"
    )
    op.execute("RESET max_parallel_maintenance_workers")


def upgrade() -> None:
    # First: the table rewrite below would rebuild it for nothing.
    op.execute("DROP INDEX ix_chunk_embedding")
    labels = ", ".join(f"'{b}'" for b in BANDS)
    op.execute(f"CREATE TYPE confidence_band AS ENUM ({labels})")
    op.execute("ALTER TABLE chunk ADD COLUMN band confidence_band")
    op.execute(
        f"UPDATE chunk c SET band = w.band::confidence_band FROM ({WAITING}) w "
        "WHERE c.parent_kind = 'extraction' AND c.parent_id = w.id"
    )
    # One table rewrite, after the backfill.
    op.execute(
        f"ALTER TABLE chunk ADD COLUMN searchable boolean GENERATED ALWAYS AS ({SEARCHABLE}) STORED"
    )
    _build_hnsw("ix_chunk_embedding_searchable", f"WHERE {INDEX_WHERE}")


def downgrade() -> None:
    op.execute("DROP INDEX ix_chunk_embedding_searchable")
    op.execute("ALTER TABLE chunk DROP COLUMN searchable")
    op.execute("ALTER TABLE chunk DROP COLUMN band")
    op.execute("DROP TYPE confidence_band")
    _build_hnsw("ix_chunk_embedding", "")
