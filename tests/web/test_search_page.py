import json

import pytest
from fastapi.testclient import TestClient

from financial_evidence.config import CORPUS_VARIABLE
from financial_evidence.web.app import create_app
from financial_evidence.web.summary import EvidenceSummary, SummaryCitation


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(CORPUS_VARIABLE, raising=False)
    with TestClient(create_app()) as test_client:
        yield test_client


def test_health_and_initial_search_form(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "documents": 4,
        "issues": 0,
        "incomplete_citations": 0,
    }
    home = client.get("/")
    assert home.status_code == 200
    assert 'label for="q"' in home.text
    assert 'id="top_k"' in home.text
    assert 'id="sort"' in home.text
    assert client.get("/static/styles.css").status_code == 200
    assert client.get("/static/search.js").status_code == 200


def test_demo_jsonl_reaches_rendered_results_with_citations(client):
    response = client.get("/", params={"q": "lowered revenue guidance"})
    assert response.status_code == 200
    page = response.text
    assert "Ordered by BM25 relevance" in page
    assert "Q2 filing exhibit" in page
    assert "Q2 earnings call" in page
    assert "Shares fall following revised outlook" in page
    assert "New harbor sensor announced" not in page
    assert 'href="https://example.com/evidence/filing"' in page
    assert 'datetime="2026-08-05T16:00:00+00:00"' in page
    assert "Published" in page
    assert "Observed" in page
    assert "Invented demo passage" in page
    assert "BM25 rank 3" in page


def test_summary_appears_between_search_and_results_with_source_links(client, monkeypatch):
    monkeypatch.setattr("financial_evidence.web.app.summary_available", lambda: True)

    def fake_summary(query, hits):
        assert query == "lowered revenue guidance"
        assert hits[0].rank == 1
        return EvidenceSummary(
            "Guidance was lowered [1].",
            (
                SummaryCitation(
                    1, "Shares fall following revised outlook", "https://example.com/news"
                ),
            ),
        )

    monkeypatch.setattr("financial_evidence.web.app.generate_summary", fake_summary)
    page = client.get("/", params={"q": "lowered revenue guidance"}).text
    assert (
        page.index("</form>") < page.index("AI evidence summary") < page.index("Evidence results")
    )
    assert "Guidance was lowered [1]." in page
    assert 'href="https://example.com/news"' in page


def test_summary_failure_keeps_results_visible(client, monkeypatch):
    monkeypatch.setattr("financial_evidence.web.app.summary_available", lambda: True)

    def failing_summary(query, hits):
        raise RuntimeError("service unavailable")

    monkeypatch.setattr("financial_evidence.web.app.generate_summary", failing_summary)
    page = client.get("/", params={"q": "lowered revenue guidance"}).text
    assert "Summary unavailable for this search" in page
    assert "Q2 earnings call" in page


def test_exhausted_api_credit_has_actionable_message(client, monkeypatch):
    monkeypatch.setattr("financial_evidence.web.app.summary_available", lambda: True)

    class ExhaustedCreditError(Exception):
        body = {"error": {"code": "credit_balance_exhausted"}}

    def failing_summary(query, hits):
        raise ExhaustedCreditError()

    monkeypatch.setattr("financial_evidence.web.app.generate_summary", failing_summary)
    response = client.get("/", params={"q": "lowered revenue guidance"})
    assert response.status_code == 200
    page = response.text
    assert "OpenAI API credits are exhausted" in page
    assert "Q2 earnings call" in page


def test_chronological_view_reorders_only_the_top_k_and_keeps_original_ranks(client):
    query = {"q": "lowered revenue guidance", "top_k": 2}
    ranked = client.get("/", params=query).text
    chronological = client.get("/", params={**query, "sort": "chronological"}).text
    assert "Q2 filing exhibit" not in chronological
    assert "Oldest first" in chronological
    assert ranked.index("Shares fall following revised outlook") < ranked.index("Q2 earnings call")
    assert chronological.index("Q2 earnings call") < chronological.index(
        "Shares fall following revised outlook"
    )
    assert chronological.index("BM25 rank 2") < chronological.index("BM25 rank 1")


def test_missing_dates_and_citations_are_visible_and_content_is_escaped(tmp_path):
    path = tmp_path / "partial.jsonl"
    records = [
        {"id": "a", "contents": "Harbor <script>fiction</script>"},
        {
            "id": "b",
            "contents": "Harbor dated",
            "company": "Example Harbor",
            "source_type": "news",
            "title": "Dated evidence",
            "source_url": "https://example.com/source",
            "observed_at": "2026-08-06",
        },
    ]
    path.write_text("".join(json.dumps(record) + "\n" for record in records), encoding="utf-8")
    with TestClient(create_app([path])) as client:
        page = client.get("/", params={"q": "harbor", "sort": "chronological"}).text
        assert client.get("/health").json()["incomplete_citations"] == 1

    assert page.index("Dated evidence") < page.index("Untitled passage")
    assert "Date unavailable" in page
    assert "Source URL unavailable" in page
    assert "Some passages have incomplete citations." in page
    assert "&lt;script&gt;fiction&lt;/script&gt;" in page
    assert "<script>fiction</script>" not in page


@pytest.mark.parametrize(
    ("params", "status", "message"),
    [
        ({"q": "   "}, 200, "Enter a company or event question"),
        ({"q": "unmatchable"}, 200, "No passages match"),
        ({"q": "x" * 501}, 400, "Enter a query of 500 characters or fewer"),
        ({"q": "harbor", "top_k": 51}, 400, "Choose a result limit between 1 and 50"),
        ({"q": "harbor", "sort": "unknown"}, 400, "Choose relevance or chronological order"),
    ],
)
def test_search_feedback(client, params, status, message):
    response = client.get("/", params=params)
    assert response.status_code == status
    assert message in response.text


def test_partial_import_with_issues_keeps_search_available(tmp_path):
    with TestClient(create_app([tmp_path / "missing.jsonl", tmp_path / "absent.jsonl"])) as client:
        assert client.get("/health").status_code == 503
        assert client.get("/").status_code == 503
        assert "The corpus could not be loaded" in client.get("/").text

    valid = tmp_path / "valid.jsonl"
    valid.write_text('{"id":"a","contents":"Harbor evidence."}\n', encoding="utf-8")
    with TestClient(create_app([tmp_path / "missing.jsonl", valid])) as client:
        assert client.get("/health").json()["status"] == "degraded"
        response = client.get("/", params={"q": "harbor"})
        assert response.status_code == 200
        assert "Harbor evidence." in response.text
        assert "1 import issue." in response.text


def test_empty_corpus_is_healthy_and_has_an_empty_state(tmp_path):
    empty = tmp_path / "empty.jsonl"
    empty.touch()
    with TestClient(create_app([empty])) as client:
        assert client.get("/health").json()["documents"] == 0
        response = client.get("/", params={"q": "harbor"})
        assert response.status_code == 200
        assert "The corpus is empty" in response.text
