# Financial-news handoff

**Owner** Zechen Duan

- [x] Implement GDELT headline/link discovery and raw JSONL export.
- [x] Clean supplied article body or HTML, split it into passages, and export
      schema-valid `news` records with stable IDs, canonical links, and separate
      publication and observation times.
- [x] Include a synthetic fixture and preprocessing tests for the handoff.
- [ ] Collect a permitted real article corpus, check publisher dates and text
      quality, and share its local path for integration.

Use `src/financial_evidence/collectors/news/` and coordinate shared
preprocessing changes under `src/financial_evidence/preprocessing/`.
Follow the [document schema](document-schema.md) and the
[handoff checks](development.md#working-with-team-exports).

## Run the news pipeline

Install the optional HTML extractor with `python -m pip install -e ".[news,dev]"`.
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

```sh
financial-evidence-news-collect --company NVIDIA --ticker NVDA --event earnings \
  --days 7 --limit 50 --output data/processed/nvidia_raw.jsonl
financial-evidence-news data/processed/nvidia_raw.jsonl data/processed/nvidia_news.jsonl \
  --allow-headlines
```

The second command indexes headlines only when they mention the company name,
ticker, or a configured `--alias`; those records are marked
`metadata.headline_only: true`. Unrelated headlines are counted and skipped.
For full evidence passages, add permitted body
text or HTML to the raw rows and rerun without `--allow-headlines`. GDELT's
`seendate` becomes `observed_at`; it is never presented as `published_at`.
The GDELT DOC API has a rolling search window of about three months and may
return HTTP 429. Respect publisher terms before storing or sharing article
bodies. The sample above is invented and has no real coverage claims.
