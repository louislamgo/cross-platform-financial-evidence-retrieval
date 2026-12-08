from financial_evidence.collectors.sec.passages import earnings_documents, filing_documents
from financial_evidence.integration.jsonl_loader import load_jsonl
from tests.sec.test_sec_pipeline import VALID_FILING
from tests.transcripts.test_earnings_pipeline import VALID_EXHIBIT


def test_sec_and_earnings_exports_pass_strict_validation_together(tmp_path):
    filings = filing_documents(VALID_FILING, event_list="placeholder")
    earnings = earnings_documents(VALID_EXHIBIT, event_list="placeholder")
    sec_path = tmp_path / "sec.jsonl"
    earnings_path = tmp_path / "earnings_calls.jsonl"
    sec_path.write_text(
        "\n".join(document.to_jsonl() for document in filings) + "\n", encoding="utf-8"
    )
    earnings_path.write_text(
        "\n".join(document.to_jsonl() for document in earnings) + "\n", encoding="utf-8"
    )
    imported = load_jsonl((sec_path, earnings_path), allow_incomplete=False)
    assert not imported.issues
    assert imported.duplicates == 0
    assert imported.incomplete_citations == 0
    assert len(imported.documents) == len(filings) + len(earnings)
    kinds = {document.source_type.value for document in imported.documents}
    assert kinds == {"sec_filing", "earnings_call"}
    assert len({document.id for document in imported.documents}) == len(imported.documents)
