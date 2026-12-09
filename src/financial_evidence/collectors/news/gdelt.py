"""Discover financial-news links and headlines through GDELT DOC 2.0."""

import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from financial_evidence.collectors.news.preprocess import canonical_url, clean_text

API_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
EASTERN = ZoneInfo("America/New_York")


def build_query(company: str, event: str) -> str:
    company = clean_text(company).replace('"', "")
    event = clean_text(event).replace('"', "")
    if not company or not event:
        raise ValueError("company and event must be nonempty")
    return f'"{company}" "{event}" sourcelang:english'


def date_window(start_date: str, end_date: str) -> tuple[datetime, datetime]:
    """Inclusive Eastern calendar dates as a half-open UTC interval."""
    try:
        start_day = date.fromisoformat(start_date)
        end_day = date.fromisoformat(end_date)
    except ValueError as error:
        raise ValueError("dates must use YYYY-MM-DD") from error
    if end_day < start_day or (end_day - start_day).days >= 90:
        raise ValueError("date window must contain 1-90 days")
    start = datetime.combine(start_day, time.min, EASTERN).astimezone(UTC)
    end = datetime.combine(end_day + timedelta(days=1), time.min, EASTERN).astimezone(UTC)
    return start, end


def build_params(
    company: str,
    search_term: str,
    limit: int,
    *,
    days: int | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, str | int]:
    if not 1 <= limit <= 250:
        raise ValueError("limit must be 1-250")
    params: dict[str, str | int] = {
        "query": build_query(company, search_term),
        "mode": "ArtList",
        "format": "json",
        "maxrecords": limit,
        "sort": "DateDesc",
    }
    if start_date is not None or end_date is not None:
        if not start_date or not end_date or days is not None:
            raise ValueError("provide both dates or --days, not both")
        start, end = date_window(start_date, end_date)
        params["startdatetime"] = start.strftime("%Y%m%d%H%M%S")
        params["enddatetime"] = (end - timedelta(seconds=1)).strftime("%Y%m%d%H%M%S")
    else:
        days = 7 if days is None else days
        if not 1 <= days <= 90:
            raise ValueError("days must be 1-90")
        params["timespan"] = f"{days}d"
    return params


def fetch_gdelt(
    company: str,
    search_term: str,
    limit: int,
    *,
    days: int | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict:
    params = urllib.parse.urlencode(
        build_params(
            company, search_term, limit, days=days, start_date=start_date, end_date=end_date
        )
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
    start_date: str | None = None,
    end_date: str | None = None,
) -> list[dict]:
    """GDELT's seendate is observation time; publisher time remains unknown."""
    rows = []
    seen_urls = set()
    bounds = date_window(start_date, end_date) if start_date and end_date else None
    for article in response.get("articles", []):
        if not isinstance(article, dict):
            continue
        try:
            url = canonical_url(str(article.get("url") or ""))
            observed = datetime.strptime(article["seendate"], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        except (ValueError, KeyError, TypeError):
            continue
        if bounds and not bounds[0] <= observed < bounds[1]:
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
    parser.add_argument("--event", default="earnings", help="event label in exported records")
    parser.add_argument("--search-term", default="earnings", help="term in the GDELT query")
    window = parser.add_mutually_exclusive_group()
    window.add_argument("--days", type=int, help="lookback window, default 7 days")
    window.add_argument("--start-date", help="first Eastern date, YYYY-MM-DD")
    parser.add_argument("--end-date", help="last Eastern date, YYYY-MM-DD")
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--response-file", type=Path, help="use a saved GDELT response offline")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        if bool(args.start_date) != bool(args.end_date):
            raise ValueError("--start-date and --end-date must be provided together")
        if args.response_file:
            response = json.loads(args.response_file.read_text(encoding="utf-8"))
        else:
            response = fetch_gdelt(
                args.company,
                args.search_term,
                args.limit,
                days=args.days,
                start_date=args.start_date,
                end_date=args.end_date,
            )
        rows = to_raw_rows(
            response,
            company=args.company,
            ticker=args.ticker,
            event=args.event,
            aliases=args.alias,
            start_date=args.start_date,
            end_date=args.end_date,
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
