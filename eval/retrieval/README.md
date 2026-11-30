# Retrieval eval (task 14)

`questions.json`: 15 questions from the partners' question bank plus 3 from İbrahim's test loop
(IB-001, IB-001b, IB-002; task 24), marked `"set": "t14"`, then the questions of task 26a, marked
`"set": "t26"` (see "Task 26a questions" below). The old 18 stay first and unchanged, so a
measurement of the old set slices them by position or by `set`; the eval ignores the key. `expected` lists the sources the
topic card's "Hüküm haritası" names, restricted to what the search index holds in v1: 4857 and
5510 articles (`ref` as the index writes it: `4857 m.18`) and Yargıtay decisions (chamber, esas,
karar). A genelge section is `{"category": "admin_act", "ref": "2020/8 m.2.5"}`; it is found by
that `ref` or by a section below it (`2020/8 m.2.5.1`), as the rule may sit in a subsection.
6356, 1475, 7036 and regulations were left out of the t14 set until they were indexed (task 14b);
the t26 set expects 1475 m.14, which the KB manifest lists as readable.

- IB-001 expects 5510 m.28 and the genelge section `2018/38 m.K2-B3-2.1.3` (the spec's list), and
  also 5510 m.38 (an addition: the eval case's answer rests on it, as the period starts at the
  first insurance date, not at the move to 4/c).
- IB-001b is the same topic asked plainly ("Yaşlılık aylığı hak kazanma koşulları nelerdir?"),
  without facts, so a weak IB-001 score can be told apart from a weak topic match.

    python -m app.eval.retrieval [--file eval/retrieval/questions.json] [--limit 20]
        [--as-of YYYY-MM-DD] [--per-category] [--category statute|admin_act|decision] [--json PATH]

Needs `DATABASE_URL`, an index built by `python -m app.loaders.chunks` and `OPENAI_API_KEY` (the
query is embedded). Run it against the live index, with the live `KB_TEST_SOURCE_BANDS` setting.

The first lines are the old report (task 14): recall@5 and recall@10 per question averaged over the
questions, then the misses at 10. These lines are over the raw, uncollapsed results, so they are not
comparable with the collapsed metrics below nor with older recall@5/10 reports. Below it comes the report of task 25a:

- `--as-of` (default today) is the day the law is read on: the search returns the statute version
  in force then, as the agent's search does. (Before 25a the eval had no date and old versions of an
  article crowded the list.)
- **One hit per künye:** the best chunk of an article, section or decision counts once; later
  chunks and versions of the same `ref` are dropped before recall and MRR are computed.
- R@5, R@10, R@20 and MRR (1 / rank of the first expected source), overall and per source type
  (expected sources of that type, found in the one mixed list). `--limit` is the number of results
  per search, so it must be at least 20 for R@20.
- **Top-10 category share:** the share of statute, admin_act and decision in the first 10 künye of
  all questions (one list).
- **Unreadable expectations:** an expected source the search cannot return on the as-of day, listed
  with the reason: `missing` (the index holds no chunk of it) or `not_readable` (it is indexed but
  not in an approved or readable band of `KB_TEST_SOURCE_BANDS`, or no version is in force then).
  They put a ceiling on every recall number.
- `--per-category` also searches each source type on its own (`categories=[type]`, one call per
  type and question) and reports **in-type** metrics over the readable expected sources of that type
  only: the number to compare with the per-type search of task 25b. `--category CAT` runs only that
  type (questions without an expected source of it are left out).
- `--json PATH` writes the whole result (metrics, share, unreadable list) for `eval/results/`.

Only the number of results per search and the scoring changed in 25a; the search itself is not
touched, so the figures before and after task 25b are comparable.

## Task 26a questions (`"set": "t26"`)

16 questions after the old 18, for the baseline of task 26 (KB `analiz/2026-11-30-ibrahim-sorulari-dogrulama.md`):

- `T26-IB-001` ... `T26-IB-007`: the six questions of the 30.11 check as asked (the eval cases
  IB-001 ... IB-006) and the counter case IB-007. `T26-IB-001` is İbrahim's sentence itself (the
  older `IB-001` entry is a cleaned paraphrase) and expects, next to 5510 m.28 and m.38, the sources
  that decide which insurance status applies: `5510 Geçici 2`, `2018/38 m.K3-2` and
  `2018/38 m.K3-2.3`. `T26-IB-002` repeats the old `IB-002` question so the t26 slice has all six.
- `T26-P01` ... `T26-P09`: other wordings, in a layman's words ("ihbar parası", "emeklilik",
  "işten çıkarılan", "memur"), of the same topics.
- 1475 m.14 is expected now: the manifest lists it in the medium band.

Every expectation of the t26 set is a statute article or genelge section that `eval/kb_manifest.json`
lists in a readable band (approved, high, medium); `services/app/tests/test_eval_retrieval.py`
checks it. Statute künye are written as the index writes them: `5510 Geçici 2`, not `5510 m.Geçici 2`.

## KB manifest (`eval/kb_manifest.json`)

A snapshot of the live knowledge base: every current statute article and genelge section
(`valid_to` is null) by künye, as the index writes it (`4857 m.17`, `5510 Geçici 2`,
`2018/38 m.K3-2`, `2020/8 m.2.5`), with its band: `approved` (a reviewer approved the article),
`high`, `medium` or `low`. `readable_bands` lists the bands the agent reads; a `low` text is not
read. It holds künye and bands only, no text and no personal data.

- Snapshot: 2026-11-30 (`generated`), 462 statute articles and 862 genelge sections.
- Themis regenerates it from the live KB with the read-only commands below and replaces the file
  whole. Review the diff before committing: a band that changed is a finding.

### Refreshing the manifest

The bands come from the search index (`chunk`), as the search reads it: a chunk of an approved
article (`parent_kind = 'statute_article'`) is `approved`; a chunk of a record not approved yet
(`parent_kind = 'extraction'`) carries its extraction's `confidence.band`. Only current versions
(`valid_to IS NULL`) of indexed sources (`analyzed`, `approved`, `published`) count. Both steps only
read: the query runs in a read-only session and writes a CSV on the client.

1. SQL, in the app's database (`$DATABASE_URL` in libpq form, e.g. in the app container):

   ```sh
   PGOPTIONS='-c default_transaction_read_only=on' psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -c "\copy (
     SELECT c.category::text AS category, c.ref,
            CASE WHEN c.parent_kind = 'extraction' THEN e.confidence ->> 'band'
                 ELSE 'approved' END AS band
     FROM chunk c
     JOIN source s ON s.id = c.source_id
     LEFT JOIN extraction e ON c.parent_kind = 'extraction' AND e.id = c.parent_id
     WHERE c.category IN ('statute', 'admin_act') AND c.ref IS NOT NULL
       AND c.valid_to IS NULL AND s.status::text IN ('analyzed', 'approved', 'published')
     GROUP BY 1, 2, 3 ORDER BY 1, 2
   ) TO 'kb_manifest.csv' WITH (FORMAT csv, HEADER)"
   ```

2. Python, next to the CSV: one band per künye (the best, if the index still holds chunks of an
   older extraction), keys sorted, the format of the file in the repo.

   ```sh
   python3 -I - <<'PY'
   import csv, datetime, json, pathlib
   RANK = {"approved": 0, "high": 1, "medium": 2, "low": 3}
   best = {"statute": {}, "admin_act": {}}
   for row in csv.DictReader(open("kb_manifest.csv", encoding="utf-8")):
       seen = best[row["category"]].get(row["ref"])
       if row["band"] in RANK and (seen is None or RANK[row["band"]] < RANK[seen]):
           best[row["category"]][row["ref"]] = row["band"]
   manifest = {
       "generated": datetime.date.today().isoformat(),
       "source": "live KB, current versions (valid_to is null); "
       "band 'approved' = reviewer-approved article",
       "readable_bands": ["approved", "high", "medium"],
       **{c: dict(sorted(refs.items())) for c, refs in best.items()},
   }
   text = json.dumps(manifest, ensure_ascii=False, indent=0)
   pathlib.Path("kb_manifest.json").write_text(text, "utf-8")
   PY
   ```

3. Copy `kb_manifest.json` over `eval/kb_manifest.json` and run the audit:
   `uv run pytest -q services/agent/tests/test_topics.py services/app/tests/test_eval_retrieval.py`.

The 2026-11-30 snapshot was made before these commands were written down; the first refresh with
them should be compared with it künye by künye before it replaces it.
- Used offline by the template audit (`services/agent/tests/test_topics.py`: every `must_read` and
  question `basis` is readable or listed under the template's `not_read`), by the eval cases
  (`expected.must_read` must be readable) and by the t26 retrieval questions above. A new snapshot
  can turn these tests red where a band changed: that is a finding, not a test to loosen.
