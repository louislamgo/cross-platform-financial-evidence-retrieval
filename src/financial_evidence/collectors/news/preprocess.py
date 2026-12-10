"""Turn permitted raw news text or HTML into cited retrieval passages."""

import argparse
import hashlib
import html
import json
import re
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from financial_evidence.models.document import FinancialDocument

TRACKING_KEYS = {"fbclid", "gclid", "mc_cid", "mc_eid"}
SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")


@dataclass(frozen=True, slots=True)
class NewsIssue:
    row: int
    message: str


@dataclass(frozen=True, slots=True)
class NewsReport:
    documents: tuple[FinancialDocument, ...]
    issues: tuple[NewsIssue, ...]
    articles_seen: int
    articles_used: int
    duplicates: int
    unmatched_headlines: int


def canonical_url(value: str) -> str:
    """Remove fragments and common tracking parameters without changing article identity."""
    parts = urlsplit(value.strip())
    if parts.scheme.lower() not in {"http", "https"} or not parts.hostname:
        raise ValueError("source_url must be an HTTP(S) URL")
    if parts.username or parts.password:
        raise ValueError("source_url must not contain credentials")
    host = parts.hostname.lower()
    if parts.port and parts.port not in {80, 443}:
        host = f"{host}:{parts.port}"
    query = [
        (key, val)
        for key, val in parse_qsl(parts.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in TRACKING_KEYS
    ]
    return urlunsplit(
        (parts.scheme.lower(), host, parts.path.rstrip("/") or "/", urlencode(query), "")
    )


def clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(value)).strip()


def clean_body(value: str) -> str:
    paragraphs = [clean_text(part) for part in re.split(r"\n\s*\n|\r\n\s*\r\n", value)]
    return "\n\n".join(part for part in paragraphs if part)


def title_names_company(title: str, company: str, ticker: str | None, aliases: list[str]) -> bool:
    terms = [company, ticker or "", *aliases]
    return any(
        re.search(rf"(?<!\w){re.escape(term.strip())}(?!\w)", title, re.IGNORECASE)
        for term in terms
        if term and term.strip()
    )


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    if not isinstance(value, str):
        raise ValueError("timestamp must be an ISO 8601 string")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError(f"invalid timestamp: {value}") from error
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def extract_html(value: str, url: str) -> tuple[str, str | None]:
    try:
        import trafilatura
        from lxml import html as lxml_html
    except ImportError as error:
        raise ValueError('HTML extraction requires pip install -e ".[news]"') from error
    extracted = trafilatura.extract(
        value, url=url, output_format="json", with_metadata=True, include_comments=False
    )
    if not extracted:
        return "", None
    result = json.loads(extracted)
    published_at = None
    page = lxml_html.fromstring(value)
    for meta in page.xpath("//meta[@content]"):
        name = (meta.get("property") or meta.get("name") or "").lower()
        if name in {"article:published_time", "datepublished", "pubdate"}:
            candidate = meta.get("content")
            try:
                parse_time(candidate)
            except ValueError:
                continue
            published_at = candidate
            break
    return clean_body(result.get("text") or ""), published_at or result.get("date")


def split_passages(body: str, max_words: int = 160) -> list[str]:
    if max_words < 20:
        raise ValueError("max_words must be at least 20")
    pieces = []
    for paragraph in body.split("\n\n"):
        for sentence in SENTENCE_BOUNDARY.split(paragraph):
            words = sentence.split()
            pieces.extend(
                " ".join(words[start : start + max_words])
                for start in range(0, len(words), max_words)
            )
    passages = []
    current = []
    count = 0
    for piece in pieces:
        size = len(piece.split())
        if count and count + size > max_words:
            passages.append(" ".join(current))
            current = []
            count = 0
        current.append(piece)
        count += size
    if current:
        passages.append(" ".join(current))
    return passages


def preprocess_rows(
    rows: list[dict], *, max_words: int = 160, allow_headlines: bool = False
) -> NewsReport:
    """Validate raw rows, deduplicate article URLs, and emit schema-valid passages."""
    documents = []
    issues = []
    seen_urls = set()
    duplicates = articles_used = unmatched_headlines = 0
    for row_number, row in enumerate(rows, start=1):
        try:
            if not isinstance(row, dict):
                raise ValueError("expected a JSON object")
            url = canonical_url(str(row.get("source_url") or row.get("url") or ""))
            if url in seen_urls:
                duplicates += 1
                continue
            company = clean_text(str(row.get("company") or ""))
            title = clean_text(str(row.get("title") or ""))
            if not company or not title:
                raise ValueError("company and title are required")
            body = clean_body(str(row.get("body") or ""))
            html_date = None
            if not body and row.get("html"):
                body, html_date = extract_html(str(row["html"]), url)
            if body and len(body.split()) < 8:
                raise ValueError("article body is too short to be a useful passage")
            excerpt_only = row.get("excerpt_only", False)
            if not isinstance(excerpt_only, bool):
                raise ValueError("excerpt_only must be a boolean")
            headline_only = not body
            if excerpt_only and headline_only:
                raise ValueError("excerpt_only requires article text")
            if headline_only and not allow_headlines:
                raise ValueError(
                    "no article body; use --allow-headlines for headline-only indexing"
                )
            aliases = row.get("company_aliases") or []
            if not isinstance(aliases, list) or any(
                not isinstance(alias, str) for alias in aliases
            ):
                raise ValueError("company_aliases must be a list of strings")
            ticker = row.get("ticker")
            if ticker is not None and not isinstance(ticker, str):
                raise ValueError("ticker must be a string")
            if headline_only and not title_names_company(title, company, ticker, aliases):
                unmatched_headlines += 1
                continue
            published_at = parse_time(row.get("published_at") or html_date)
            observed_at = parse_time(row.get("observed_at"))
            article_id = hashlib.sha256(url.encode("utf-8")).hexdigest()[:20]
            passages = [title] if headline_only else split_passages(body, max_words)
            for number, passage in enumerate(passages, start=1):
                doc = FinancialDocument.model_validate(
                    {
                        "id": f"news:{article_id}:{number:04d}",
                        "company": company,
                        "ticker": ticker or None,
                        "event": row.get("event") or None,
                        "source_type": "news",
                        "title": title,
                        "contents": passage,
                        "source_url": url,
                        "published_at": published_at,
                        "observed_at": observed_at,
                        "section": (
                            "Headline"
                            if headline_only
                            else "Permitted news excerpt"
                            if excerpt_only
                            else f"Article passage {number}"
                        ),
                        "metadata": {
                            "source_domain": urlsplit(url).hostname,
                            "headline_only": headline_only,
                            "excerpt_only": excerpt_only,
                            "publisher": row.get("publisher"),
                            "author": row.get("author"),
                            "rights_url": row.get("rights_url"),
                            "published_at_source": (
                                "input"
                                if row.get("published_at")
                                else "html"
                                if html_date
                                else None
                            ),
                        },
                    }
                )
                documents.append(doc)
            seen_urls.add(url)
            articles_used += 1
        except (ValueError, TypeError) as error:
            issues.append(NewsIssue(row_number, str(error)))
    return NewsReport(
        tuple(documents), tuple(issues), len(rows), articles_used, duplicates, unmatched_headlines
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "input", type=Path, help="raw news JSONL with company, title, URL, and body or HTML"
    )
    parser.add_argument("output", type=Path, help="schema-compatible passage JSONL")
    parser.add_argument("--max-words", type=int, default=160)
    parser.add_argument(
        "--allow-headlines", action="store_true", help="index headlines without body text"
    )
    args = parser.parse_args()
    if args.max_words < 20:
        parser.error("--max-words must be at least 20")
    rows = []
    try:
        with args.input.open(encoding="utf-8") as source:
            for line_number, line in enumerate(source, start=1):
                if not line.strip():
                    continue
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError as error:
                    parser.exit(1, f"{args.input}:{line_number}: invalid JSON: {error}\n")
        report = preprocess_rows(
            rows, max_words=args.max_words, allow_headlines=args.allow_headlines
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("w", encoding="utf-8") as target:
            for doc in report.documents:
                target.write(doc.to_jsonl() + "\n")
    except OSError as error:
        parser.exit(1, f"{error}\n")
    for issue in report.issues:
        print(f"row {issue.row}: {issue.message}", file=sys.stderr)
    print(
        f"{report.articles_used}/{report.articles_seen} articles produced "
        f"{len(report.documents)} passages; {report.duplicates} duplicate URLs; "
        f"{report.unmatched_headlines} unrelated headlines; "
        f"{len(report.issues)} issues"
    )
    return int(bool(report.issues))


if __name__ == "__main__":
    raise SystemExit(main())
