import csv
import json
import math
import subprocess
import sys
from pathlib import Path

import pytest

from financial_evidence.evaluation import citation_sample, evaluate, freeze, metrics, read_judgments
from financial_evidence.models.document import FinancialDocument

ROOT = Path(__file__).resolve().parents[2]


def test_metrics_use_fixed_k_and_all_judgments_for_ideal_ranking():
    # The best passage was missed: the ideal must still include it.
    judgments = {"best": 2, "partial": 1, "irrelevant": 0}
    scores = metrics(["irrelevant", "partial"], judgments, 3)
    assert scores["precision"] == pytest.approx(1 / 3)
    assert scores["ndcg"] == pytest.approx((1 / math.log2(3)) / (3 + 1 / math.log2(3)))
    assert metrics(["best", "partial", "irrelevant"], judgments, 3)["ndcg"] == 1


def test_empty_results_and_no_relevant_judgments_have_explicit_semantics():
    assert metrics([], {"a": 2}, 5) == {"precision": 0, "ndcg": 0}
    assert metrics(["a"], {"a": 0}, 5) == {"precision": 0, "ndcg": None}
    with pytest.raises(ValueError, match="unjudged result: missing"):
        metrics(["missing"], {"a": 2}, 5)
    with pytest.raises(ValueError, match="positive"):
        metrics([], {"a": 2}, 0)


@pytest.fixture
def frozen(tmp_path):
    files = {
        "corpus.jsonl": ROOT / "data/samples/demo.jsonl",
        "queries.jsonl": ROOT / "evaluation/queries/demo.jsonl",
        "judgments.tsv": ROOT / "evaluation/judgments/demo.tsv",
    }
    for name, source in files.items():
        (tmp_path / name).write_bytes(source.read_bytes())
    manifest = tmp_path / "manifest.json"
    freeze(
        manifest,
        corpus=[tmp_path / "corpus.jsonl"],
        queries=tmp_path / "queries.jsonl",
        judgments=tmp_path / "judgments.tsv",
        corpus_version="test-demo-v1",
        kind="synthetic",
        cutoffs=[1, 3, 5],
        judgment_selection="All query-passage pairs.",
        limitations=["Invented input; draft judgments."],
    )
    return manifest


def refreeze_hash(manifest, key, input_path):
    from financial_evidence.evaluation import digest

    data = json.loads(manifest.read_text())
    reference = data[key][0] if key == "corpus" else data[key]
    reference["sha256"] = digest(input_path)
    manifest.write_text(json.dumps(data))


def test_demo_runs_existing_bm25_and_reproduces_metrics(frozen, tmp_path):
    first = evaluate(frozen, tmp_path / "first")
    second = evaluate(frozen, tmp_path / "second")
    assert first["aggregate"] == second["aggregate"]
    assert first["query_count"] == 5
    assert first["corpus"]["passages"] == 4
    assert first["corpus"]["synthetic_passages"] == 4
    assert first["judgment_coverage"]["judged_pairs"] == 20
    assert first["judgment_coverage"]["corpus_fraction"] == 1
    assert first["judgment_coverage"]["retrieved_fraction"] == 1
    # q003 and q005 each miss the relevant filing, whose wording differs.
    assert first["aggregate"]["5"]["precision"] == pytest.approx((3 + 3 + 2 + 1 + 2) / 25)
    assert set(first["single_source_baselines"]) == {
        "news",
        "sec_filing",
        "earnings_call",
        "company_announcement",
    }
    assert all(
        0 <= row["source_coverage"] <= 0.25
        for baseline in first["single_source_baselines"].values()
        for row in baseline.values()
    )
    assert first["aggregate"]["5"]["source_coverage"] > 0.25
    assert (tmp_path / "first/baseline_per_query.tsv").is_file()
    assert "Single-source BM25 baselines" in (tmp_path / "first/report.md").read_text()
    assert (tmp_path / "first/per_query.tsv").read_bytes() == (
        tmp_path / "second/per_query.tsv"
    ).read_bytes()
    rankings = [
        json.loads(line) for line in (tmp_path / "first/rankings.jsonl").read_text().splitlines()
    ]
    assert [hit["passage_id"] for hit in rankings[0]["hits"]] == [
        "demo-news",
        "demo-earnings",
        "demo-filing",
    ]
    assert "synthetic" in (tmp_path / "first/report.md").read_text()
    assert first["code"]["package_source_sha256"]["retrieval/bm25.py"]
    with pytest.raises(FileExistsError):
        evaluate(frozen, tmp_path / "first")


@pytest.mark.parametrize("filename", ["corpus.jsonl", "queries.jsonl", "judgments.tsv"])
def test_changed_input_is_rejected_before_writing_results(frozen, tmp_path, filename):
    path = tmp_path / filename
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        evaluate(frozen, tmp_path / "output")
    assert not (tmp_path / "output").exists()


def test_missing_top_k_judgment_is_not_silently_scored_as_zero(frozen, tmp_path):
    path = tmp_path / "judgments.tsv"
    lines = path.read_text().splitlines()
    path.write_text(
        "\n".join(line for line in lines if not line.startswith("demo-q001\tdemo-news\t")) + "\n"
    )
    refreeze_hash(frozen, "judgments", path)
    with pytest.raises(ValueError, match="demo-q001: unjudged result: demo-news"):
        evaluate(frozen, tmp_path / "output")
    assert not (tmp_path / "output").exists()


def test_duplicate_corpus_ids_fail_strict_validation(frozen, tmp_path):
    path = tmp_path / "corpus.jsonl"
    path.write_text(path.read_text() + path.read_text().splitlines()[0] + "\n")
    refreeze_hash(frozen, "corpus", path)
    with pytest.raises(ValueError, match="duplicate document ID"):
        evaluate(frozen, tmp_path / "output")


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ("q\tunknown\t2\tReason\n", "unknown query or passage"),
        ("q\ta\t3\tReason\n", "grade 0/1/2"),
        ("q\ta\t2\tReason\nq\ta\t1\tReason\n", "duplicate"),
        ("", "at least one judgment"),
    ],
)
def test_invalid_judgments_are_rejected(tmp_path, rows, message):
    path = tmp_path / "bad.tsv"
    path.write_text("query_id\tpassage_id\trelevance\treason\n" + rows)
    with pytest.raises(ValueError, match=message):
        read_judgments(path, {"q"}, {"a"})


@pytest.mark.parametrize(
    ("table", "message"),
    [
        (
            "query_id\tpassage_id\trelevance\trelevance\treason\nq\ta\t2\t0\tEvidence\n",
            "duplicate column",
        ),
        (
            "query_id\tpassage_id\trelevance\treason\nq\ta\t2\tPartial\treason\n",
            "line 2: more fields",
        ),
    ],
)
def test_ambiguous_judgment_columns_are_rejected(tmp_path, table, message):
    path = tmp_path / "judgments.tsv"
    path.write_text(table)
    with pytest.raises(ValueError, match=message):
        read_judgments(path, {"q"}, {"a"})


def test_undefined_ndcg_is_excluded_from_aggregate(frozen, tmp_path):
    path = tmp_path / "judgments.tsv"
    lines = path.read_text().splitlines()
    path.write_text(
        "\n".join(
            "\t".join([*line.split("\t")[:2], "0", line.split("\t")[3]])
            if line.startswith("demo-q001\t")
            else line
            for line in lines
        )
        + "\n"
    )
    refreeze_hash(frozen, "judgments", path)
    result = evaluate(frozen, tmp_path / "output")
    assert result["aggregate"]["5"]["precision_queries"] == 5
    assert result["aggregate"]["5"]["ndcg_queries"] == 4


def test_documented_cli_works_from_another_directory(frozen, tmp_path):
    completed = subprocess.run(
        [
            sys.executable,
            str(ROOT / "evaluation/scripts/evaluate.py"),
            "run",
            "--manifest",
            str(frozen),
            "--output",
            str(tmp_path / "cli"),
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr
    assert (tmp_path / "cli/summary.json").is_file()


def test_partial_three_file_handoff_exposes_missing_source_and_pending_qa(tmp_path):
    news, sec, earnings = [tmp_path / f"{name}.jsonl" for name in ("news", "sec", "earnings_calls")]
    news.write_bytes(b"")
    for path, source, meta in (
        (sec, "sec_filing", {}),
        (earnings, "earnings_call", {"material_kind": "earnings_release"}),
    ):
        row = {
            "id": source,
            "company": "Fixture",
            "contents": "guidance",
            "source_type": source,
            "source_url": f"https://example.com/{source}",
            "metadata": {**meta, "event_list": "placeholder"},
        }
        path.write_text(json.dumps(row) + "\n")
    queries, judgments = tmp_path / "queries.jsonl", tmp_path / "judgments.tsv"
    queries.write_text(
        '{"query_id":"q","query":"guidance","intent":"Find\u2028guidance"}\n', encoding="utf-8-sig"
    )
    judgments.write_text(
        "query_id\tpassage_id\trelevance\treason\nq\tsec_filing\t2\tDirect\nq\tearnings_call\t1\tBackground\n",
        encoding="utf-8-sig",
    )
    manifest = tmp_path / "partial.json"
    freeze(
        manifest,
        corpus=[news, sec, earnings],
        queries=queries,
        judgments=judgments,
        corpus_version="pilot",
        kind="real",
        cutoffs=[2],
        judgment_selection="All pairs",
        limitations=["Two available sources"],
    )
    output = tmp_path / "run"
    result = evaluate(manifest, output)
    assert result["aggregate"]["2"]["precision"] == 1.0
    assert result["corpus"]["earnings_material_kinds"] == {"earnings_release": 1}
    assert result["corpus"]["placeholder_event_passages"] == 2
    assert "Missing combined-corpus sources: news" in (output / "report.md").read_text()
    with (output / "citation_qa.tsv").open() as stream:
        reader = csv.DictReader(stream, delimiter="\t")
        assert reader.fieldnames == (
            ROOT / "evaluation/citation_qa_template.tsv"
        ).read_text().strip().split("\t")
        rows = list(reader)
    assert len(rows) == 6
    assert {(r["passage_id"], r["field"]) for r in rows} == {
        (source, field)
        for source in ("sec_filing", "earnings_call")
        for field in ("source_url", "source_type", "displayed_date")
    }
    assert all(
        r["manifest_sha256"] == result["manifest_sha256"] and r["status"] == "pending" for r in rows
    )
    assert all(not r["actual_value"] and not r["expected_value"] for r in rows)


def test_qa_sampling_reproducibly_includes_cases_outside_first_five():
    rows = [
        FinancialDocument(
            id=str(i),
            company="Fixture",
            source_type="news",
            contents="Test",
            source_url="https://example.com",
            observed_at="2026-12-01" if i == 8 else None,
            metadata={"headline_only": i == 7, "excerpt_only": i in {6, 9}},
        )
        for i in range(10)
    ]
    expected = ["0", "1", "2", "3", "4", "6", "7", "8", "9"]
    assert [doc.id for doc in citation_sample(tuple(reversed(rows)))] == expected
    assert [doc.id for doc in citation_sample(tuple(rows))] == expected
