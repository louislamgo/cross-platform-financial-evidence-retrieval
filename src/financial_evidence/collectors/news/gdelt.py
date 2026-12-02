"""Discover financial-news links and headlines through GDELT DOC 2.0."""

import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

from financial_evidence.collectors.news.preprocess import canonical_url, clean_text

API_URL = "https://api.gdeltproject.org/api/v2/doc/doc"


def build_query(company: str, event: str) -> str:
    company = clean_text(company).replace('"', "")
    event = clean_text(event).replace('"', "")
    if not company or not event:
        raise ValueError("company and event must be nonempty")
    return f'"{company}" "{event}" sourcelang:english'


def fetch_gdelt(company: str, event: str, days: int, limit: int) -> dict:
    if not 1 <= days <= 90 or not 1 <= limit <= 250:
        raise ValueError("days must be 1-90 and limit must be 1-250")
    params = urllib.parse.urlencode(
        {
            "query": build_query(company, event),
            "mode": "ArtList",
            "format": "json",
            "maxrecords": limit,
            "timespan": f"{days}d",
            "sort": "DateDesc",
        }
    )
    request = urllib.request.Request(
        f"{API_URL}?{params}", headers={"User-Agent": "CS410-financial-evidence/0.1"}
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            result = json.load(response)
    except urllib.error.HTTPError as error:
        if error.code == 429:
            raise RuntimeError("GDELT rate limit (HTTP 429); wait before retrying") from error
        raise RuntimeError(f"GDELT returned HTTP {error.code}") from error
    except (urllib.error.URLError, json.JSONDecodeError) as error:
        raise RuntimeError(f"GDELT request failed: {error}") from error
    if not isinstance(result, dict) or not isinstance(result.get("articles"), list):
        raise ValueError("unexpected GDELT response: missing articles array")
    return result


def to_raw_rows(
    response: dict,
    *,
    company: str,
    ticker: str | None,
    event: str,
    aliases: list[str] | None = None,
) -> list[dict]:
    """GDELT's seendate is observation time; publisher time remains unknown."""
    rows = []
    seen_urls = set()
    for article in response.get("articles", []):
        if not isinstance(article, dict):
            continue
        try:
            url = canonical_url(str(article.get("url") or ""))
            observed = datetime.strptime(article["seendate"], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        except (ValueError, KeyError, TypeError):
            continue
        title = clean_text(str(article.get("title") or ""))
        if not title or url in seen_urls:
            continue
        seen_urls.add(url)
        rows.append(
            {
                "company": company,
                "ticker": ticker,
                "company_aliases": aliases or [],
                "event": event,
                "title": title,
                "source_url": url,
                "observed_at": observed.isoformat().replace("+00:00", "Z"),
                "published_at": None,
                "source_domain": article.get("domain"),
                "collector": "GDELT DOC 2.0",
            }
        )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--company", required=True)
    parser.add_argument("--ticker")
    parser.add_argument(
        "--alias", action="append", default=[], help="company name used in headlines"
    )
    parser.add_argument("--event", default="earnings")
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--response-file", type=Path, help="use a saved GDELT response offline")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.response_file:
            response = json.loads(args.response_file.read_text(encoding="utf-8"))
        else:
            response = fetch_gdelt(args.company, args.event, args.days, args.limit)
        rows = to_raw_rows(
            response, company=args.company, ticker=args.ticker, event=args.event, aliases=args.alias
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("w", encoding="utf-8") as target:
            for row in rows:
                target.write(json.dumps(row, ensure_ascii=False) + "\n")
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"error: {error}\n")
    print(f"Wrote {len(rows)} news metadata rows to {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
