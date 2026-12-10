# Financial-news handoff

**Owner** Zechen Duan

- [x] Implement GDELT headline/link discovery and raw JSONL export.
- [x] Clean supplied article body or HTML, split it into passages, and export
      schema-valid `news` records with stable IDs, canonical links, and separate
      publication and observation times.
- [x] Include a synthetic fixture and preprocessing tests for the handoff.
- [x] Add eleven publisher-permitted, attributed excerpts to the searchable NVIDIA pilot.
- [x] Keep the seven earlier headline-only candidates as discovery metadata outside the searchable export.

Use `src/financial_evidence/collectors/news/` and coordinate shared
preprocessing changes under `src/financial_evidence/preprocessing/`.
Follow the [document schema](document-schema.md) and the
[handoff checks](development.md#working-with-team-exports).

## Run the news pipeline

Install the optional HTML extractor with `python -m pip install ".[news,dev]"`.
The preprocessor also accepts plain `body` text without HTML extraction.

```sh
financial-evidence-news data/samples/news_raw.jsonl data/processed/news.jsonl
financial-evidence-load --strict data/processed/news.jsonl
```

The raw input is UTF-8 JSONL. Each row needs `company`, `title`, an HTTP(S)
`source_url` (or `url`), and either permitted `body` text or `html`. Optional
fields are `ticker`, `event`, `company_aliases`, `published_at`, and
`observed_at`. If `html` is
supplied, Trafilatura extracts the main text and a possible publication date.
The output puts article text into passages of at most 160 words by default,
with `source_type: news`, stable `news:<URL hash>:<passage number>` IDs, and
the original citation URL. `--max-words` changes passage size.

For current news discovery, GDELT returns links and titles but **not article
bodies**. A saved response can be processed offline with `--response-file`.
For the [proposed NVIDIA event](corpus-scope.md), use the exact Eastern-time
window below. The event label is stored in the output; `--search-term` controls
the broader GDELT query.

```sh
financial-evidence-news-collect --company NVIDIA --ticker NVDA \
  --event 'Q3 FY2027 earnings' --search-term earnings \
  --start-date 2026-11-16 --end-date 2026-11-23 --limit 250 \
  --output data/processed/nvda_q3fy27_raw.jsonl
financial-evidence-news data/processed/nvda_q3fy27_raw.jsonl \
  data/processed/nvda_q3fy27_headlines.jsonl \
  --allow-headlines
financial-evidence-load --strict data/processed/nvda_q3fy27_headlines.jsonl
```

The second command indexes headlines only when they mention the company name,
ticker, or a configured `--alias`; those records are marked
`metadata.headline_only: true`. Unrelated headlines are counted and skipped.
This headline export is a partial handoff, not a substitute for permitted
full-text passages.
For full evidence passages, add permitted body
text or HTML to the raw rows and rerun without `--allow-headlines`. GDELT's
`seendate` becomes `observed_at`; it is never presented as `published_at`.
The GDELT DOC API has a rolling search window of about three months and may
return HTTP 429. Respect publisher terms before storing or sharing article
bodies. The sample above is invented and has no real coverage claims.

## NVIDIA Q3 FY2027 news handoff

The proposed shared event is NVIDIA Q3 FY2027 earnings, with the inclusive
November 16–23, 2026 Eastern-time window. The checked-in
`data/samples/nvda_q3fy27_news_headlines_raw.jsonl` contains seven selected
articles' titles, canonical URLs, and publisher timestamps. The Newsweek row
also retains a separate GDELT observation time. The file contains no article
body text; every exported record must be treated as headline-only.

```sh
financial-evidence-news data/samples/nvda_q3fy27_news_headlines_raw.jsonl \
  data/processed/nvda_q3fy27_headlines_history.jsonl --allow-headlines
financial-evidence-load --strict data/processed/nvda_q3fy27_headlines_history.jsonl
```

The historical headline export is ignored by Git. On December 8,
2026, this command produced 7 records from 7 distinct URLs, each with a stable
ID, `source_type: news`, `published_at`, and `metadata.headline_only: true`.
One record also has `observed_at`. Strict loading reported 7 records, 0
duplicates, 0 incomplete citations, and 0 issues. All 7 citation URLs returned
HTTP 200 to a HEAD request at handoff time. The export is suitable for
integration testing; it is not a full-text news corpus.

| Eastern publication date | Selected articles | Publisher |
| --- | ---: | --- |
| November 16 | 1 | Kitco / Reuters |
| November 17 | 1 | Newsquawk |
| November 18 | 1 | The Motley Fool |
| November 19 | 2 | The Motley Fool, Newsweek |
| November 20 | 1 | The Motley Fool |
| November 21–22 | 0 | No verified article selected yet |
| November 23 | 1 | The Motley Fool |

The 16th supplies pre-earnings context, the 17th an earnings preview, the
18th–20th the price reaction, and the 23rd the subsequent rebound. Publication
times were checked on publisher pages; the Kitco timestamp came from its
`article:published_time` metadata. The Newsweek timestamp came from its
`datePublished` page metadata. Publisher links are in the raw JSONL, so the
handoff can be reproduced without copying article bodies.

The seven titles above remain **discovery metadata only**. The current searchable
pilot instead contains eleven TECHi articles from November 16–20 and 23. Each
record stores one attributed 39–85-word excerpt under the publisher's
[up-to-100-word quotation policy](https://www.techi.com/faqs/), a canonical
citation URL, publisher time, author, and `metadata.excerpt_only: true`.
No searchable news record is headline-only. The November 17 article on the
board and growth forecast is **secondary coverage of the call**, not a Q&A
transcript. This is short-excerpt coverage from a single publisher, not a
full-article or multi-publisher news corpus. November 21–22 remain uncovered.

```sh
financial-evidence-news-excerpt --output data/processed/techi_excerpt_raw.jsonl
financial-evidence-news data/processed/techi_excerpt_raw.jsonl \
  data/processed/news.jsonl
financial-evidence-load --strict data/processed/news.jsonl
```

On December 10, 2026, the pipeline exported 11 records from 11 distinct URLs.
The strict loader reported 11 records, zero malformed rows, duplicate IDs, or
missing citation fields. The fixed TECHi extractor fails if an expected
paragraph disappears or exceeds the publisher's quotation limit. Recheck the
publisher policy before redistributing the excerpts. The JSONL file is ignored
by Git; share its exact bytes with the team for the frozen benchmark.

### Live GDELT check

A low-frequency live check succeeded for this event: one query for November 18
with `--limit 10` returned one metadata row; after a pause, one query for
November 17–19 with `--limit 20` returned 20 metadata rows. Preprocessing the
second response retained three headlines, skipped 17 unrelated headlines, and
the strict loader reported zero issues. One of the three was the Newsweek row
above. Other candidates may have inaccessible publisher pages, differing
headlines, or unverified publication times, so the historical seven-title discovery set includes only
the checked Newsweek row from that response.

```sh
financial-evidence-news-collect --company NVIDIA --ticker NVDA \
  --event 'Q3 FY2027 earnings' --search-term earnings \
  --start-date 2026-11-17 --end-date 2026-11-19 --limit 20 \
  --output data/processed/nvda_q3fy27_gdelt_window_raw.jsonl
financial-evidence-news data/processed/nvda_q3fy27_gdelt_window_raw.jsonl \
  data/processed/nvda_q3fy27_gdelt_window_headlines.jsonl --allow-headlines
financial-evidence-load --strict data/processed/nvda_q3fy27_gdelt_window_headlines.jsonl
```

Run a single query at a time and leave at least a minute between live GDELT
requests. GDELT results can change; the checked-in curated input is the
reproducible source for `data/processed/news.jsonl` when the API returns 429.
