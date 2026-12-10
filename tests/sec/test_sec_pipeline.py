from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from financial_evidence.collectors.sec.config import CompanyEvents, EventWindow, load_config
from financial_evidence.collectors.sec.edgar import (
    canonical_document_url,
    exhibit_documents,
    primary_document,
    select_filings,
)
from financial_evidence.collectors.sec.passages import documents_from_rows, filing_documents
from financial_evidence.integration.jsonl_loader import load_jsonl

ROOT = Path(__file__).resolve().parents[2]

FILING_HTML = """
<html><body>
<p>Item 1.</p>
<p>Item 2.</p>
<p>Item 1A.</p>
<p>PART I. FINANCIAL INFORMATION</p>
<p>Item 1. Financial Statements</p>
<p>The consolidated balance sheet, the income statement, and the notes are long enough
to pass a minimum word count. This block exists so the extractor can see a
financial-statement section and skip it. Revenue, cost, and share counts would
live here in a real filing. The fixture keeps the paragraph qualitative so the
title filter, rather than a numeric-table filter, is what removes it.</p>
<p>Item 2. Management's Discussion and Analysis of Financial Condition and Results of Operations</p>
<p>Example Harbor lowered full-year revenue guidance after shipments moved into the
following quarter. Management said demand stayed intact while delivery timing
changed. The revised outlook assumes those orders are recognized next quarter.</p>
<p>Item 2</p>
<p>Gross margin commentary stays qualitative in this invented passage. The second
half of the discussion says the orders were delayed rather than canceled by two
large customers. Inventory replenishment is expected to resume next quarter.</p>
<p>Item 7 is discussed in the annual report and this sentence is long enough that
it must stay inside the MD&A body rather than start a new section for Example
Harbor Technologies during the quarter.</p>
<p>Item 3. Quantitative and Qualitative Disclosures About Market Risk</p>
<p>Interest rate exposure is described here in enough words to form a short market
risk section for the fixture. The company does not use hedge accounting in this
invented example. A change in rates would affect interest expense on the credit
facility and the fair value of cash holdings held at quarter end.</p>
<p>PART II. OTHER INFORMATION</p>
<p>Item 1A. Risk Factors</p>
<p>Customer concentration could reduce revenue if a large buyer delays purchases.
Supply constraints could raise product costs and slow shipments to customers.
These invented risks give the fixture a risk-factor section with a stable
section label and enough words for the extractor to keep the passage.</p>
</body></html>
"""

VALID_FILING = {
    "company": "Example Harbor Technologies",
    "ticker": "EXHT",
    "event": "Q2 earnings",
    "form": "10-Q",
    "cik": "0000000001",
    "accession_number": "0000000001-26-000001",
    "filing_date": "2026-08-01",
    "report_date": "2026-06-30",
    "acceptance_datetime": "2026-08-01T16:30:00.000Z",
    "source_url": ("https://www.sec.gov/Archives/edgar/data/1/000000000126000001/exht-10q.htm"),
    "document_name": "exht-10q.htm",
    "text": FILING_HTML,
}


def test_placeholder_config_is_the_only_company_list():
    config = load_config(ROOT / "config" / "events.json")
    assert config.placeholder is True
    assert config.event_list_label() == "placeholder"
    assert [company.ticker for company in config.companies] == ["AAPL", "MSFT", "NVDA", "AMZN"]
    assert all(len(company.events) == 3 for company in config.companies)
    nvidia = config.companies[2]
    assert nvidia.events[-1].name == "Q3 FY2027 earnings"
    assert nvidia.events[-1].end.isoformat() == "2026-12-07"


def test_nvda_scope_includes_governance_8k_for_sec_only():
    company = load_config(ROOT / "config" / "nvda-q3-fy2027.json").companies[0]
    assert company.additional_sec_items == ("5.02",)
    rows = [
        _row("8-K", "2026-11-17", "0001045810-26-000088", "2.02,9.01"),
        _row("8-K", "2026-11-23", "0001045810-26-000090", "5.02,9.01"),
    ]
    earnings = select_filings(rows, company)
    filing = select_filings(rows, company, additional_8k_items=company.additional_sec_items)
    assert [item.accession_number for item in earnings] == ["0001045810-26-000088"]
    assert [item.accession_number for item in filing] == [
        "0001045810-26-000088",
        "0001045810-26-000090",
    ]


def test_extra_sec_items_reject_malformed_codes(tmp_path):
    config = tmp_path / "events.json"
    config.write_text(
        '{"companies":[{"company":"Example","ticker":"EX","cik":"1",'
        '"events":[{"name":"Q3","start":"2026-11-16","end":"2026-11-23"}],'
        '"additional_sec_items":["anything"]}]}'
    )
    with pytest.raises(ValueError, match="additional_sec_items"):
        load_config(config)


def test_select_filings_keeps_event_windows_and_earnings_8ks():
    company = CompanyEvents(
        company="Example Harbor Technologies",
        ticker="EXHT",
        cik="0000000001",
        events=(EventWindow("Q2 earnings", date(2026, 8, 1), date(2026, 8, 2)),),
    )
    rows = [
        _row("8-K", "2026-08-01", "0000000001-26-000001", "2.02,9.01"),
        _row("8-K", "2026-08-01", "0000000001-26-000002", "5.02"),
        _row("10-Q", "2026-08-02", "0000000001-26-000003", ""),
        _row("4", "2026-08-01", "0000000001-26-000004", ""),
        _row("10-K", "2026-01-15", "0000000001-26-000005", ""),
    ]
    selected = select_filings(rows, company, sec_name="EXAMPLE HARBOR")
    assert [filing.accession_number for filing in selected] == [
        "0000000001-26-000001",
        "0000000001-26-000003",
    ]
    assert selected[0].event == "Q2 earnings"
    assert selected[0].sec_name == "EXAMPLE HARBOR"


def test_canonical_document_url_uses_the_archives_path():
    assert (
        canonical_document_url("0000320193", "0000320193-26-000024", "aapl-20261102.htm")
        == "https://www.sec.gov/Archives/edgar/data/320193/000032019326000024/aapl-20261102.htm"
    )
    with pytest.raises(ValueError):
        canonical_document_url("0000320193", "0000320193-26-000024", "aapl 10q.htm")


def test_index_helpers_keep_html_exhibits_and_skip_binaries():
    index = {
        "filingDocs": {
            "format-files": {
                "files": [
                    {"type": "10-Q", "doc": "filing.htm", "desc": "10-Q"},
                    {"type": "EX-99.1", "doc": "ex99.htm", "desc": "EX-99.1"},
                    {"type": "EX-99.2", "doc": "slides.pdf", "desc": "EX-99.2"},
                    {"doc": "000-index.txt", "desc": "Complete submission text file"},
                ]
            },
            "data-files": {"files": [{"file": {"type": "XML", "doc": "instance.xml"}}]},
        }
    }
    assert primary_document(index, "10-Q")["doc"] == "filing.htm"
    exhibits, skipped = exhibit_documents(index)
    assert [item["doc"] for item in exhibits] == ["ex99.htm"]
    assert skipped == ["slides.pdf"]


def test_valid_filing_fixture_has_stable_sections_and_passes_strict_load(tmp_path):
    first = filing_documents(VALID_FILING, max_words=40, event_list="placeholder")
    second = filing_documents(VALID_FILING, max_words=40, event_list="placeholder")
    assert [document.id for document in first] == [document.id for document in second]
    assert first
    assert all(document.source_type.value == "sec_filing" for document in first)
    assert all(document.id.startswith("sec:000000000126000001:") for document in first)
    assert all(len(document.contents.split()) <= 40 for document in first)
    assert all(
        document.published_at == datetime(2026, 8, 1, 16, 30, tzinfo=UTC) for document in first
    )
    sections = {document.section for document in first}
    assert "Part I Item 2 MD&A" in sections
    assert "Part I Item 3 Market Risk" in sections
    assert "Part II Item 1A Risk Factors" in sections
    assert not any("Financial Statements" in section for section in sections)
    mda = " ".join(
        document.contents for document in first if document.section == "Part I Item 2 MD&A"
    )
    assert "lowered full-year revenue guidance" in mda
    assert "rather than canceled" in mda
    assert "must stay inside the MD&A body" in mda
    output = tmp_path / "sec.jsonl"
    output.write_text("\n".join(document.to_jsonl() for document in first) + "\n", encoding="utf-8")
    imported = load_jsonl(output, allow_incomplete=False)
    assert len(imported.documents) == len(first)
    assert not imported.issues
    assert imported.incomplete_citations == 0


def test_malformed_filing_rows_are_reported_without_dropping_the_valid_row():
    report = documents_from_rows(
        [
            {
                "company": "Example Harbor Technologies",
                "form": "10-Q",
                "accession_number": "0000000001-26-000009",
                "source_url": "https://example.com/not-a-filing",
                "text": "This blob has no item headings and cannot be split into sections.",
            },
            {
                "company": "Example Harbor Technologies",
                "form": "10-Q",
                "accession_number": "0000000001-26-000010",
                "source_url": "not a url",
                "text": FILING_HTML,
            },
            VALID_FILING,
        ],
        filing_documents,
    )
    assert [issue.label for issue in report.issues] == [
        "0000000001-26-000009",
        "0000000001-26-000010",
    ]
    assert any("no filing sections" in issue.message for issue in report.issues)
    assert report.documents
    assert all(document.company == "Example Harbor Technologies" for document in report.documents)


def _row(form: str, filed: str, accession: str, items: str) -> dict:
    return {
        "form": form,
        "filingDate": filed,
        "reportDate": "2026-06-30",
        "accessionNumber": accession,
        "acceptanceDateTime": f"{filed}T16:30:00.000Z",
        "items": items,
        "primaryDocument": "filing.htm",
        "primaryDocDescription": form,
    }
