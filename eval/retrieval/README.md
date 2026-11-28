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

    python -m app.eval.retrieval [--file eval/retrieval/questions.json] [--limit 10]

Needs `DATABASE_URL`, an index built by `python -m app.loaders.chunks` and `OPENAI_API_KEY` (the
query is embedded). It prints recall@5 and recall@10: per question the share of the expected
sources found among the first 5 / 10 results, averaged over the questions; the misses are listed.
Run it against the live index, with the live `KB_TEST_SOURCE_BANDS` setting.
