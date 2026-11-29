"""The retrieval contract consumed by the application."""

from dataclasses import dataclass
from typing import Protocol

from financial_evidence.models.document import FinancialDocument


@dataclass(frozen=True, slots=True)
class SearchHit:
    """A relevance-ranked passage with its score and citation record."""

    rank: int
    score: float
    document: FinancialDocument


class Retriever(Protocol):
    """Search an indexed corpus using free text."""

    def search(self, query: str, top_k: int = 10) -> list[SearchHit]: ...
