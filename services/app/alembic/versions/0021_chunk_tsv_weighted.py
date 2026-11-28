"""Weighted full-text index of chunks (docs/tasks/24-kb-stage-1.md, 24c).

`chunk.tsv` indexed the body text only. Now `chunk_tsv(ref, title, header, text)` builds:

- A: `ref` and `title` (the künye "5510 m.102", the record's name), plus the same with "m.N"
  written "madde N": the text search config keeps "m.102" as one token, so a question's "5510
  102. madde" would never match the künye otherwise;
- B: `header` (the citation header: for a statute article its heading, for a decision the
  statute articles cited and the keywords; the law number, article label and record ref it
  repeats are harmless, the lexemes are the same);
- D: the body text.

The trigger fires on `INSERT OR UPDATE OF text, header, title, ref`. Existing rows are
recomputed here (embeddings are not touched). The downgrade restores the body-only function and
trigger of 0002 and recomputes.
"""

from alembic import op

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


def upgrade() -> None:
    op.execute(NEW_FUNCTIONS)
    op.execute(NEW_TRIGGER_FUNCTION)
    _trigger("text, header, title, ref")
    op.execute("UPDATE chunk SET tsv = chunk_tsv(ref, title, header, text)")


def downgrade() -> None:
    op.execute(OLD_TRIGGER_FUNCTION)
    _trigger("text")
    op.execute("UPDATE chunk SET tsv = to_tsvector('turkish_unaccent', coalesce(text, ''))")
    op.execute("DROP FUNCTION chunk_tsv(text, text, text, text)")
