"""Save one permitted, attributed TECHi article excerpt as raw news JSONL."""

import argparse
import json
from pathlib import Path
from urllib.request import Request, urlopen

ARTICLE_URL = "https://www.techi.com/nvidia-stock-falls-day-after-earnings-ten-report-record/"
RIGHTS_URL = "https://www.techi.com/faqs/"
ARTICLE_TITLE = (
    "Nvidia falls 2.9% after record results; it has closed below its open after 9 of 10 reports"
)
PUBLISHED_AT = "2026-11-18T16:30:00-05:00"


def excerpt_from_html(page: str) -> str:
    """Select one relevant paragraph and enforce the publisher's 100-word quote cap."""
    try:
        import trafilatura
    except ImportError as error:
        raise RuntimeError('Install the news extra with pip install ".[news]"') from error
    article = trafilatura.extract(page, url=ARTICLE_URL)
    paragraphs = (article or "").splitlines()
    matches = [
        part.strip() for part in paragraphs if part.lower().startswith("nvidia shares fell 2.9%")
    ]
    if len(matches) != 1:
        raise ValueError("Expected article paragraph was not found exactly once")
    excerpt = matches[0]
    if not 20 <= len(excerpt.split()) <= 100:
        raise ValueError("Article excerpt must contain 20–100 words")
    if "November 18, 2026" not in excerpt:
        raise ValueError("Article paragraph no longer describes the agreed event date")
    return excerpt


def raw_row(page: str) -> dict[str, object]:
    return {
        "company": "NVIDIA",
        "ticker": "NVDA",
        "event": "Q3 FY2027 earnings",
        "title": ARTICLE_TITLE,
        "source_url": ARTICLE_URL,
        "published_at": PUBLISHED_AT,
        "body": excerpt_from_html(page),
        "excerpt_only": True,
        "publisher": "TECHi",
        "author": "Saad Warraich",
        "rights_url": RIGHTS_URL,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    request = Request(ARTICLE_URL, headers={"User-Agent": "CS410-course-research/1.0"})
    with urlopen(request, timeout=20) as response:
        page = response.read().decode("utf-8", "replace")
    row = raw_row(page)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Saved one attributed {len(row['body'].split())}-word excerpt to {args.output}")


if __name__ == "__main__":
    main()
