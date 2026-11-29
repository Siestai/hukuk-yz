# Retrieval eval (task 14)

`questions.json`: 15 questions from the partners' question bank plus 3 from İbrahim's test loop
(IB-001, IB-001b, IB-002; task 24). `expected` lists the sources the
topic card's "Hüküm haritası" names, restricted to what the search index holds in v1: 4857 and
5510 articles (`ref` as the index writes it: `4857 m.18`) and Yargıtay decisions (chamber, esas,
karar). A genelge section is `{"category": "admin_act", "ref": "2020/8 m.2.5"}`; it is found by
that `ref` or by a section below it (`2020/8 m.2.5.1`), as the rule may sit in a subsection.
6356, 1475, 7036 and regulations are left out until they are indexed (task 14b).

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
