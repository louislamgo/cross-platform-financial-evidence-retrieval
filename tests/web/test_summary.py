from types import SimpleNamespace

import pytest

from financial_evidence.config import sample_path
from financial_evidence.integration.jsonl_loader import load_jsonl
from financial_evidence.retrieval.bm25 import BM25Retriever
from financial_evidence.web.summary import (
    codex_signed_in_with_chatgpt,
    generate_summary,
    run_codex_summary,
    summary_available,
)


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


def test_codex_provider_uses_same_citation_validation(hits, monkeypatch):
    monkeypatch.setenv("FINANCIAL_EVIDENCE_LLM_PROVIDER", "codex")
    monkeypatch.setattr("financial_evidence.web.summary.codex_signed_in_with_chatgpt", lambda: True)
    prompts = []

    def fake_codex(prompt):
        prompts.append(prompt)
        return "The evidence discusses revised guidance [1]."

    monkeypatch.setattr("financial_evidence.web.summary.run_codex_summary", fake_codex)
    assert summary_available()
    summary = generate_summary("What happened?", hits)
    assert [citation.number for citation in summary.citations] == [1]
    assert "Question: What happened?" in prompts[0]


def test_codex_cli_runs_without_api_key_or_project_tools(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "private-key")
    monkeypatch.setattr("financial_evidence.web.summary.codex_signed_in_with_chatgpt", lambda: True)
    calls = []

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(returncode=0, stdout="Supported claim [1].\n")

    monkeypatch.setattr("financial_evidence.web.summary.subprocess.run", fake_run)
    assert run_codex_summary("Summarize this evidence") == "Supported claim [1]."
    command, kwargs = calls[0]
    assert command[:2] == ["codex", "exec"]
    assert "--ephemeral" in command
    assert "read-only" in command
    assert "features.shell_tool=false" in command
    assert kwargs["input"] == "Summarize this evidence"
    assert "OPENAI_API_KEY" not in kwargs["env"]


def test_codex_backend_requires_chatgpt_login(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "private-key")
    monkeypatch.setattr(
        "financial_evidence.web.summary.shutil.which", lambda name: "/usr/bin/codex"
    )
    calls = []

    def fake_run(command, **kwargs):
        calls.append(kwargs)
        return SimpleNamespace(returncode=0, stdout="Logged in using an API key", stderr="")

    monkeypatch.setattr("financial_evidence.web.summary.subprocess.run", fake_run)
    assert not codex_signed_in_with_chatgpt()
    assert "OPENAI_API_KEY" not in calls[0]["env"]
