"""Keep local credentials out of the automated test suite."""

import pytest


@pytest.fixture(autouse=True)
def disable_live_llm_requests(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("FINANCIAL_EVIDENCE_LLM_PROVIDER", "openai")
