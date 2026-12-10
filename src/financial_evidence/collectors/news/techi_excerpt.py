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
    author: str = "Saad Warraich"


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
    ArticleSpec(
        "https://www.techi.com/nvidia-13f-intel-stake-paper-loss-earnings-forecast/",
        "Nvidia cut its Intel stake 25%; 13F implies a $6.7B paper loss this quarter",
        "2026-11-16T18:24:00-05:00",
        "nvidia cut its intel stake by a quarter",
        "November 16, 2026",
        "Umair Aslam",
    ),
    ArticleSpec(
        "https://www.techi.com/nvidia-board-huang-return-75-percent-growth-forecast/",
        "Nvidia rules out Huang’s return and lifts growth target to 75%; that needs 18% a quarter",
        "2026-11-17T19:21:00-05:00",
        "nvidia's board does not intend to bring jensen huang back",
        "November 17, 2026",
        "Omer Sheikh",
    ),
    ArticleSpec(
        "https://www.techi.com/nvidia-export-control-committee-huang-resignation-stock-loss/",
        "Nvidia sets up export-control committee; its $735B six-day loss came as chip stocks rose",
        "2026-11-17T08:09:00-05:00",
        "nvidia's board created a standing committee",
        "November 17, 2026",
        "Nouman S. Ghumman",
    ),
    ArticleSpec(
        "https://www.techi.com/nvidia-supply-commitments-memory-micron-margin-comparison/",
        "Nvidia’s supply commitments hit $390B, mostly memory; Micron’s margin now tops Nvidia’s",
        "2026-11-18T01:33:00-05:00",
        "nvidia's commitments to its suppliers rose to $390 billion",
        "November 17, 2026",
        "Umair Aslam",
    ),
    ArticleSpec(
        "https://www.techi.com/us-chip-export-rule-takes-effect-nvidia-halts-h200-china-sales/",
        "US chip rule takes effect as Nvidia halts H200 sales to China, $2.4B last quarter",
        "2026-11-19T03:14:00-05:00",
        "the us commerce department's new limits on advanced ai chips",
        "November 19, 2026",
        "Nouman S. Ghumman",
    ),
    ArticleSpec(
        "https://www.techi.com/premarket-ai-hardware-stocks-rise-wednesday-early-gain-faded/",
        "Premarket: AI hardware stocks up 3.9%; Wednesday’s 4.0% early gain ended as a 3.5% loss",
        "2026-11-19T06:37:00-05:00",
        "stocks tied to ai hardware rose in pre-market trading",
        "November 19, 2026",
        "Umair Aslam",
    ),
    ArticleSpec(
        "https://www.techi.com/premarket-ai-hardware-stocks-fall-thursday-early-gain-became-loss/",
        "Premarket: AI hardware stocks down 4.8%; Thursday’s 3.9% early gain ended as a 3.5% loss",
        "2026-11-20T07:44:00-05:00",
        "ten ai hardware stocks were down 4.8%",
        "November 20, 2026",
        "Umair Aslam",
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
        "author": spec.author,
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
