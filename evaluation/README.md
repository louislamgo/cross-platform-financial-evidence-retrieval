# Retrieval benchmark

Owner: Lucy Zhou. This evaluates the existing `BM25Retriever` on both an
invented demo and a provisional NVIDIA real-data pilot. The pilot judgments
were drafted by an agent and still need teammate review.

## Run the NVIDIA pilot

Build the three exports using [news instructions](../docs/news.md) and the
project-scoped SEC commands in [README](../README.md). Share the exact JSONL
files with the evaluator; they are ignored by Git. From the repository root:

```sh
financial-evidence-load --strict \
  data/processed/news.jsonl data/processed/sec.jsonl data/processed/earnings_calls.jsonl
python evaluation/scripts/evaluate.py run \
  --manifest evaluation/nvda-q3-pilot-manifest.json \
  --output evaluation/results/nvda-q3-pilot-reproduction
```

The manifest checks SHA-256 hashes for all exports, the 12-query file, and
the 624 draft judgments. See [pilot results](nvda-q3-pilot-report.md). The
pilot is not a final teammate-reviewed benchmark.

## Run the demo now

From the repository root, activate the project environment. If needed, first
create it with `python3 -m venv .venv`.

```sh
source .venv/bin/activate
python -m pip install -e ".[news,dev]"
python evaluation/scripts/evaluate.py run \
  --manifest evaluation/demo_manifest.json \
  --output evaluation/results/demo-run-1
python -m pytest tests/evaluation -q
```

The output directory must be new. For another run, use `demo-run-2`; old results
are never overwritten. Manifest paths are relative to the manifest file, not
the shell's current directory. The manifest fixes the ordered corpus inputs,
query file, judgment file, and cutoffs using SHA-256 fingerprints. A changed
input causes an error; do not silently update hashes to make old results pass.

Each run writes:

| File | Contents |
| --- | --- |
| `per_query.tsv` | Precision@K, nDCG@K, and source coverage@K for each query and cutoff |
| `baseline_per_query.tsv` | The same metrics for each single-source BM25 index |
| `rankings.jsonl` | Exact query, intent, passage IDs, BM25 scores, ranks, and grades |
| `summary.json` | Aggregate scores, counts, coverage, frozen configuration, environment, and code provenance |
| `report.md` | Readable results, metric definitions, and limitations |
| `citation_qa.tsv` | Reproducible sample with three pending source checks per passage and the manifest hash |

Results are ignored by Git. A tracked example is in [demo_report.md](demo_report.md).
For formal handoff, share the actual result directory through the agreed channel
or deliberately include an appropriate report in Git. Share permitted corpus
files separately when they cannot be committed.

## Demo inputs and judgments (AC1)

- Corpus: `data/samples/demo.jsonl`, four invented passages and placeholder URLs.
- Queries: `evaluation/queries/demo.jsonl`, five stable `demo-q...` IDs. Only the
  `query` field is searched; `intent` explains the assessor's interpretation.
- Judgments: `evaluation/judgments/demo.tsv`, all 20 query/passage pairs, including
  explicit zeros. Selection is exhaustive for this tiny corpus, not top-result
  sampling. IDs refer to passages, not whole articles.
- These are assistant-drafted demonstration judgments, **not independently
  reviewed human ground truth**. Lucy and a teammate must review/adapt the rubric
  and annotate real data before making retrieval-quality claims.
- Demo cutoffs are **1, 3, 5 for illustration only**. Formal cutoffs must be agreed
  by the team. There are only four passages, so P@5 cannot reach 1 in this demo.

Use this relevance scale consistently with each query's stated intent:

| Grade | Meaning |
| --- | --- |
| 2 | Direct answer or core supporting evidence |
| 1 | Useful background or partial supporting evidence |
| 0 | Does not help answer the question |

Every TSV row needs `query_id`, `passage_id`, `relevance`, and a nonempty `reason`.
Duplicate pairs, unknown IDs, invalid grades, and queries with no judgments are
errors. Stable query IDs must not be recycled for different questions.

## Metric and unjudged-result policy (AC2)

- **Precision@K:** number of retrieved grades 1 or 2 in the first K ranks divided
  by K. Missing ranks count as nonrelevant; the denominator is never shortened.
- **Source coverage@K:** distinct source types among the first K results divided
  by the number of source types in the combined corpus.
- **Single-source baselines:** index only news, SEC, or earnings materials, then
  run the same queries and compare against the same global judgments and fixed-K
  denominator. The baseline ideal nDCG uses all relevant corpus passages, so
  unavailable source types count as missed evidence.
- **DCG@K:** sum of `(2^grade - 1) / log2(rank + 1)` for ranks 1 through K.
- **nDCG@K:** DCG divided by ideal DCG. The ideal sorts **all judgments for the
  query**, including relevant passages the retriever missed, by descending grade.
  If ideal DCG is zero, nDCG is undefined (`null` in JSON, blank in the TSV), and
  that query is excluded from the nDCG mean. Precision still includes the query.
- Aggregates are macro averages, with each query weighted equally. The output
  records the number of queries contributing to each mean.
- **An unjudged returned passage anywhere in the largest requested K is an
  error.** Add the missing judgment and freeze a new benchmark version. No
  results are written for that failed run.
- Unjudged passages elsewhere in the corpus remain unknown; they are not added
  as zero grades. With partial judgments, the ideal ranking may be incomplete;
  disclose that limitation. Report both judged-pair coverage over the whole
  query/corpus matrix and judged-result coverage at max K. If no results were
  retrieved, the latter ratio is undefined rather than 100%.
- Metrics use the original relevance order, not the chronological display order.

## Move to the combined real corpus

1. Agree on companies, events, date windows, and cutoffs with the team. Obtain
   Zechen's `news.jsonl` and Shreyash's `sec.jsonl` and `earnings_calls.jsonl`.
   Confirm file versions and load order with Yiming. Do not substitute demo data
   for an unavailable real source without clearly identifying the limitation.
2. Validate all inputs together with `financial-evidence-load --strict FILE...`.
   Check each collector's exit status and event counts against the handoff.
   A strict import validates the rows present even if collection stopped early.
   The benchmark rejects duplicate passage IDs and an empty corpus. A real run
   reports any of the three source types missing from the loaded rows, passages
   tagged with placeholder windows, and explicitly synthetic passages. Partial
   runs remain available for pilot work. Review these flags before submission.
3. Write real queries and judgments in the same formats. On small corpora, judge
   every passage for each query. For a larger corpus, document candidate selection
   (e.g. BM25 top 20 plus manual source review), exact pool depth, reviewers, and
   adjudication. At minimum, judge every result in the agreed max K. Do not use
   BM25 scores as relevance labels; partial pooling may miss relevant passages.
4. Freeze the inputs once reviewed. Example below uses **proposed** K=5,10; replace
   them with agreed values. The real files in this example do not exist yet.

```sh
python evaluation/scripts/evaluate.py freeze \
  --corpus data/processed/news.jsonl data/processed/sec.jsonl data/processed/earnings_calls.jsonl \
  --queries evaluation/queries/combined-v1.jsonl \
  --judgments evaluation/judgments/combined-v1.tsv \
  --corpus-version combined-v1 --kind real --cutoffs 5 10 \
  --judgment-selection "REPLACE with actual candidate selection, pool depth, and review procedure" \
  --limitation "REPLACE with actual coverage gaps and judgment limitations" \
  --output evaluation/combined-v1_manifest.json

python evaluation/scripts/evaluate.py run \
  --manifest evaluation/combined-v1_manifest.json \
  --output evaluation/results/combined-v1-run-1
```

Repeat `--limitation` for additional limitations. Freezing does not certify that
the inputs are real or the judgments correct; those declarations require review.
Do not copy the placeholder selection/limitation text into a final benchmark.

Commit the scripts, reviewed queries/judgments where permitted, manifest, and
documentation. Share the same corpus bytes, code revision, and dependency
versions recorded in `summary.json`. If the run reports a dirty working tree,
the commit alone is insufficient: share those changes or commit and rerun.
Code hashes fingerprint the Python package used for scoring. Timestamps and
local environment metadata may differ on repeat runs; scores and rankings
should match for the same inputs, implementation, and dependency versions.

## Citation QA procedure (AC3)

Each run creates `citation_qa.tsv` for manual source and browser checks.
The [blank template](citation_qa_template.tsv) has the same columns. The generated
rows carry the frozen manifest hash, passage ID, exported link and earnings
material kind when supplied. Fill in the actual value from the visible search
card and the expected value from independent evidence. All rows begin as
`pending`.

The script selects the first five passage IDs per available source type (all
if fewer). It adds the first headline-only and excerpt-only news entries by ID
if missing, then does the same for observation-date-only passages. This convenience
sample is deterministic. The report records sample counts per type.

For every sampled passage, check three fields against the original source and
the running app configured with the same files:

1. **Source link:** the displayed citation points to the intended original
   document and the passage agrees with it. Record redirects or access blocks.
2. **Source type:** compare the UI label and the original material. For
   `earnings_call` records also record whether the source is a release, prepared
   remarks, a supplement, or a transcript. Keep any discrepancy visible.
3. **Displayed date:** publication time takes priority; observation time is used
   only as fallback and must be labeled Observed. Compare the original date and
   timezone with the displayed UTC value. For an EDGAR acceptance timestamp use
   the filing's acceptance record. For an Observed date use the collector's
   original observation record. Mark unavailable evidence as `not_verifiable`.
   Unknown dates must remain unavailable;
   date-only inputs become midnight UTC under the current schema.

Use one row per checked field. Status must be `pass`, `mismatch`, or
`not_verifiable`. Each mismatch must name the passage, actual value, expected
value, and evidence location. Keep access blocks as `not_verifiable`, not passes.
Record reviewer and check time. Check headline-only labeling/limitations too.
The demo's placeholder URLs cannot pass original-source QA. Local metadata or
date-rendering checks on the demo do not establish real citation accuracy.

## Final report checklist (AC4)

- Actual per-query and aggregate P@K/nDCG@K and their denominators.
- Corpus version/hashes, file list, passage counts by source, and query count.
- Judgment scale, selection procedure, coverage, and unjudged-result policy.
- Headline-only records and missing sources/events/date windows.
- Documented citation sample, mismatches with expected values, and unresolved checks.
- Commands, code/environment provenance, and access to identical permitted inputs.
- Failure examples and limitations; do not generalize synthetic scores to real data.

The generated report covers retrieval results and provenance. Lucy must add the
actual citation QA findings and dataset-specific interpretation before submission.
