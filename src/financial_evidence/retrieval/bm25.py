"""In-memory lexical search with Lucene-style BM25 scoring."""

import re
import unicodedata
from collections.abc import Iterable

from bm25s import BM25

from financial_evidence.models.document import FinancialDocument
from financial_evidence.retrieval.base import SearchHit

WORD = re.compile(r"[^\W_]+")


def tokenize(text: str) -> list[str]:
    """Normalize compatibility characters and case, then split into words."""
    return WORD.findall(unicodedata.normalize("NFKC", text).casefold())


class BM25Retriever:
    """Score each passage and break equal scores by ascending document ID."""

    def __init__(self, documents: Iterable[FinancialDocument]) -> None:
        self._documents = tuple(documents)
        tokenized = [
            tokenize(
                " ".join(
                    filter(
                        None,
                        (
                            doc.company,
                            doc.ticker,
                            doc.event,
                            doc.title,
                            doc.contents,
                        ),
                    )
                )
            )
            for doc in self._documents
        ]
        self._index: BM25 | None = None
        if any(tokenized):
            self._index = BM25(method="lucene")
            self._index.index(tokenized, show_progress=False)

    def search(self, query: str, top_k: int = 10) -> list[SearchHit]:
        tokens = tokenize(query)
        if self._index is None or not tokens or top_k <= 0:
            return []

        scores = self._index.get_scores(tokens)
        matches = [
            (float(score), doc)
            for doc, score in zip(self._documents, scores, strict=True)
            if score > 0
        ]
        matches.sort(key=lambda match: (-match[0], match[1].id))
        return [
            SearchHit(rank, score, document)
            for rank, (score, document) in enumerate(matches[:top_k], start=1)
        ]
