from datetime import UTC, datetime

from financial_evidence.collectors.sec.passages import documents_from_rows, earnings_documents
from financial_evidence.integration.jsonl_loader import load_jsonl

RELEASE_HTML = """
<html><body>
<p>EX-99.1</p>
<p>Exhibit 99.1</p>
<p>Example Harbor reports second quarter results</p>
<p>CUPERTINO, Example Harbor Technologies today announced results for the quarter
ended June 30, 2026. Revenue was $10 million and the company lowered full-year
revenue guidance after two customers delayed orders into the next quarter.</p>
<p>"We lowered revenue guidance after two customers delayed orders into the next
quarter," said Ada Lovelace, chief financial officer of Example Harbor. The
outlook now assumes those orders move rather than disappear from the backlog.</p>
<p>Net sales $10 $9 $8</p>
</body></html>
"""

VALID_EXHIBIT = {
    "company": "Example Harbor Technologies",
    "ticker": "EXHT",
    "event": "Q2 earnings",
    "form": "8-K",
    "cik": "0000000001",
    "accession_number": "0000000001-26-000008",
    "filing_date": "2026-08-01",
    "acceptance_datetime": "2026-08-01T20:30:00Z",
    "exhibit_type": "EX-99.1",
    "document_name": "ex99.htm",
    "description": "EX-99.1 press release",
    "source_url": ("https://www.sec.gov/Archives/edgar/data/1/000000000126000008/ex99.htm"),
    "text": RELEASE_HTML,
}


def test_valid_earnings_release_keeps_speaker_and_passes_strict_load(tmp_path):
    first = earnings_documents(VALID_EXHIBIT, event_list="placeholder")
    second = earnings_documents(VALID_EXHIBIT, event_list="placeholder")
    assert [document.id for document in first] == [document.id for document in second]
    assert len(first) >= 2
    assert all(document.source_type.value == "earnings_call" for document in first)
    assert all(document.section == "Exhibit 99.1 Earnings release" for document in first)
    assert all(document.id.startswith("earnings:000000000126000008:") for document in first)
    assert all(
        document.published_at == datetime(2026, 8, 1, 20, 30, tzinfo=UTC) for document in first
    )
    speakers = {document.speaker for document in first}
    assert "Ada Lovelace" in speakers
    assert None in speakers
    quoted = next(document for document in first if document.speaker == "Ada Lovelace")
    assert "lowered revenue guidance" in quoted.contents
    assert first[0].metadata["material_kind"] == "earnings_release"
    assert first[0].metadata["access"] == "sec_edgar_public_filing"
    output = tmp_path / "earnings_calls.jsonl"
    output.write_text("\n".join(document.to_jsonl() for document in first) + "\n", encoding="utf-8")
    imported = load_jsonl(output, allow_incomplete=False)
    assert len(imported.documents) == len(first)
    assert not imported.issues


def test_transcript_turns_keep_distinct_speakers():
    text = "\n\n".join(
        [
            "Ada Lovelace: We lowered revenue guidance after two customers delayed orders into the next quarter.",
            "Grace Hopper: The outlook assumes those orders move rather than disappear from the backlog entirely.",
            "Operator: The next question is about gross margin and the timing of the delayed shipments this quarter.",
            "Ada Lovelace: Gross margin commentary stays qualitative and we are not changing the cost outlook today.",
        ]
    )
    documents = earnings_documents(
        {
            **VALID_EXHIBIT,
            "text": text,
            "document_name": "transcript.htm",
            "exhibit_type": "EX-99.2",
            "description": "earnings transcript",
            "kind": "transcript",
        }
    )
    assert {document.speaker for document in documents} == {
        "Ada Lovelace",
        "Grace Hopper",
        "Operator",
    }
    assert all(document.metadata["material_kind"] == "transcript" for document in documents)
    assert all(document.section == "Exhibit 99.2 Transcript" for document in documents)


def test_prepared_remarks_filename_sets_material_kind():
    text = (
        "CFO commentary on the quarter explains the revenue change in enough words "
        "to become a passage. Operating income followed the same delayed-order pattern "
        "described in the earnings release for Example Harbor Technologies."
    )
    documents = earnings_documents(
        {
            **VALID_EXHIBIT,
            "text": text,
            "document_name": "cfocommentary.htm",
            "exhibit_type": "EX-99.2",
            "description": "CFO commentary",
        }
    )
    assert len(documents) == 1
    assert documents[0].metadata["material_kind"] == "prepared_remarks"
    assert documents[0].section == "Exhibit 99.2 Prepared remarks"
    assert documents[0].speaker is None


def test_malformed_exhibit_rows_are_reported_without_dropping_the_valid_row():
    report = documents_from_rows(
        [
            {
                "company": "Example Harbor Technologies",
                "accession_number": "0000000001-26-000011",
                "source_url": "https://example.com/empty-exhibit",
                "exhibit_type": "EX-99.1",
                "text": "EX-99.1\n\nNet sales $10 $9 $8",
            },
            {
                "company": "Example Harbor Technologies",
                "accession_number": "0000000001-26-000012",
                "source_url": "javascript:bad",
                "text": VALID_EXHIBIT["text"],
            },
            VALID_EXHIBIT,
        ],
        earnings_documents,
    )
    assert [issue.label for issue in report.issues] == [
        "0000000001-26-000011",
        "0000000001-26-000012",
    ]
    assert any("no earnings narrative" in issue.message for issue in report.issues)
    assert report.documents
    assert all(document.event == "Q2 earnings" for document in report.documents)
