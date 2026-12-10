# CS 410 presentation outline

**Presenter** Yi Ming Lin

## Current NVIDIA pilot demo

The older invented-corpus examples below are retained as development history.
For the real-data presentation, first generate the three exports with the
[NVIDIA pilot commands](../evaluation/nvda-q3-pilot-report.md#reproduce), then:

1. Run `financial-evidence-load --strict data/processed/news.jsonl data/processed/sec.jsonl data/processed/earnings_calls.jsonl`; expect 57 records and zero issues.
2. Set `FINANCIAL_EVIDENCE_FILES` to the three export paths and start `financial-evidence-web`.
3. Search for `Nvidia shares fell 2.9 November 18`, `NVIDIA fourth quarter fiscal 2027 revenue outlook $130 billion`, and `When and how was Jensen Huang reinstated as NVIDIA CEO in November 2026?`. The observed top hits for the first two are the attributed TECHi excerpt and the SEC-filed earnings release. The third query shows news first and the original November 23 SEC filing at rank 2.
4. Show the ranked passages, source URLs and dates. Switch to chronological order and point out that the original BM25 ranks remain attached to the cards.
5. Show the [pilot results](../evaluation/nvda-q3-pilot-report.md): 13 queries, 741 draft judgments, combined P@5 0.276923 versus three single-source baselines, and the citation spot-check results.
6. State the limits plainly: all eleven news records are permitted short excerpts from one publisher, and the earnings materials are SEC exhibits rather than a Q&A transcript. Relevance grades and citation checks need teammate review before final claims. The [NVIDIA-hosted Q&A PDF](https://s201.q4cdn.com/141608511/files/content_files/NVDA-3Q27-Earnings-Transcript.pdf) is an external reading link, not indexed text.

## Slide 1 · Scope and problem

- Financial evidence about one event can appear in filings, earnings calls,
  and news. Users need to see the passage, where it came from, and when it
  was published or observed.
- My contribution covers the shared schema, JSONL ingestion, BM25 search,
  the FastAPI evidence interface, and integration verification.

## Slide 2 · Retrieval pipeline

- Show the flow from team JSONL files through validation and deduplication,
  the in-memory BM25 index, and citation cards.
- Explain that the index searches passage and descriptive text. Date
  ordering applies to the top matches already selected by BM25.
- Show a complete citation record and explain how a minimal record remains
  searchable with missing citation fields marked unavailable.

## Slide 3 · Live demo

1. Run `financial-evidence-load --strict` and show the four loaded records
   and zero import issues.
2. Run `financial-evidence-web` and search for `lowered revenue guidance`.
   Keep the maximum at 10.
3. Change the order to **Chronological (oldest first)**. Point out that the
   BM25 ranks stay attached to the cards. Show the source type and timestamp
   labels, including the observation date on the news result.
4. Mention that the passages are invented and their Example.com links are
   placeholders.

| BM25 rank | Displayed score | Passage | UTC time |
| --- | --- | --- | --- |
| 1 | 0.575 | Shares fall following revised outlook | Aug 6, 2026 at 12:00 (observed) |
| 2 | 0.574 | Q2 earnings call | Aug 5, 2026 at 16:30 (published) |
| 3 | 0.287 | Q2 filing exhibit | Aug 5, 2026 at 16:00 (published) |

The live smoke test returned HTTP 200 and the chronological display showed
the ranks in order 3, 2, 1. Scores above are rounded as displayed in the app.

## Slide 4 · Verification and handoff

- 33 automated tests passed. The live health endpoint reported four documents
  and zero import issues. These checks establish functionality on the
  invented corpus.
- Zechen's news export and Shreyash's filing and earnings exports supply
  the real passages. The filing handoff is in
  [sec-and-transcripts.md](sec-and-transcripts.md). Lucy's benchmark and QA
  will measure relevance and check citation accuracy on those exports.
- The baseline uses lexical matching and rebuilds its in-memory index on
  startup. See the [verification record](development.md#verification-2026-11-27)
  for the tested environment.

## Mixed-source demo update

The December 7 follow-up loaded one invented passage per source from three
separate JSONL files, including news processed by Zechen's CLI. The live
search for `lowered revenue guidance` showed three citations and kept the
original ranks in chronology (filing at rank 2, call at rank 1, news at rank
3). The full suite passed 42 tests. Use the
[mixed-source verification](development.md#mixed-source-verification)
to reproduce the handoff for the recording.
