"""Weighted full-text index of chunks (docs/tasks/24-kb-stage-1.md, 24c).

`chunk.tsv` indexed the body text only. Now `chunk_tsv(ref, title, header, text)` builds:

- A: `ref` and `title` (the künye "5510 m.102", the record's name), plus the same with "m.N"
  written "madde N": the text search config keeps "m.102" as one token, so a question's "5510
  102. madde" would never match the künye otherwise;
- B: `header` (the citation header: for a statute article its heading, for a decision the
  statute articles cited and the keywords). The spec asks A for the header too; B is kept
  because for a statute the header repeats the ref and the title, so A would count them twice
  (docs/decisions.md, 2026-11-29);
- D: the body text.

The trigger fires on `INSERT OR UPDATE OF text, header, title, ref`. Existing rows are
recomputed here (embeddings are not touched). The downgrade restores the body-only function and
trigger of 0002 and recomputes.

Runtime on a live table: the recompute rewrites every row. `tsv` is GIN-indexed, so the new row
versions cannot be HOT and each one also gets an entry in the HNSW index; one transaction over
~47k rows would hold all that bloat at once. So it runs in id batches of `BATCH` rows, each
committed on its own (`autocommit_block`), and vacuum can reclaim the dead versions as it goes.
Measured on a synthetic table (47,000 rows with 1024-dimension embeddings and the HNSW index,
~20 hashed words of body text each, local Postgres, no other load): `alembic upgrade head`
took 90 s and the downgrade 74 s, 10 batches each (2026-11-29). The live host is shared, so
expect a few minutes. Run it in a quiet period anyway: the writes of the loaders wait on the row
locks of the batch being updated, one batch at a time.
"""

from sqlalchemy import text

from alembic import op

BATCH = 5000

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None

NEW_FUNCTIONS = r"""
CREATE FUNCTION chunk_tsv(ref text, title text, header text, body text) RETURNS tsvector
LANGUAGE sql IMMUTABLE AS $$
    SELECT setweight(
               to_tsvector(
                   'turkish_unaccent',
                   k || ' ' || regexp_replace(k, '\m[mM]\.(\d)', 'madde \1', 'g')
               ),
               'A'
           )
           || setweight(to_tsvector('turkish_unaccent', coalesce(header, '')), 'B')
           || setweight(to_tsvector('turkish_unaccent', coalesce(body, '')), 'D')
    FROM (SELECT coalesce(ref, '') || ' ' || coalesce(title, '') AS k) AS x
$$
"""

NEW_TRIGGER_FUNCTION = """
CREATE OR REPLACE FUNCTION chunk_tsv_refresh() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.tsv := chunk_tsv(NEW.ref, NEW.title, NEW.header, NEW.text);
    RETURN NEW;
END
$$
"""

OLD_TRIGGER_FUNCTION = """
CREATE OR REPLACE FUNCTION chunk_tsv_refresh() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.tsv := to_tsvector('turkish_unaccent', coalesce(NEW.text, ''));
    RETURN NEW;
END
$$
"""


def _trigger(columns: str) -> None:
    op.execute("DROP TRIGGER chunk_tsv_refresh ON chunk")
    op.execute(
        f"CREATE TRIGGER chunk_tsv_refresh BEFORE INSERT OR UPDATE OF {columns} ON chunk "
        "FOR EACH ROW EXECUTE FUNCTION chunk_tsv_refresh()"
    )


def _recompute(expression: str) -> None:
    """`UPDATE chunk SET tsv = <expression>` in batches of `BATCH` ids, one transaction each. The
    update names only `tsv`, so the refresh trigger (on text, header, title, ref) does not fire."""
    after = "(CAST(:last AS uuid) IS NULL OR id > :last)"
    with op.get_context().autocommit_block():
        connection = op.get_bind()
        last = None
        while True:
            # The id that closes the next batch (uuid has no max(); None: fewer rows are left).
            upper = connection.execute(
                text(f"SELECT id FROM chunk WHERE {after} ORDER BY id OFFSET :skip LIMIT 1"),
                {"last": last, "skip": BATCH - 1},
            ).scalar()
            bound = "AND id <= :upper" if upper is not None else ""
            connection.execute(
                text(f"UPDATE chunk SET tsv = {expression} WHERE {after} {bound}"),
                {"last": last, "upper": upper} if upper is not None else {"last": last},
            )
            if upper is None:
                return
            last = upper


def upgrade() -> None:
    op.execute(NEW_FUNCTIONS)
    op.execute(NEW_TRIGGER_FUNCTION)
    _trigger("text, header, title, ref")
    _recompute("chunk_tsv(ref, title, header, text)")


def downgrade() -> None:
    op.execute(OLD_TRIGGER_FUNCTION)
    _trigger("text")
    _recompute("to_tsvector('turkish_unaccent', coalesce(text, ''))")
    op.execute("DROP FUNCTION chunk_tsv(text, text, text, text)")
