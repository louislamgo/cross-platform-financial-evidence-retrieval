from types import SimpleNamespace

import pytest

from financial_evidence.config import sample_path
from financial_evidence.integration.jsonl_loader import load_jsonl
from financial_evidence.retrieval.bm25 import BM25Retriever
from financial_evidence.web.summary import generate_summary


class FakeClient:
    def __init__(self, output):
        self.output = output
        self.request = None
        self.responses = self

    def create(self, **kwargs):
        self.request = kwargs
        return SimpleNamespace(output_text=self.output)


@pytest.fixture
def hits():
    documents = load_jsonl([sample_path()]).documents
    return BM25Retriever(documents).search("lowered revenue guidance")


def test_summary_uses_ranked_passages_and_validated_citations(hits):
    client = FakeClient("The outlook was revised [1] and discussed in the call [2].")
    summary = generate_summary("What happened?", hits, client=client)
    assert [citation.number for citation in summary.citations] == [1, 2]
    assert all(citation.url.startswith("https://") for citation in summary.citations)
    assert "Question: What happened?" in client.request["input"]
    assert f"ID: {hits[0].document.id}" in client.request["input"]


@pytest.mark.parametrize("answer", ["An unsupported claim.", "Claim [99].", " "])
def test_summary_rejects_missing_or_unsupported_citations(hits, answer):
    with pytest.raises(ValueError, match="citations"):
        generate_summary("What happened?", hits, client=FakeClient(answer))
