"""Serve a searchable corpus and citation cards over HTTP."""

import logging
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from financial_evidence.config import corpus_paths
from financial_evidence.integration.jsonl_loader import ImportReport, load_jsonl
from financial_evidence.retrieval.base import Retriever, SearchHit
from financial_evidence.retrieval.bm25 import BM25Retriever
from financial_evidence.web.summary import (
    EvidenceSummary,
    generate_summary,
    summary_available,
    summary_provider,
)

WEB_DIR = Path(__file__).resolve().parent
TEMPLATES = Jinja2Templates(directory=WEB_DIR / "templates")
logger = logging.getLogger(__name__)


def chronological(hits: Iterable[SearchHit]) -> list[SearchHit]:
    """Show dated hits oldest first, then undated hits in relevance order."""

    def key(hit: SearchHit) -> tuple[bool, datetime | None, int]:
        timestamp = hit.document.citation_time
        return timestamp is None, timestamp, hit.rank

    return sorted(hits, key=key)


def corpus_unavailable(report: ImportReport) -> bool:
    return not report.files_requested or (not report.documents and bool(report.issues))


def create_app(files: Iterable[str | Path] | None = None) -> FastAPI:
    """Build the app and load the configured corpus once per server startup."""
    explicit_paths = tuple(files) if files is not None else None

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        report = load_jsonl(corpus_paths() if explicit_paths is None else explicit_paths)
        for issue in report.issues:
            logger.warning("%s", issue)
        logger.info("%s", report.summary())
        app.state.import_report = report
        app.state.retriever = BM25Retriever(report.documents)
        yield

    app = FastAPI(title="Financial Evidence Search", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=WEB_DIR / "static"), name="static")

    @app.get("/health")
    def health(request: Request) -> JSONResponse:
        report: ImportReport = request.app.state.import_report
        unavailable = corpus_unavailable(report)
        status = "unavailable" if unavailable else "degraded" if report.issues else "ok"
        return JSONResponse(
            {
                "status": status,
                "documents": len(report.documents),
                "issues": len(report.issues),
                "incomplete_citations": report.incomplete_citations,
            },
            status_code=503 if unavailable else 200,
        )

    @app.get("/", response_class=HTMLResponse)
    def search_page(
        request: Request,
        q: str | None = None,
        top_k: str = "10",
        sort: str = "relevance",
    ) -> HTMLResponse:
        report: ImportReport = request.app.state.import_report
        retriever: Retriever = request.app.state.retriever
        query = (q or "").strip()
        unavailable = corpus_unavailable(report)
        limit = int(top_k) if top_k.isascii() and top_k.isdecimal() and len(top_k) <= 2 else 0
        error = None
        if len(query) > 500:
            error = "Enter a query of 500 characters or fewer."
        elif not 1 <= limit <= 50:
            error = "Choose a result limit between 1 and 50."
        elif sort not in {"relevance", "chronological"}:
            error = "Choose relevance or chronological order."

        hits: list[SearchHit] = []
        summary: EvidenceSummary | None = None
        summary_status: str | None = None
        if query and not error and not unavailable:
            hits = retriever.search(query, top_k=limit)
            if hits:
                if summary_available():
                    try:
                        summary = generate_summary(query, hits)
                    except Exception as exc:
                        logger.warning("LLM summary failed (%s)", type(exc).__name__)
                        body = getattr(exc, "body", None)
                        api_error = body.get("error", body) if isinstance(body, dict) else None
                        code = api_error.get("code") if isinstance(api_error, dict) else None
                        if code in {"credit_balance_exhausted", "insufficient_quota"}:
                            summary_status = (
                                "OpenAI API credits are exhausted. Add credits or use a project "
                                "with available quota; evidence results remain available."
                            )
                        else:
                            summary_status = "Summary unavailable for this search. The evidence results are still shown."
                else:
                    summary_status = (
                        "Install Codex CLI and sign in with ChatGPT to enable summaries. "
                        "Run `codex login status` to check."
                        if summary_provider() == "codex"
                        else "Set OPENAI_API_KEY and install the llm extra to enable summaries."
                    )
            if sort == "chronological":
                hits = chronological(hits)

        return TEMPLATES.TemplateResponse(
            request=request,
            name="search.html",
            context={
                "query": query[:500],
                "submitted": q is not None,
                "top_k": limit if 1 <= limit <= 50 else 10,
                "sort": sort,
                "hits": hits,
                "summary": summary,
                "summary_status": summary_status,
                "error": error,
                "unavailable": unavailable,
                "report": report,
            },
            status_code=400 if error else 503 if unavailable else 200,
        )

    return app


app = create_app()


def main() -> None:
    """Run the demo server on localhost."""
    uvicorn.run(app, host="127.0.0.1", port=8000)
