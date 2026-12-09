# Development and verification

Install and launch from the repository root using the commands in the
[README](../README.md#run-locally). Create a fresh environment for the project.
The package is editable for local development and bundles the demo corpus,
HTML template, CSS, and JavaScript in the distribution wheel.

## Working with team exports

1. Use the [shared schema](document-schema.md) and keep cross-file IDs stable.
2. Run `financial-evidence-load --strict FILE` for each export to record its
   count, then pass all the files to the same command to detect cross-file
   collisions. Read stderr for
   rejected record locations and stdout for counts. An explicit file argument
   list overrides the configured corpus. The command returns 1 for import
   issues and 2 for invalid CLI usage or an explicitly empty path setting.
3. Launch with the agreed `FINANCIAL_EVIDENCE_FILES` and check `/health`.
   A usable partial import returns HTTP 200 with `status: degraded`.
   If files were configured but none could be loaded and there are import
   errors, or the path list is empty, the server returns HTTP 503 with
   `status: unavailable`. A readable, empty corpus has HTTP 200, zero
   documents, and a search page that explains how to add data. The health
   response counts issues and incomplete citations. The server log contains
   file and line diagnostics.
4. Submit a search that should match the new passages. Verify the title,
   source type, timestamp, and link against the source. Use a permitted
   sample when sharing reproducible examples in the repository.

For three exports on macOS or Linux, run these commands from the repository
root. On Windows, use semicolons between the file paths when setting
`FINANCIAL_EVIDENCE_FILES` in `.env`.

```sh
financial-evidence-load --strict data/processed/news.jsonl
financial-evidence-load --strict data/processed/sec.jsonl
financial-evidence-load --strict data/processed/earnings_calls.jsonl
export FINANCIAL_EVIDENCE_FILES=data/processed/news.jsonl:data/processed/sec.jsonl:data/processed/earnings_calls.jsonl
financial-evidence-load --strict
financial-evidence-web
```

## Tests and code review

```sh
python -m pytest
python -m pytest tests/web -q
python -m pytest tests/integration/test_mixed_source_search.py -q
ruff check .
ruff format --check .
```

Add ingestion regression fixtures under `tests/integration/` and HTTP/browser
contract fixtures under `tests/web/`. Keep benchmark judgments and evaluations
under Lucy's `evaluation/` directories. Review the change against the branch's
actual Git status. Store any generated or restricted test inputs in temporary
or ignored storage.

## Mixed-source verification

The December 7 follow-up used three invented exports. It ran the merged news
preprocessor on `data/samples/news_raw.jsonl` and wrote the bundled filing and
earnings-call passages into separate files. Reproduce the same handoff through
the strict loader and FastAPI with
`python -m pytest tests/integration/test_mixed_source_search.py -q`.

| Check | Observed result |
| --- | --- |
| Strict validation | Each file loaded one passage. Together they loaded three with zero duplicate IDs, incomplete citations, or import issues |
| Live `GET /health` | HTTP 200, status `ok`, three documents, zero issues |
| Live search for `lowered revenue guidance`, top 3 | HTTP 200 in both orders, with three displayed citations. Relevance showed ranks 1, 2, 3. Chronology showed ranks 2, 1, 3 |
| Full suite on macOS arm64, Python 3.12 | 42 passed with one optional urllib3 SOCKS dependency warning |
| Ruff lint and formatting checks | Passed |

Run the [team export checklist](#working-with-team-exports) again when the
real JSONL files arrive. The fixture links are placeholders. Real source
coverage, citation accuracy, and retrieval metrics still need verification.

## Verification (2026-11-27)

| Check | Observed result |
| --- | --- |
| Local install | Editable install in a Python 3.12 virtual environment on macOS arm64 |
| `python -m pytest -q` | 33 passed, including the JSONL-to-HTML flow, malformed files, and rank-preserving chronology |
| `ruff check .` and `ruff format --check .` | Passed |
| `financial-evidence-load --strict` | 4 records loaded, 0 duplicates, 0 incomplete citations, 0 issues |
| Live `GET /health` | HTTP 200, `status: ok`, 4 documents, 0 issues, 0 incomplete citations |
| Live demo search | HTTP 200 in both orders, 3 rendered passages and 3 citation links. Relevance showed ranks 1, 2, 3. Chronology showed ranks 3, 2, 1 |
| Distribution wheel | Built and installed in temporary storage. From outside the checkout, the app loaded the bundled corpus and served the template, CSS, and JavaScript |
| Git ignore rules | Verified 20 private or generated paths and 5 paths that should remain available to Git |

The smoke run used BM25S 0.3.16, FastAPI 0.165.0, and invented input. The suite
was run on macOS with Python 3.12. Python 3.11, Windows, and Linux still need
team verification. The measured results describe functional behavior. The
project's retrieval quality metrics await benchmark judgments.
