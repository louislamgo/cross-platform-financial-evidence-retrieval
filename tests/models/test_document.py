from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from financial_evidence.models.document import FinancialDocument, SourceType

RECORD = {
    "id": "demo",
    "company": "Example Harbor",
    "source_type": "sec_filing",
    "contents": "An invented evidence passage.",
    "source_url": "https://example.com/filing",
}


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("id", ""),
        ("company", "  "),
        ("source_type", "newsletter"),
        ("contents", "  "),
        ("contents", 42),
        ("source_url", "javascript:alert(1)"),
        ("source_url", "https://user:pass@example.com/filing"),
        ("published_at", "tomorrow"),
        ("published_at", "1700000000"),
        ("observed_at", 1700000000),
        ("metadata", []),
        ("metadata", {"nested": [float("inf")]}),
    ],
)
def test_invalid_document_field(field, value):
    with pytest.raises(ValidationError) as error:
        FinancialDocument.model_validate({**RECORD, field: value})
    assert error.value.errors()[0]["loc"] == (field,)


def test_jsonl_round_trip_preserves_metadata_and_normalizes_timestamps():
    document = FinancialDocument.model_validate(
        {
            **RECORD,
            "ticker": "EXHT",
            "event": "Q2 earnings",
            "title": "Report",
            "published_at": "2026-08-05T12:30:00-04:00",
            "observed_at": "2026-08-06",
            "section": "Outlook",
            "speaker": "Fictional CFO",
            "metadata": {"synthetic": True, "nested": {"tags": ["outlook"]}},
        }
    )
    assert document.source_type is SourceType.SEC_FILING
    assert document.published_at == datetime(2026, 8, 5, 16, 30, tzinfo=UTC)
    assert document.observed_at == datetime(2026, 8, 6, tzinfo=UTC)
    assert document.citation_time == document.published_at
    assert FinancialDocument.from_jsonl(document.to_jsonl(), allow_incomplete=False) == document


def test_minimal_jsonl_requires_compatibility_mode():
    line = '{"id": "demo-minimal", "contents": "This invented passage is searchable."}'
    document = FinancialDocument.from_jsonl(line)
    assert (document.company, document.source_type, document.source_url) == (None, None, None)
    assert document.citation_time is None
    assert FinancialDocument.from_jsonl(document.to_jsonl()) == document
    with pytest.raises(ValidationError):
        FinancialDocument.from_jsonl(line, allow_incomplete=False)
    with pytest.raises(ValidationError):
        FinancialDocument.model_validate({"id": "demo-minimal", "contents": "Evidence."})


def test_jsonl_rejects_nonstandard_numbers_even_in_unknown_fields():
    with pytest.raises(ValueError):
        FinancialDocument.from_jsonl('{"id":"demo","contents":"Evidence.","extra":NaN}')
