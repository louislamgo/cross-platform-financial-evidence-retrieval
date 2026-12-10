# NVIDIA Q3 FY2027 real-data pilot

**Scope:** NVIDIA (NVDA), Q3 FY2027 earnings, November 16–23, 2026 Eastern.
**Status:** Reproducible pilot; relevance grades are agent-drafted and need
independent teammate review before this can be presented as final evaluation.
The [frozen manifest](nvda-q3-pilot-manifest.json) records the exact SHA-256
fingerprints of all inputs. The JSONL exports are local files ignored by Git and
must be shared separately with the team.

| Source export | Passages | What it contains |
| --- | ---: | --- |
| `data/processed/news.jsonl` | 11 | Eleven attributed TECHi excerpts of 39–85 words each; no headline-only records |
| `data/processed/sec.jsonl` | 5 | November 17 earnings 8-K and November 23 CEO-reinstatement 8-K sections |
| `data/processed/earnings_calls.jsonl` | 41 | 18 release, 17 CFO prepared-remarks, and 6 supplement passages from 8-K exhibits |
| **Total** | **57** | No synthetic passages or placeholder event windows |

All three exports pass `financial-evidence-load --strict` together with zero
malformed rows, duplicate IDs, incomplete citations, or issues. Eleven news
passages come from eleven distinct article URLs. News coverage includes one
selected article on November 16, two on November 17, three on November 18,
two on November 19, two on November 20, and one on November 23.
November 21–22 have no selected article. SEC passages are dated November 17
and 23; earnings exhibits are dated November 17. The November 12 resignation disclosure is outside the agreed window.

## Retrieval results

Thirteen fixed queries use exhaustive draft judgments for all 741 query–passage
pairs. Grades are 2 (direct), 1 (partial), and 0 (irrelevant). The relevant
classes for Precision@K are grades 1 and 2. One query checks whether retrieval
finds the original SEC disclosure of Huang's reinstatement. Unjudged top-K hits
fail the run; there were none. Scores are macro averages across the 13 queries. K is fixed
at 5 and 10, including when a baseline returns fewer than K passages.

| Index | K | Precision@K | nDCG@K | Source coverage@K |
| --- | ---: | ---: | ---: | ---: |
| Combined | 5 | 0.276923 | 0.464531 | 0.538462 |
| Combined | 10 | 0.207692 | 0.541509 | 0.769231 |
| Earnings materials only | 5 | 0.169231 | 0.256925 | 0.333333 |
| Earnings materials only | 10 | 0.123077 | 0.308017 | 0.333333 |
| News only | 5 | 0.123077 | 0.265795 | 0.333333 |
| News only | 10 | 0.076923 | 0.288523 | 0.333333 |
| SEC filing only | 5 | 0.076923 | 0.161666 | 0.333333 |
| SEC filing only | 10 | 0.038462 | 0.161666 | 0.333333 |

Source coverage is the fraction of the corpus's three source types represented
among the first K results. Single-source baselines index only their named type,
using the same queries and global judgments as the combined search. These are
pilot scores on draft labels, not a validated claim that the combined system
outperforms alternatives in general. They also reflect an imbalanced corpus:
41 of 57 passages come from earnings exhibits.

## Citation spot check

The [QA worksheet](nvda-q3-citation-qa.tsv) records **63 passes, zero mismatches,
zero unverifiable checks** across 21 sampled passages (11 news, 5 earnings,
5 SEC) and three fields each: citation URL, displayed source label, and
displayed publication time. The sample is the first five stable IDs per source
plus every excerpt-only passage and any observation-time edge case.
The audit loads each sampled passage through the search HTTP route and compares
its card with live publisher pages or cached original SEC HTML and the SEC filing
index. Publisher metadata and the EDGAR acceptance record are compared at the
minute displayed by the UI. The worksheet records the evidence URL, observed
and expected values, and the automation reviewer. This is a **Codex-assisted
automated spot check**, not independent human citation review or a claim about
all 57 passages. It can be rerun with the command below.
For excerpt cards, the audit also checks that the author, publisher, and a
direct citation link appear in the rendered result.

The UI now names the actual SEC exhibit material as “Earnings release,” “CFO
prepared remarks,” or “Earnings supplement.” The shared export schema still
uses `source_type: earnings_call`; this pilot has no Q&A transcript.

## Reproduce

Install the project, choose a real SEC contact user agent, and run from the
repository root. SEC downloads are cached under `data/raw/sec`; reusing that
cache avoids repeat requests. The article excerpt collector needs live access
to its publisher page. If source pages change, the frozen hashes will reject
different exports rather than silently changing the benchmark.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install ".[news,dev]"
export SEC_EDGAR_USER_AGENT="Your Name your-real-email@example.org"

financial-evidence-news-excerpt --output data/processed/techi_excerpt_raw.jsonl
financial-evidence-news data/processed/techi_excerpt_raw.jsonl \
  data/processed/news.jsonl
financial-evidence-sec --config config/nvda-q3-fy2027.json \
  --output data/processed/sec.jsonl
financial-evidence-earnings --config config/nvda-q3-fy2027.json \
  --output data/processed/earnings_calls.jsonl
financial-evidence-load --strict \
  data/processed/news.jsonl data/processed/sec.jsonl data/processed/earnings_calls.jsonl
python evaluation/scripts/evaluate.py run \
  --manifest evaluation/nvda-q3-pilot-manifest.json \
  --output evaluation/results/nvda-q3-pilot-reproduction
python evaluation/scripts/audit_nvda_pilot.py \
  --template evaluation/results/nvda-q3-pilot-reproduction/citation_qa.tsv \
  --output evaluation/results/nvda-q3-pilot-reproduction/audited_qa.tsv \
  --manifest evaluation/nvda-q3-pilot-manifest.json --sec-cache data/raw/sec
export FINANCIAL_EVIDENCE_FILES="data/processed/news.jsonl:data/processed/sec.jsonl:data/processed/earnings_calls.jsonl"
financial-evidence-web
```

Open `http://127.0.0.1:8000/` and try “Nvidia shares fell 2.9 November 18” or
“NVIDIA fourth quarter fiscal 2027 revenue outlook $130 billion.” In a local
five-result smoke test, the first query ranked the attributed news excerpt
first; the second ranked the SEC-filed earnings release first. Chronological
display kept the same five hits and their original BM25 rank labels. A third
query, “When and how was Jensen Huang reinstated as NVIDIA CEO in November
2026?”, returned the original November 23 8-K at rank 2. The search
works without an LLM key; a configured key or local Codex
CLI enables the optional grounded summary. On Windows, use the platform path
separator in `FINANCIAL_EVIDENCE_FILES`.

## Remaining gaps

- All eleven searchable news passages are short quotations under TECHi’s
  [100-word attributed-use policy](https://www.techi.com/faqs/), not full
  articles. The seven earlier headline-only candidates remain in the raw discovery
  file only. Publisher diversity is limited, and the set misses November 21–22.
- The [NVIDIA-hosted Q&A transcript](https://s201.q4cdn.com/141608511/files/content_files/NVDA-3Q27-Earnings-Transcript.pdf)
  states that reproduction or transcription requires prior consent, and its
  Bloomberg copyright notice prohibits redistribution. It was not imported.
  The current earnings export consists of SEC-filed exhibits. A TECHi article
  covering the call is indexed as secondary news, not as Q&A transcript text.
- A teammate should independently review the 741 labels, adjudicate disputed
  passages, rerun the manifest under a new version, and manually review the
  citation sample. The present QA cannot establish full-corpus citation accuracy.
- The scoped config reflects the selected working event. Team agreement on
  cutoffs and final shared bytes should be recorded before submission.
