import json

from financial_evidence.models.document import FinancialDocument
from financial_evidence.retrieval.bm25 import BM25Retriever


def document(id_: str, contents: str) -> FinancialDocument:
    return FinancialDocument.from_jsonl(json.dumps({"id": id_, "contents": contents}))


def test_results_rank_matching_passages_and_keep_source_fields():
    strong = FinancialDocument(
        id="first",
        company="Example Harbor",
        ticker="EXHT",
        source_type="sec_filing",
        contents="Revenue guidance guidance",
        source_url="https://example.com/filing",
    )
    weak = document("second", "guidance")
    unrelated = document("third", "woods")
    retriever = BM25Retriever([weak, strong, unrelated])

    hits = retriever.search("ＥＸＨＴ, GUIDANCE!", top_k=5)
    assert [hit.document.id for hit in hits] == ["first", "second"]
    assert [hit.rank for hit in hits] == [1, 2]
    assert hits[0].score > hits[1].score > 0
    assert hits[0].document is strong
    assert hits[0].document.source_url == "https://example.com/filing"
    assert hits[0].document.contents == "Revenue guidance guidance"
    assert retriever.search("EXHT guidance", top_k=1) == hits[:1]
    assert retriever.search("guidance", top_k=0) == []


def test_equal_scores_use_document_id_to_break_ties():
    retriever = BM25Retriever([document("b", "revenue"), document("a", "revenue")])
    assert [hit.document.id for hit in retriever.search("revenue", 1)] == ["a"]


def test_empty_inputs_and_no_matching_terms():
    assert BM25Retriever([]).search("revenue") == []
    assert BM25Retriever([document("punctuation", "...")]).search("revenue") == []
    retriever = BM25Retriever([document("evidence", "revenue")])
    for query in ("", "  ", "?!", "unrelated"):
        assert retriever.search(query) == []
