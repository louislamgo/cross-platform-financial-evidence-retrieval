from datetime import UTC, datetime

import pytest

from financial_evidence.collectors.news.gdelt import (
    build_params,
    build_query,
    date_window,
    to_raw_rows,
)
from financial_evidence.collectors.news.preprocess import (
    canonical_url,
    preprocess_rows,
    split_passages,
)
from financial_evidence.collectors.news.techi_excerpt import excerpt_from_html, raw_row
from financial_evidence.integration.jsonl_loader import load_jsonl


def test_canonical_url_removes_tracking_and_rejects_credentials():
    assert (
        canonical_url("https://News.Example.com/report/?utm_source=feed&id=2#summary")
        == "https://news.example.com/report?id=2"
    )
    with pytest.raises(ValueError):
        canonical_url("https://user:secret@example.com/report")


def test_gdelt_rows_keep_observation_separate_from_publication():
    response = {
        "articles": [
            {
                "title": "Quarterly results",
                "url": "https://example.com/story?utm_medium=feed",
                "seendate": "20261122T120000Z",
                "domain": "example.com",
            },
            {
                "title": "Quarterly results duplicate",
                "url": "https://example.com/story",
                "seendate": "20261122T120000Z",
            },
            {"title": "Missing time", "url": "https://example.com/other"},
        ]
    }
    assert build_query("NVIDIA", "earnings") == '"NVIDIA" "earnings" sourcelang:english'
    rows = to_raw_rows(response, company="NVIDIA", ticker="NVDA", event="earnings")
    assert len(rows) == 1
    assert rows[0]["source_url"] == "https://example.com/story"
    assert rows[0]["observed_at"] == "2026-11-22T12:00:00Z"
    assert rows[0]["published_at"] is None


def test_eastern_date_window_is_inclusive_and_filters_gdelt_rows():
    start, end = date_window("2026-11-16", "2026-11-23")
    assert start.isoformat() == "2026-11-16T05:00:00+00:00"
    assert end.isoformat() == "2026-11-24T05:00:00+00:00"
    params = build_params("NVIDIA", "earnings", 50, start_date="2026-11-16", end_date="2026-11-23")
    assert params["startdatetime"] == "20261116050000"
    assert params["enddatetime"] == "20261124045959"
    response = {
        "articles": [
            {
                "url": f"https://example.com/{number}",
                "title": "NVIDIA earnings",
                "seendate": timestamp,
            }
            for number, timestamp in enumerate(
                [
                    "20261116T045959Z",
                    "20261116T050000Z",
                    "20261124T045959Z",
                    "20261124T050000Z",
                ]
            )
        ]
    }
    rows = to_raw_rows(
        response,
        company="NVIDIA",
        ticker="NVDA",
        event="Q3 FY2027 earnings",
        start_date="2026-11-16",
        end_date="2026-11-23",
    )
    assert [row["source_url"] for row in rows] == ["https://example.com/1", "https://example.com/2"]


def test_date_window_requires_valid_range():
    with pytest.raises(ValueError):
        date_window("2026-11-23", "2026-11-16")
    with pytest.raises(ValueError):
        build_params("NVIDIA", "earnings", 50, start_date="2026-11-16")


def test_body_passages_are_stable_and_accepted_by_strict_loader(tmp_path):
    body = " ".join(f"Sentence {number} explains the earnings result." for number in range(25))
    rows = [
        {
            "company": "Example Harbor",
            "ticker": "EXHT",
            "event": "Q2 earnings",
            "title": "Shares decline after outlook change",
            "url": "https://example.com/news/outlook?utm_source=test",
            "published_at": "2026-08-06T09:00:00-04:00",
            "body": body,
        },
        {
            "company": "Example Harbor",
            "title": "A duplicate headline",
            "url": "https://example.com/news/outlook",
            "body": "Another copy of the same report with sufficient text to pass validation.",
        },
    ]
    report = preprocess_rows(rows, max_words=40)
    assert report.articles_used == 1
    assert report.duplicates == 1
    assert len(report.documents) > 1
    assert not report.issues
    assert all(len(doc.contents.split()) <= 40 for doc in report.documents)
    assert all(
        doc.id.startswith("news:") and doc.source_type.value == "news" for doc in report.documents
    )
    assert all(doc.published_at == datetime(2026, 8, 6, 13, tzinfo=UTC) for doc in report.documents)
    assert all(doc.metadata["headline_only"] is False for doc in report.documents)
    assert [doc.id for doc in report.documents] == [
        doc.id for doc in preprocess_rows(rows, max_words=40).documents
    ]

    output = tmp_path / "news.jsonl"
    output.write_text(
        "\n".join(doc.to_jsonl() for doc in report.documents) + "\n", encoding="utf-8"
    )
    imported = load_jsonl(output, allow_incomplete=False)
    assert len(imported.documents) == len(report.documents)
    assert not imported.issues


def test_missing_body_requires_explicit_headline_mode():
    row = {
        "company": "Example Harbor",
        "title": "Example Harbor shares fall after earnings",
        "url": "https://example.com/news/earnings",
        "observed_at": "2026-11-22T12:00:00Z",
    }
    assert not preprocess_rows([row]).documents
    report = preprocess_rows([row], allow_headlines=True)
    assert len(report.documents) == 1
    assert report.documents[0].metadata["headline_only"] is True
    assert report.documents[0].published_at is None
    assert report.documents[0].observed_at == datetime(2026, 11, 22, 12, tzinfo=UTC)


def test_headline_mode_filters_unrelated_results_and_accepts_aliases():
    rows = [
        {
            "company": "NVIDIA Corporation",
            "ticker": "NVDA",
            "company_aliases": ["Nvidia"],
            "title": "Nvidia reports quarterly earnings",
            "url": "https://example.com/nvidia",
        },
        {
            "company": "NVIDIA Corporation",
            "ticker": "NVDA",
            "title": "Another company's shares fall",
            "url": "https://example.com/other",
        },
    ]
    report = preprocess_rows(rows, allow_headlines=True)
    assert len(report.documents) == 1
    assert report.unmatched_headlines == 1
    assert not report.issues


def test_html_extraction_preserves_explicit_publication_time():
    page = """<html><head>
    <meta property="article:published_time" content="2026-08-06T09:00:00-04:00">
    </head><body><article><h1>Example Harbor earnings</h1>
    <p>Example Harbor lowered annual revenue guidance after several customer
    orders shifted into the next quarter.</p>
    <p>Management said those orders were delayed rather than canceled, but
    shares declined after the announcement.</p>
    </article></body></html>"""
    report = preprocess_rows(
        [
            {
                "company": "Example Harbor",
                "title": "Example Harbor earnings",
                "url": "https://example.com/news/earnings",
                "html": page,
            }
        ]
    )
    assert not report.issues
    assert len(report.documents) == 1
    assert report.documents[0].published_at == datetime(2026, 8, 6, 13, tzinfo=UTC)
    assert report.documents[0].metadata["published_at_source"] == "html"


def test_short_or_malformed_rows_are_reported_without_stopping_other_rows():
    rows = [
        {
            "company": "Example",
            "title": "Short",
            "url": "https://example.com/a",
            "body": "too short",
        },
        {
            "company": "Example",
            "title": "Bad URL",
            "url": "javascript:bad",
            "body": "Enough words here to describe this invented story in detail.",
        },
        {
            "company": "Example",
            "title": "Good",
            "url": "https://example.com/good",
            "body": "This invented report has enough words to form one useful search passage.",
        },
    ]
    report = preprocess_rows(rows)
    assert len(report.documents) == 1
    assert [issue.row for issue in report.issues] == [1, 2]


def test_split_passages_bounds_long_unpunctuated_text():
    passages = split_passages(" ".join(["word"] * 123), max_words=40)
    assert [len(passage.split()) for passage in passages] == [40, 40, 40, 3]


def test_permitted_excerpt_is_short_attributed_and_searchable():
    page = """<html><body><article><h1>Nvidia stock report</h1>
    <p>Nvidia shares fell 2.9% on Wednesday, November 18, 2026, after the earnings
    release. The article describes how shares opened higher and then closed lower
    during the regular trading session. This paragraph is an invented test fixture
    about the timing of the stock move.</p></article></body></html>"""
    row = raw_row(page)
    assert 20 <= len(excerpt_from_html(page).split()) <= 100
    assert row["publisher"] == "TECHi"
    report = preprocess_rows([row])
    assert not report.issues
    assert len(report.documents) == 1
    doc = report.documents[0]
    assert doc.metadata["excerpt_only"] is True
    assert doc.metadata["headline_only"] is False
    assert doc.section == "Permitted news excerpt"


def test_excerpt_label_requires_article_text():
    report = preprocess_rows(
        [
            {
                "company": "NVIDIA",
                "title": "NVIDIA earnings headline",
                "source_url": "https://example.com/news",
                "excerpt_only": True,
            }
        ],
        allow_headlines=True,
    )
    assert not report.documents
    assert "excerpt_only requires article text" in str(report.issues[0])
