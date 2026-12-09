import os
import re
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from financial_evidence.config import CORPUS_VARIABLE, sample_path
from financial_evidence.integration.jsonl_loader import load_jsonl
from financial_evidence.web.app import create_app

NEWS_SAMPLE = Path(__file__).resolve().parents[2] / "data" / "samples" / "news_raw.jsonl"


def test_search_loads_independent_news_filing_and_call_exports(tmp_path, monkeypatch):
    news = tmp_path / "news.jsonl"
    filing = tmp_path / "sec.jsonl"
    call = tmp_path / "earnings_calls.jsonl"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "financial_evidence.collectors.news.preprocess",
            str(NEWS_SAMPLE),
            str(news),
        ],
        check=True,
    )
    demo = {
        document.source_type: document
        for document in load_jsonl(sample_path(), allow_incomplete=False).documents
    }
    filing.write_text(demo["sec_filing"].to_jsonl() + "\n", encoding="utf-8")
    call.write_text(demo["earnings_call"].to_jsonl() + "\n", encoding="utf-8")

    exports = (news, filing, call)
    report = load_jsonl(exports, allow_incomplete=False)
    assert report.records_seen == len(report.documents) == 3
    assert not report.issues

    monkeypatch.setenv(CORPUS_VARIABLE, os.pathsep.join(map(str, exports)))
    with TestClient(create_app()) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json() == {
            "status": "ok",
            "documents": 3,
            "issues": 0,
            "incomplete_citations": 0,
        }
        query = {"q": "lowered revenue guidance", "top_k": 3}
        relevance = client.get("/", params=query)
        timeline = client.get("/", params={**query, "sort": "chronological"})

    assert relevance.status_code == timeline.status_code == 200
    ranked_cards = re.findall(r"<article>(.*?)</article>", relevance.text, flags=re.S)
    timed_cards = re.findall(r"<article>(.*?)</article>", timeline.text, flags=re.S)
    assert len(ranked_cards) == len(timed_cards) == 3
    assert ranked_cards != timed_cards

    expected_timeline = [
        ("SEC filing", "https://example.com/evidence/filing", "2026-08-05T16:00:00+00:00"),
        (
            "Earnings call",
            "https://example.com/evidence/earnings-call",
            "2026-08-05T16:30:00+00:00",
        ),
        ("News", "https://example.com/news/example-harbor-outlook", "2026-08-06T13:00:00+00:00"),
    ]
    for card, (source_type, url, timestamp) in zip(timed_cards, expected_timeline, strict=True):
        citation = f'class="citation" href="{url}"'
        assert citation in card
        assert f"<span>{source_type}</span>" in card
        assert f'datetime="{timestamp}"' in card
        original_rank = next(
            rank for rank, ranked in enumerate(ranked_cards, start=1) if citation in ranked
        )
        rank_label = f"BM25 rank {original_rank} · score"
        assert rank_label in ranked_cards[original_rank - 1]
        assert rank_label in card
