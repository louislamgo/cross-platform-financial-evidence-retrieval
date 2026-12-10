# Cross-Platform Financial Evidence Retrieval Engine

A CS 410 web-based retrieval engine that ranks and presents cited financial
evidence from news, SEC filings, and earnings materials. It searches an invented
demo corpus by default or local JSONL files supplied by teammates. Company
announcements are also supported by the shared schema.

The [proposed shared event](docs/corpus-scope.md) is NVIDIA Q3 FY2027 earnings,
with an evidence window of November 16-23, 2026 (Eastern time), pending team confirmation.
The [NVIDIA pilot](evaluation/nvda-q3-pilot-report.md) uses 57 real passages
across three exports and includes draft relevance judgments and single-source
BM25 baselines. All eleven searchable news records contain attributed,
publisher-permitted excerpts of at most 100 words. The earnings export contains SEC-filed release,
prepared remarks, and supplemental material, not a Q&A transcript.

## Run locally

Use Python 3.12 with pip for the reproduced run. Run these commands from the repository root
on macOS or Linux. On Windows PowerShell, create the environment with
`py -3 -m venv .venv` and activate it with `.\.venv\Scripts\Activate.ps1`.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install ".[news,dev]"
financial-evidence-load --strict
financial-evidence-web
```

Open [the local search page](http://127.0.0.1:8000/) and enter
`lowered revenue guidance`. The demo returns three passages. Switch from
**Relevance** to **Chronological (oldest first)** to see the same passages in date
order with their original BM25 ranks. Example.com citation URLs are placeholders
for invented passages.

```sh
curl -fsS http://127.0.0.1:8000/health
curl -fsS -G http://127.0.0.1:8000/ \
  --data-urlencode 'q=lowered revenue guidance' \
  --data-urlencode 'top_k=10' \
  --data-urlencode 'sort=chronological'
```

For a different port or hot reload, run
`python -m uvicorn financial_evidence.web.app:app --port 8001 --reload`.
Runtime dependencies are BM25S, FastAPI, Jinja2, Pydantic, python-dotenv, and
Uvicorn. The development extra installs pytest, HTTPX2, and Ruff. The news
extra installs the HTML extractor exercised by the full test suite. The demo
requires no credentials, separate search service, or database.

### Optional AI evidence summary

The search page displays an AI evidence summary between the search form and
results when an OpenAI API key is configured. It uses up to six top BM25
passages, cites them with numbered references, and links those references to
the original source URLs. Chronological display does not change which ranked
passages the summary receives. Headline-only evidence is identified in the
prompt. If the API is unavailable, the search results remain visible.

```sh
python -m pip install ".[news,dev,llm]"
export OPENAI_API_KEY="your-key"
# Optional: export FINANCIAL_EVIDENCE_LLM_MODEL="gpt-4.1-mini"
financial-evidence-web
```

You can put the key and optional model name in a local `.env` file instead.
Never commit that file. The default model is `gpt-4.1-mini`. Summary requests
call the OpenAI Responses API and may incur API charges.

For a local classroom demo, you can instead use the installed Codex CLI with
your ChatGPT sign-in. Set `FINANCIAL_EVIDENCE_LLM_PROVIDER=codex` in `.env`, run
`codex login status` to confirm it says `Logged in using ChatGPT`, and restart
`financial-evidence-web`. This does not use the API key or API credits; each
search launches a read-only, ephemeral Codex CLI turn using the top evidence
passages. It uses your Codex allowance and sends those passages to OpenAI, so
it is not offline inference. The CLI runs without project tools and outside
the repository. This backend is intended for a private localhost demo.

## Add team data

1. Export one passage per line as UTF-8 JSONL. Supply a globally unique `id`,
   `company`, `contents`, `source_type`, and a public HTTP(S) `source_url`.
   Add timestamps and a title for useful citations. See the full
   [document schema](docs/document-schema.md).
2. Put permitted local outputs under `data/processed/`. Validate all intended
   inputs together so the loader catches ID collisions across files.

   ```sh
   financial-evidence-load --strict \
     data/processed/news.jsonl data/processed/sec.jsonl data/processed/earnings_calls.jsonl
   ```

3. Copy `.env.example` to `.env` and set `FINANCIAL_EVIDENCE_FILES` to the paths
   to load (colon-separated on macOS and Linux, semicolon-separated on Windows).
   Follow the [three-file example](docs/development.md#working-with-team-exports).
   Paths are relative to the directory where you launch the command unless
   absolute. An exported environment variable overrides the local `.env`.
   Restart the server after changing files or configuration. Leaving the
   variable unset loads the bundled demo.

The web importer also accepts minimal `id` and `contents` rows. Missing citation
fields are shown as unavailable. The importer reports bad lines and duplicate
IDs, keeps the first valid occurrence of each ID, and continues with usable
records. The CLI returns a nonzero exit status when it encounters import issues.
Use `--strict` for team handoff checks.

## SEC filings and earnings calls

Install from the repository root with the news extra and the dev extra, then
declare a SEC user agent. Collectors accept `--config`; the NVIDIA pilot uses
`config/nvda-q3-fy2027.json`. The broader `config/events.json` is a placeholder.

```sh
python -m pip install ".[news,dev]"
export SEC_EDGAR_USER_AGENT="Your Name you@example.com"
financial-evidence-sec --config config/nvda-q3-fy2027.json --output data/processed/sec.jsonl
financial-evidence-earnings --config config/nvda-q3-fy2027.json --output data/processed/earnings_calls.jsonl
financial-evidence-load --strict data/processed/sec.jsonl data/processed/earnings_calls.jsonl
python -m pytest
ruff check .
ruff format --check .
```

Raw EDGAR downloads land in `data/raw/sec/`. Passage exports land in
`data/processed/`. Both directories are gitignored. The
[SEC and earnings handoff](docs/sec-and-transcripts.md) records the sources,
the record counts + the transcript limits from the 2026-12-07 run.

## Implementation and ownership

| Team member | Responsibility | Status |
| --- | --- | --- |
| Yi Ming Lin | Shared architecture and schema, JSONL integration, BM25, FastAPI UI, cited timeline, integration tests, and main documentation | Implemented and verified with three separate invented exports |
| Zechen Duan | Financial-news collection and preprocessing | [News pipeline and handoff guide](docs/news.md) implemented. Eleven attributed news excerpts; seven earlier headline-only candidates remain discovery metadata only |
| Shreyash Bhatkar | SEC filings and earnings-call processing | [SEC and earnings handoff](docs/sec-and-transcripts.md) |
| Lucy Zhou | Benchmark queries, relevance judgments, evaluation, and QA | [NVIDIA pilot](evaluation/nvda-q3-pilot-report.md) runs on agent-drafted judgments; teammate review and citation QA pending |

### Architecture and layout

`JSONL files → validated passages and import report → in-memory BM25 → FastAPI search page`

| Path | Contents |
| --- | --- |
| `src/financial_evidence/models/`, `integration/` | Shared schema and JSONL loader |
| `src/financial_evidence/retrieval/`, `web/` | BM25 search and server-rendered evidence cards |
| `src/financial_evidence/collectors/`, `preprocessing/` | News pipeline and directories for the remaining team ingestion work |
| `data/samples/`, `data/processed/` | Invented demo and local handoff outputs |
| `evaluation/` | Reserved for benchmark inputs, scripts, and results |
| `tests/`, `docs/` | Automated checks, developer guides, and presentation outline |

The index ranks passages using text and selected descriptive fields. The UI
can then arrange the top matching passages from oldest to newest, using
publication time when available and observation time otherwise. Undated
passages appear last. See the [architecture](docs/architecture.md)
and [developer workflow](docs/development.md).

## Run checks

```sh
python -m pytest
ruff check .
ruff format --check .
```

See the [verification record](docs/development.md#mixed-source-verification) for
the actual run and the [presentation outline](docs/presentation.md) for a demo
script and observed output.

## Limitations and data use

The baseline matches words without semantic expansion. It indexes passages in
memory per process and reloads them at startup. The NVIDIA pilot verifies
combined retrieval on real exports. Its draft judgments are not independent
human ground truth, and source citation QA is pending.

Use invented, public-domain, licensed, or otherwise permitted text and respect
the source's terms, including restrictions on transcript and article
redistribution. Keep private material, credentials, API keys, large corpora,
and generated outputs outside tracked files. The existing repository license
covers the project code. Source documents retain their own terms. Search
questions travel in the URL, so they may appear in browser history and access
logs. Use the default local binding for classroom demonstrations.

## Contribute

Follow the directory and ownership handoffs above. Coordinate changes to the
shared schema with the team, add a small invented fixture when a change needs
coverage, and run the import and test commands before opening a review. Check
`git status --short` before staging files.
