# Architecture

A teammate pipeline produces UTF-8 JSONL. Each row is one retrieval passage.
The application can consume any combination of source files without importing
collector code or fetching source pages.

1. **Schema** validates and normalizes records into `FinancialDocument`. The
   same record supplies searchable text and its citation fields.
2. **Integration** loads the files in configured order, keeps the first valid
   occurrence of each ID, and records diagnostics with file and line
   information. The CLI and web server share this loader.
3. **Retrieval** tokenizes company, ticker, event, title, and contents using
   Unicode normalization, case folding, and word splitting. BM25S builds
   an in-memory index with Lucene-style BM25 scoring. Positive scores rank
   highest first, with document ID breaking ties. The top K results contain
   the original document, relevance rank, and score. [BM25S](https://github.com/xhluca/bm25s)
4. **Presentation** uses a FastAPI lifespan to load the corpus and initialize
   retrieval at startup. Jinja2 templates render HTML and escape passage
   text. Chronological display reorders the retrieved top K by publication
   time or observation time, with undated results last. Relevance rank
   stays attached to each hit. [FastAPI templates](https://fastapi.tiangolo.com/advanced/templates/)

## Interfaces to extend

- Call `load_jsonl(paths)` for an `ImportReport` containing documents and
  diagnostics. Use `allow_incomplete=False` for a strict handoff.
- Use `BM25Retriever(report.documents).search(query, top_k)` in evaluation
  scripts. `SearchHit.document` exposes the passage ID, text, and citation
  metadata. The `Retriever` protocol keeps the web layer independent of BM25
  method details.
- Use `create_app([fixture_path])` in integration tests to isolate data and
  exercise the same startup path as the real server.
- A new collector can target the schema and supply its local export path.
  If it needs a new source type, coordinate the enum and fixture updates
  across retrieval, UI, and evaluation.

## Design decisions

The initial checkout contained the README, license, and Python ignore rules.
This contribution establishes the baseline without migrating any application
code. The project plan proposed Streamlit and Pyserini. The confirmed
assignment specifies FastAPI, and the implementation uses BM25S for in-memory
search. FastAPI serves the HTML page directly, so the baseline has one runtime
and requires no Java process or persistent index.

Each record represents a passage already extracted by the team. The app
does not retrieve full source files, merge near-duplicates, infer which
passage caused a price movement, or assign query relevance labels. Passage
length and consistent cross-source metadata remain part of the team handoff.
