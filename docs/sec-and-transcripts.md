# Filing and earnings-call handoff

**NVIDIA pilot update (December 9, 2026):** The scoped
[`config/nvda-q3-fy2027.json`](../config/nvda-q3-fy2027.json) rebuilds the
November 16–23 event with 5 SEC passages and 41 SEC exhibit passages. The
SEC selection adds Item 5.02 for the November 23 CEO-reinstatement 8-K;
earnings exhibits remain limited to results 8-Ks. The
combined three-source strict load has 57 records and zero issues. See the
[pilot report](../evaluation/nvda-q3-pilot-report.md) for exact inputs and
evaluation. The historical multi-company placeholder run documented below is
separate from this pilot. NVIDIA's hosted Q&A transcript carries explicit
reproduction and redistribution restrictions and remains outside the export.

**Owner** Shreyash Bhatkar

- [x] Complete SEC filing collection and earnings-call passage extraction.
- [x] Export `sec_filing` and `earnings_call` records with stable IDs,
      issuer information + source URLs + available dates.
- [x] Include section or speaker when available and document any coverage or
      transcript licensing constraints. Share the paths to permitted exports
      for integration.
- [ ] Replace `config/events.json` when the team locks the company and event list.

Use `src/financial_evidence/collectors/sec/` and
`src/financial_evidence/collectors/transcripts/`. Follow the
[document schema](document-schema.md) and the
[handoff checks](development.md#working-with-team-exports).

The shared loader already accepted `sec_filing` and `earnings_call`. This
work does not change the schema. Extra producer fields sit in `metadata`.

## Install and run

From the repository root, with Python 3.11 or newer:

```sh
python -m pip install -e ".[news,dev]"
export SEC_EDGAR_USER_AGENT="Your Name you@example.com"
financial-evidence-sec --config config/events.json --output data/processed/sec.jsonl
financial-evidence-earnings --config config/events.json --output data/processed/earnings_calls.jsonl
financial-evidence-load --strict data/processed/sec.jsonl data/processed/earnings_calls.jsonl
python -m pytest
ruff check .
ruff format --check .
```

`SEC_EDGAR_USER_AGENT` should be a name and a mailbox SEC can reach. The SEC
developer page asks for that form. This client waits 0.2 seconds between
network requests. A user agent that contained a github.com address was
rejected by `data.sec.gov` as an undeclared automated tool. The sample
`admin@example.com` address is only a stand-in. Set a real mailbox before a
repeated or large download.

`--config` defaults to `config/events.json`. `--cache` defaults to
`data/raw/sec`. `--max-words` defaults to 160, the same passage size the news
pipeline uses. A second run reads the cache and does not download those files
again.

`data/raw/` and `data/processed/` are gitignored. Commit the config and the
code. Leave the JSONL exports on the machine that produced them. Point
`FINANCIAL_EVIDENCE_FILES` at the paths.

## What is collected

The collectors read only `config/events.json`. They do not have a second
company list in code. The checked-in file is marked `placeholder: true`.
Each company has a CIK + a ticker + inclusive filing-date windows. A 10-K
or 10-Q is kept when its filing date falls in a window. An 8-K is kept only
when it also reports item 2.02.

SEC passage export uses the primary HTML document:

| Form | Sections kept |
| --- | --- |
| 10-K | Item 1 Business, Item 1A Risk Factors, Item 1C Cybersecurity, Item 7 MD&A, Item 7A Market Risk, Item 9A Controls and Procedures |
| 10-Q | Item 2 MD&A, Item 3 Market Risk, Item 4 Controls and Procedures, Item 1A Risk Factors |
| 8-K | Item text of at least 20 words. In this run that was item 2.02 and item 9.01 |

Item 1 financial statements on a 10-Q and Item 8 on a 10-K are not exported.
Certification exhibits + XBRL + graphics are not exported. A short table
of contents is ignored. A repeated running header such as `Item 2` does not
start a new section.

Earnings passage export uses HTML and text EX-99 exhibits on those 8-Ks.
Press-release prose is `earnings_release`. A file name that says commentary
or prepared remarks is `prepared_remarks`. A supplemental or non-GAAP
reconciliation file is `supplement`. A local file listed under
`permitted_materials` is read from disk when one is present. The placeholder
config has an empty list. PDF slides are skipped and reported as a gap. This
run did not find an EX-99 PDF.

`published_at` is the EDGAR acceptance time, normalized to UTC by the loader.
`metadata.filing_date` and `metadata.report_date` keep the filing date and
the period end. `source_url` is the document URL under
`https://www.sec.gov/Archives/edgar/data/`. It is not the iXBRL viewer link.
`metadata.sec_name` keeps the name on the SEC submission. `company` is the
name in the config.

A passage id is `sec:` or `earnings:`, then the accession number without
dashes, then 16 hex characters. The hash covers the accession, the section
or file name + the passage index. The same inputs produce the same id.

Speaker is set when a paragraph says `said Name,` or when the text is a
sequence of `Name:` turns. Other passages leave speaker empty. The UI still
shows the speaker field when it is present.

`metadata.event_list` is `placeholder` while the config flag is true.
`metadata.access` is `sec_edgar_public_filing` for EDGAR text. A local
permitted file would be marked `permitted_local` and would copy the `reuse`
note from the config.

## Handoff

Run on 2026-12-07 with the placeholder config and this user agent:

`CS410 Financial Evidence Shreyash Bhatkar admin@example.com`

The run made 50 SEC network requests and then 19 earnings requests. A rebuild
from `data/raw/sec` made 0 further requests. Both commands reported 0 issues
and 0 gaps of the kind the collector prints (a missing primary document, a
broken download, or a binary EX-99 file).

| Export | Path | Passages |
| --- | --- | --- |
| SEC filings | `data/processed/sec.jsonl` | 858 |
| Earnings materials | `data/processed/earnings_calls.jsonl` | 245 |

`data/processed/news.jsonl` was not on disk, so the strict check used the two
files above.

```text
financial-evidence-load --strict data/processed/sec.jsonl data/processed/earnings_calls.jsonl
1103 loaded, 1103 records read across 2 requested files, 0 duplicates, 0 incomplete citations, 0 issues.
```

The command exited 0. SEC passages are 656 from 10-Q documents, 175 from
10-K documents + 27 from 8-K documents.

| Company | Event | SEC passages | Earnings passages |
| --- | --- | --- | --- |
| Apple Inc. | Q2 FY2026 earnings | 50 | 8 |
| Apple Inc. | Q3 FY2026 earnings | 47 | 7 |
| Apple Inc. | Q4 FY2026 earnings | 139 | 7 |
| Microsoft Corporation | Q3 FY2026 earnings | 31 | 13 |
| Microsoft Corporation | Q4 FY2026 earnings | 40 | 15 |
| Microsoft Corporation | Q1 FY2027 earnings | 41 | 14 |
| NVIDIA Corporation | Q1 FY2027 earnings | 83 | 27 |
| NVIDIA Corporation | Q2 FY2027 earnings | 85 | 31 |
| NVIDIA Corporation | Q3 FY2027 earnings | 3 | 41 |
| Amazon.com, Inc. | Q1 2026 earnings | 109 | 27 |
| Amazon.com, Inc. | Q2 2026 earnings | 115 | 28 |
| Amazon.com, Inc. | Q3 2026 earnings | 115 | 27 |

SEC totals are Apple 236, Microsoft 112, NVIDIA 171, Amazon 339. Earnings
totals are Apple 22, Microsoft 42, NVIDIA 99, Amazon 82.

### Input sources

Submissions come from `https://data.sec.gov/submissions/CIK##########.json`.
The filing index and the documents come from
`https://www.sec.gov/Archives/edgar/data/`.

| Company | CIK | Filing | Filing date | Accession | Document |
| --- | --- | --- | --- | --- | --- |
| Apple | 0000320193 | 8-K, 10-Q | 2026-04-30, 2026-05-01 | 0000320193-26-000011, 0000320193-26-000013 | `aapl-20260430.htm`, `aapl-20260328.htm` |
| Apple | 0000320193 | 8-K, 10-Q | 2026-07-30, 2026-07-31 | 0000320193-26-000018, 0000320193-26-000020 | `aapl-20260730.htm`, `aapl-20260627.htm` |
| Apple | 0000320193 | 8-K, 10-K | 2026-11-02, 2026-11-03 | 0000320193-26-000024, 0000320193-26-000026 | `aapl-20261102.htm`, `aapl-20260926.htm` |
| Microsoft | 0000789019 | 8-K, 10-Q | 2026-04-29 | 0001193125-26-191457, 0001193125-26-191507 | `msft-20260429.htm`, `msft-20260331.htm` |
| Microsoft | 0000789019 | 8-K, 10-K | 2026-07-29 | 0001193125-26-323632, 0001193125-26-323660 | `msft-20260729.htm`, `msft-20260630.htm` |
| Microsoft | 0000789019 | 8-K, 10-Q | 2026-10-28 | 0001193125-26-436122, 0001193125-26-436133 | `msft-20261028.htm`, `msft-20260930.htm` |
| NVIDIA | 0001045810 | 8-K, 10-Q | 2026-05-20 | 0001045810-26-000051, 0001045810-26-000052 | `nvda-20260520.htm`, `nvda-20260426.htm` |
| NVIDIA | 0001045810 | 8-K, 10-Q | 2026-08-26 | 0001045810-26-000073, 0001045810-26-000075 | `nvda-20260826.htm`, `nvda-20260726.htm` |
| NVIDIA | 0001045810 | 8-K only | 2026-11-17 | 0001045810-26-000088 | `nvda-20261117.htm` |
| Amazon | 0001018724 | 8-K, 10-Q | 2026-04-29, 2026-04-30 | 0001018724-26-000012, 0001018724-26-000014 | `amzn-20260429.htm`, `amzn-20260331.htm` |
| Amazon | 0001018724 | 8-K, 10-Q | 2026-07-30, 2026-07-31 | 0001018724-26-000024, 0001018724-26-000026 | `amzn-20260730.htm`, `amzn-20260630.htm` |
| Amazon | 0001018724 | 8-K, 10-Q | 2026-10-29, 2026-10-30 | 0001018724-26-000038, 0001018724-26-000040 | `amzn-20261029.htm`, `amzn-20260930.htm` |

Earnings exhibits on those 8-Ks:

| Company | What was exported |
| --- | --- |
| Apple | EX-99.1 earnings release for each of the three quarters. 22 passages. |
| Microsoft | EX-99.1 earnings release for each of the three quarters. 42 passages. |
| NVIDIA | EX-99.1 earnings release and EX-99.2 CFO commentary for each quarter. The Q3 8-K also has EX-99.3 supplemental financial information (6 passages). 99 passages in total: 48 release, 45 prepared remarks, 6 supplemental. |
| Amazon | EX-99.1 earnings release and EX-99.2 non-GAAP reconciliation for each quarter. 82 passages: 73 release, 9 supplemental. |

Speaker passages, 19 in total, come from `said Name,` lines in the releases:

| Speaker | Passages |
| --- | --- |
| Andy Jassy | 4 |
| Kevan Parekh | 3 |
| Satya Nadella | 3 |
| Amy Hood | 3 |
| Tim Cook | 2 |
| Jensen Huang | 2 |
| John Ternus | 1 |
| Colette Kress | 1 |

No exported passage used a `Name:` turn format. These releases are not
question-and-answer transcripts.

## Gaps and reuse limits

The event names follow each issuer's fiscal calendar, but they are labels on
filing-date windows. Apple's year ends on the last Saturday of September.
Microsoft's year ends on June 30. NVIDIA's year ends in late January.
Amazon's year ends on December 31. The team should replace the names and the
dates together.

These periodic reports sit outside the placeholder windows:

- NVIDIA Form 10-K filed 2026-02-25, for the year ended 2026-01-25.
- Amazon Form 10-K filed 2026-02-06, for the year ended 2025-12-31.
- Apple Form 10-K for the year ended 2025-09-27 was filed 2025-10-31. The
  FY2026 10-K filed 2026-11-03 is in the export.

NVIDIA's Q3 FY2027 10-Q was not on EDGAR on 2026-12-07. The 8-K filed
2026-11-17 is in the export. The CFO commentary says the 10-Q is still
to be filed. The Q3 window runs through 2026-12-07. A later run will pick up
a 10-Q filed inside that window. Widen the end date if the 10-Q is later
than that.

Full transcripts were not available as reusable text on EDGAR.

- Apple's release points at a live stream on `apple.com/investor/earnings-call`
  and says the replay lasts about two weeks. That page was not copied.
- Microsoft + Amazon + Apple did not file a speaker-turn transcript as an
  exhibit. The exported text is the earnings release, plus Amazon's non-GAAP
  exhibit and the short 8-K cover items.
- NVIDIA's EX-99.2 is CFO commentary. It has section headings and figures.
  It does not label a question-and-answer speaker.
- Company investor-relations HTML was not scraped. `permitted_materials` is
  empty. Add a local file there only when the team has a permitted copy and
  a reuse note.
- Seeking Alpha + Motley Fool + other paywalled transcript sites were not
  used.

EDGAR filings are public records. The exhibits still carry the company's
copyright notice. This export is for the course corpus. It is not a license
to republish the issuer's text outside the project. Item 2.02 on the 8-K
says the results information is furnished and is not deemed filed for
Section 18 of the Exchange Act. The exhibit text is still the public EDGAR
document cited by `source_url`.

Financial-statement tables and slide images are not passages. A grid row
that is mostly numbers is dropped from earnings exhibits. Narrative sentences
that contain figures are kept.

## What the team still needs to decide

- Replace `config/events.json` with the agreed companies + events + date
  windows. Clear `placeholder` when the list is final, then rerun both
  commands.
- Whether the NVIDIA 10-K of 2026-02-25 and the Amazon 10-K of 2026-02-06
  belong in the corpus.
- Whether anyone has a permitted transcript or prepared-remarks file to add
  under `permitted_materials`, with a source URL and a reuse note.
- Whether Item 8 financial statements or slide PDFs should be added later.
  They need a different extractor.
- Which company-name string the demo should search. The passage `company`
  field uses the config. `metadata.sec_name` keeps the SEC conformed name,
  such as `MICROSOFT CORP` or `NVIDIA CORP`.
