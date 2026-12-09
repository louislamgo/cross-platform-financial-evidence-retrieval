# BM25 evaluation: demo-v1

Benchmark kind: **synthetic**. Generated: 2026-12-06T22:15:04.173657+00:00.

Passages: 4; queries: 5; judged pairs: 20/20.
Source counts: `{"company_announcement": 1, "earnings_call": 1, "news": 1, "sec_filing": 1}`.
Synthetic passages: 4; headline-only passages: 0.
Returned results judged at max K: 15/15 (ratio: 1.0).

| K | Mean Precision@K | Mean nDCG@K | Queries with defined nDCG |
| --- | --- | --- | --- |
| 1 | 1.000000 | 1.000000 | 5 |
| 3 | 0.733333 | 0.941873 | 5 |
| 5 | 0.440000 | 0.941873 | 5 |

Precision counts grades 1 and 2 as relevant and always divides by K. nDCG uses gain 2^grade - 1 and log2(rank + 1) discount; its ideal ranking uses all judged passages for that query. Undefined nDCG is excluded from its mean.

Unjudged returned results cause an error. Other unjudged passages remain unknown; partial judgments can miss relevant evidence and change the ideal ranking.

Judgment selection: Exhaustive: all four passages judged for each of five queries. Assistant-drafted demonstration labels; independent teammate review pending.

## Limitations and pending citation QA

- Four invented passages from one fictional company; no real-source retrieval-quality claim.
- Queries and relevance grades are illustrative and have not been independently reviewed.
- K=1,3,5 are demonstration cutoffs, not agreed formal cutoffs; K=5 exceeds corpus size.
- Example.com URLs are placeholders; external citation QA remains pending.
- Citation QA is a separate manual task; this run does not verify source pages or browser-rendered dates. See the citation QA template and evaluation README.

## Reproduction

Use the frozen manifest and inputs identified by SHA-256 in summary.json. Run the command in evaluation/README.md with a new output directory. summary.json records Python, package versions, the Git commit, dirty status, and package source hashes. A dirty checkout requires sharing those code changes too.

Per-query metrics: per_query.tsv. Ranked passages and grades: rankings.jsonl.

## Recorded demo verification

This is a saved snapshot of `evaluation/results/demo-run-1/report.md`. The raw
local run also contains `summary.json`, `per_query.tsv`, and `rankings.jsonl`.
Recreate those artifacts with the commands in [README.md](README.md).

- Python: 3.14.6; BM25S: 0.3.17.
- Manifest SHA-256: `71fb826a106ce45025bea82a307ed4e6851cb3739f607014bc586d6322e98201`.
- Base Git commit: `25c0696202a6a725b5fd19cb65f83cad84dfb63c`.
- Working tree was dirty: the new evaluation code was not committed at run time.
  Use the accompanying implementation, not that base commit alone.
- `python -m pytest -q`: 55 passed, including 14 benchmark tests. One existing
  optional PySocks dependency warning occurred during the news HTML test.
- `ruff check .`: passed; `ruff format --check .`: all 34 files formatted.

## Observed failure examples

- `demo-q002`: the news passage (grade 1) appears before the filing (grade 2),
  giving nDCG@3 of 0.951443 despite Precision@3 of 1.
- `demo-q003` and `demo-q005`: the filing is judged partially relevant but is
  absent from the results; it uses shipment/outlook wording instead of the
  query's order/cancellation/stock wording. Each has nDCG@3 of 0.878962.
- `demo-q004`: the correct product announcement ranks first, but the company
  word "harbor" also matches unrelated passages. Precision@3 is 1/3.

These examples depend on draft labels that still need Lucy's review. A high
demo score is not evidence of performance on the real combined corpus. Citation
QA against real sources and agreement on the final cutoffs are still pending.
