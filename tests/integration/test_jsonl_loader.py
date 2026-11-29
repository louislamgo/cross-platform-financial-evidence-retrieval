import os
from pathlib import Path

from financial_evidence.config import CORPUS_VARIABLE, corpus_paths, sample_path
from financial_evidence.integration.jsonl_loader import load_jsonl
from financial_evidence.models.document import SourceType


def test_samples_import_for_every_source_type():
    report = load_jsonl(sample_path(), allow_incomplete=False)
    assert set(doc.source_type for doc in report.documents) == set(SourceType)
    assert len(report.documents) == report.records_seen == 4
    assert not report.issues
    assert report.incomplete_citations == 0


def test_multiple_files_keep_first_valid_id_and_report_every_issue(tmp_path):
    first = tmp_path / "first.jsonl"
    first.write_bytes(
        b'\xef\xbb\xbf{"id":"same","contents":"first valid row"}\n'
        b"\n"
        b"{malformed}\n"
        b'{"id":"missing"}\n'
        b"\xff\n"
        b'{"id":"after","contents":"valid row after malformed input"}\n'
    )
    second = tmp_path / "second.jsonl"
    second.write_text(
        '{"id":"same","contents":"later copy"}\n'
        '{"id":"missing","contents":"first valid version of this ID"}\n',
        encoding="utf-8",
    )
    absent = tmp_path / "missing.jsonl"

    report = load_jsonl([first, absent, second])
    assert report.files_requested == 3
    assert report.records_seen == 7
    assert report.duplicates == 1
    assert report.incomplete_citations == 3
    assert [doc.id for doc in report.documents] == ["same", "after", "missing"]
    assert report.documents[0].contents == "first valid row"
    assert [(issue.path, issue.line) for issue in report.issues] == [
        (first, 3),
        (first, 4),
        (first, 5),
        (absent, None),
        (second, 1),
    ]
    assert "invalid JSON" in str(report.issues[0])
    assert "contents (missing)" in str(report.issues[1])
    assert "invalid UTF-8" in str(report.issues[2])
    assert "duplicate document ID" in str(report.issues[-1])


def test_strict_import_rejects_incomplete_record(tmp_path):
    file = tmp_path / "incomplete.jsonl"
    file.write_text('{"id":"one","contents":"Incomplete invented evidence."}\n', encoding="utf-8")
    report = load_jsonl(str(file), allow_incomplete=False)
    assert not report.documents
    assert report.issues[0].line == 1
    assert "source_url (missing)" in str(report.issues[0])


def test_environment_overrides_local_dotenv_and_default(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(CORPUS_VARIABLE, raising=False)
    assert corpus_paths() == (sample_path(),)

    (tmp_path / ".env").write_text(f"{CORPUS_VARIABLE}=example.jsonl\n", encoding="utf-8")
    assert corpus_paths() == (Path("example.jsonl"),)

    monkeypatch.setenv(CORPUS_VARIABLE, os.pathsep.join(("first.jsonl", "", "second.jsonl")))
    assert corpus_paths() == (Path("first.jsonl"), Path("second.jsonl"))

    monkeypatch.setenv(CORPUS_VARIABLE, "")
    assert corpus_paths() == ()
