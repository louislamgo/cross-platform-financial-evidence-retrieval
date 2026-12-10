"""Save short, attributed TECHi excerpts for the NVIDIA event as raw news JSONL."""

import argparse
import json
import time
from pathlib import Path
from typing import NamedTuple
from urllib.request import Request, urlopen

RIGHTS_URL = "https://www.techi.com/faqs/"


class ArticleSpec(NamedTuple):
    url: str
    title: str
    published_at: str
    prefix: str
    required_phrase: str


ARTICLES = (
    ArticleSpec(
        "https://www.techi.com/nvidia-stock-falls-day-after-earnings-ten-report-record/",
        "Nvidia falls 2.9% after record results; it has closed below its open after 9 of 10 reports",
        "2026-11-18T16:30:00-05:00",
        "nvidia shares fell 2.9%",
        "November 18, 2026",
    ),
    ArticleSpec(
        "https://www.techi.com/nvidia-q3-results-revenue-outlook-extra-week/",
        "Nvidia revenue hits $115.8B, above its forecast; $130B outlook is 4% growth per week",
        "2026-11-17T16:40:00-05:00",
        "nvidia reported revenue of $115.8 billion",
        "November 17",
    ),
    ArticleSpec(
        "https://www.techi.com/nvidia-falls-sec-accounting-probe-report-ai-hardware-stocks-week/",
        "AI hardware stocks lose 19.5% in a week; Nvidia falls 14% after SEC probe report",
        "2026-11-20T16:13:00-05:00",
        "it was the third week in six",
        "Reuters reported",
    ),
    ArticleSpec(
        "https://www.techi.com/nvidia-reinstates-jensen-huang-ceo-shares-jump/",
        "Nvidia reinstates Jensen Huang as CEO; shares jump 29%, adding about $876 billion",
        "2026-11-23T10:01:00-05:00",
        "nvidia's board has reinstated jensen huang",
        "November 23, 2026",
    ),
)


def excerpt_from_html(page: str, spec: ArticleSpec = ARTICLES[0]) -> str:
    """Select one event paragraph and enforce the publisher's 100-word quote cap."""
    try:
        import trafilatura
    except ImportError as error:
        raise RuntimeError('Install the news extra with pip install ".[news]"') from error
    article = trafilatura.extract(page, url=spec.url)
    paragraphs = (article or "").splitlines()
    matches = [part.strip() for part in paragraphs if part.lower().startswith(spec.prefix)]
    if len(matches) != 1:
        raise ValueError(f"Expected article paragraph was not found exactly once: {spec.url}")
    excerpt = matches[0]
    if not 20 <= len(excerpt.split()) <= 100:
        raise ValueError(f"Article excerpt must contain 20–100 words: {spec.url}")
    if spec.required_phrase not in excerpt:
        raise ValueError(f"Article paragraph no longer contains its expected evidence: {spec.url}")
    return excerpt


def raw_row(page: str, spec: ArticleSpec = ARTICLES[0]) -> dict[str, object]:
    return {
        "company": "NVIDIA",
        "ticker": "NVDA",
        "event": "Q3 FY2027 earnings",
        "title": spec.title,
        "source_url": spec.url,
        "published_at": spec.published_at,
        "body": excerpt_from_html(page, spec),
        "excerpt_only": True,
        "publisher": "TECHi",
        "author": "Saad Warraich",
        "rights_url": RIGHTS_URL,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rows = []
    for index, spec in enumerate(ARTICLES):
        if index:
            time.sleep(0.5)
        request = Request(spec.url, headers={"User-Agent": "CS410-course-research/1.0"})
        with urlopen(request, timeout=20) as response:
            page = response.read().decode("utf-8", "replace")
        rows.append(raw_row(page, spec))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8"
    )
    print(f"Saved {len(rows)} attributed excerpts of at most 100 words to {args.output}")


if __name__ == "__main__":
    main()
