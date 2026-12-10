"""Freeze benchmark inputs and evaluate the application's existing BM25 retriever."""

import argparse
import csv
import hashlib
import json
import math
import os
import platform
import subprocess
from collections import Counter
from datetime import UTC, datetime
from importlib.metadata import distributions
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from financial_evidence.integration.jsonl_loader import load_jsonl
from financial_evidence.models.document import FinancialDocument, SourceType
from financial_evidence.retrieval.bm25 import BM25Retriever

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
COMBINED_SOURCES = {SourceType.NEWS, SourceType.SEC_FILING, SourceType.EARNINGS_CALL}
QA_COLUMNS = (
    "manifest_sha256",
    "passage_id",
    "source_type",
    "exported_url",
    "material_kind",
    "field",
    "actual_value",
    "expected_value",
    "evidence_url_or_location",
    "status",
    "checked_at",
    "reviewer",
    "notes",
)


class InputFile(BaseModel):
    path: Text
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class Benchmark(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    corpus_version: Text
    kind: Literal["synthetic", "real"]
    corpus: list[InputFile] = Field(min_length=1)
    queries: InputFile
    judgments: InputFile
    cutoffs: list[int] = Field(min_length=1)
    judgment_selection: Text
    limitations: list[Text] = Field(min_length=1)

    @field_validator("cutoffs")
    @classmethod
    def positive_unique_cutoffs(cls, values: list[int]) -> list[int]:
        if any(value < 1 for value in values) or len(values) != len(set(values)):
            raise ValueError("cutoffs must be distinct positive integers")
        return sorted(values)


class Query(BaseModel):
    query_id: Text
    query: Text
    intent: Text


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_queries(path: Path) -> list[Query]:
    with path.open(encoding="utf-8-sig") as source:
        queries = [Query.model_validate_json(line) for line in source if line.strip()]
    if not queries or len({query.query_id for query in queries}) != len(queries):
        raise ValueError("queries must be nonempty and have unique query IDs")
    return queries


def read_judgments(path: Path, query_ids: set[str], passage_ids: set[str]) -> dict:
    judgments: dict[str, dict[str, int]] = {query_id: {} for query_id in query_ids}
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source, delimiter="\t")
        columns = reader.fieldnames or []
        if len(columns) != len(set(columns)):
            raise ValueError("judgments header contains duplicate column names")
        if not {"query_id", "passage_id", "relevance", "reason"} <= set(columns):
            raise ValueError("judgments require query_id, passage_id, relevance, reason columns")
        for row in reader:
            line = reader.line_num
            if None in row:
                raise ValueError(f"judgments line {line}: more fields than header columns")
            query_id, passage_id = row["query_id"], row["passage_id"]
            if query_id not in query_ids or passage_id not in passage_ids:
                raise ValueError(f"judgments line {line}: unknown query or passage ID")
            if passage_id in judgments[query_id]:
                raise ValueError(f"judgments line {line}: duplicate query/passage pair")
            if row["relevance"] not in {"0", "1", "2"} or not (row["reason"] or "").strip():
                raise ValueError(f"judgments line {line}: expected grade 0/1/2 and a reason")
            judgments[query_id][passage_id] = int(row["relevance"])
    if any(not values for values in judgments.values()):
        raise ValueError("each query needs at least one judgment")
    return judgments


def metrics(ranked_ids: list[str], judgments: dict[str, int], k: int) -> dict:
    """Missing ranks count as nonrelevant; unjudged returned passages are errors."""
    if k < 1:
        raise ValueError("k must be positive")
    grades = []
    for passage_id in ranked_ids[:k]:
        if passage_id not in judgments:
            raise ValueError(f"unjudged result: {passage_id}")
        grades.append(judgments[passage_id])

    def dcg(values: list[int]) -> float:
        return sum((2**grade - 1) / math.log2(rank + 1) for rank, grade in enumerate(values, 1))

    ideal = dcg(sorted(judgments.values(), reverse=True)[:k])
    return {
        "precision": sum(grade > 0 for grade in grades) / k,
        "ndcg": dcg(grades) / ideal if ideal else None,
    }


def source_coverage(hits: list, k: int, available_source_count: int) -> float:
    """Fraction of corpus source types represented in the first K matches."""
    if available_source_count < 1:
        raise ValueError("source coverage needs an available source type")
    return len({hit.document.source_type.value for hit in hits[:k]}) / available_source_count


def aggregate_scores(rows: list[dict], cutoffs: list[int]) -> dict[str, dict]:
    aggregate = {}
    for k in cutoffs:
        selected = [row for row in rows if row["k"] == k]
        ndcgs = [row["ndcg"] for row in selected if row["ndcg"] is not None]
        aggregate[str(k)] = {
            "precision": sum(row["precision"] for row in selected) / len(selected),
            "ndcg": sum(ndcgs) / len(ndcgs) if ndcgs else None,
            "source_coverage": sum(row["source_coverage"] for row in selected) / len(selected),
            "precision_queries": len(selected),
            "ndcg_queries": len(ndcgs),
        }
    return aggregate


def checked_inputs(manifest: Benchmark, base: Path):
    """Validate every fingerprint, strict corpus import, and judgment reference."""
    for item in [*manifest.corpus, manifest.queries, manifest.judgments]:
        if digest(base / item.path) != item.sha256:
            raise ValueError(
                f"SHA-256 mismatch: {item.path}; restore inputs or freeze a new version"
            )
    paths = [base / item.path for item in manifest.corpus]
    report = load_jsonl(paths, allow_incomplete=False)
    if report.issues:
        raise ValueError("strict corpus validation failed:\n" + "\n".join(map(str, report.issues)))
    if not report.documents:
        raise ValueError("corpus must contain at least one passage")
    queries = read_queries(base / manifest.queries.path)
    judgments = read_judgments(
        base / manifest.judgments.path,
        {query.query_id for query in queries},
        {document.id for document in report.documents},
    )
    return report, queries, judgments


def freeze(
    output: Path,
    *,
    corpus: list[Path],
    queries: Path,
    judgments: Path,
    corpus_version: str,
    kind: str,
    cutoffs: list[int],
    judgment_selection: str,
    limitations: list[str],
) -> Benchmark:
    def reference(path: Path) -> InputFile:
        return InputFile(
            path=os.path.relpath(path.resolve(), output.parent.resolve()), sha256=digest(path)
        )

    manifest = Benchmark(
        corpus_version=corpus_version,
        kind=kind,
        corpus=[reference(path) for path in corpus],
        queries=reference(queries),
        judgments=reference(judgments),
        cutoffs=cutoffs,
        judgment_selection=judgment_selection,
        limitations=limitations,
    )
    checked_inputs(manifest, output.parent)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as target:
        target.write(manifest.model_dump_json(indent=2) + "\n")
    return manifest


def code_provenance() -> dict:
    root = Path(__file__).resolve().parents[2]
    try:
        commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=root, text=True, stderr=subprocess.DEVNULL
        ).strip()
        dirty = bool(
            subprocess.check_output(
                ["git", "status", "--porcelain"], cwd=root, text=True, stderr=subprocess.DEVNULL
            ).strip()
        )
    except (OSError, subprocess.CalledProcessError):
        commit, dirty = None, None
    # A dirty checkout's commit alone is insufficient; fingerprint the Python source too.
    package = Path(__file__).resolve().parent
    sources = {
        str(path.relative_to(package)): digest(path) for path in sorted(package.rglob("*.py"))
    }
    return {"git_commit": commit, "working_tree_dirty": dirty, "package_source_sha256": sources}


def citation_sample(documents: tuple[FinancialDocument, ...]) -> list[FinancialDocument]:
    """First five IDs per source, every licensed excerpt, and date edge cases."""
    ordered = sorted(documents, key=lambda doc: doc.id)
    counts = Counter()
    selected = {}
    for doc in ordered:
        if counts[doc.source_type] < 5:
            selected[doc.id] = doc
            counts[doc.source_type] += 1
        if doc.source_type == SourceType.NEWS and doc.metadata.get("excerpt_only") is True:
            selected[doc.id] = doc
    for qualifies in (
        lambda doc: (
            doc.source_type == SourceType.NEWS and doc.metadata.get("headline_only") is True
        ),
        lambda doc: doc.published_at is None and doc.observed_at is not None,
    ):
        if not any(qualifies(doc) for doc in selected.values()):
            extra = next((doc for doc in ordered if qualifies(doc)), None)
            if extra:
                selected[extra.id] = extra
    return sorted(selected.values(), key=lambda doc: (doc.source_type, doc.id))


def write_citation_sheet(path: Path, sample: list[FinancialDocument], manifest_hash: str) -> None:
    with path.open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=QA_COLUMNS, delimiter="\t")
        writer.writeheader()
        for doc in sample:
            for field in ("source_url", "source_type", "displayed_date"):
                writer.writerow(
                    {
                        "manifest_sha256": manifest_hash,
                        "passage_id": doc.id,
                        "source_type": doc.source_type.value,
                        "exported_url": doc.source_url,
                        "material_kind": doc.metadata.get("material_kind", ""),
                        "field": field,
                        "status": "pending",
                    }
                )


def render_report(result: dict) -> str:
    corpus, coverage = result["corpus"], result["judgment_coverage"]
    lines = [
        f"# BM25 evaluation: {result['manifest']['corpus_version']}",
        "",
        f"Benchmark kind: **{result['manifest']['kind']}**. Generated: {result['generated_at']}.",
        "",
        f"Passages: {corpus['passages']}; queries: {result['query_count']}; "
        f"judged pairs: {coverage['judged_pairs']}/{coverage['possible_pairs']}.",
        f"Source counts: `{json.dumps(corpus['source_counts'], sort_keys=True)}`.",
        f"Synthetic passages: {corpus['synthetic_passages']}; "
        f"headline-only passages: {corpus['headline_only_passages']}; "
        f"excerpt-only passages: {corpus['excerpt_only_passages']}.",
        f"Returned results judged at max K: {coverage['retrieved_judged']}/"
        f"{coverage['retrieved']} (ratio: {coverage['retrieved_fraction']}).",
        "",
        "| K | Mean Precision@K | Mean nDCG@K | Mean source coverage@K | Queries with defined nDCG |",
        "| --- | --- | --- | --- | --- |",
    ]
    warnings = []
    if result["manifest"]["kind"] == "real":
        if corpus["missing_combined_sources"]:
            warnings.append(
                "Missing combined-corpus sources: " + ", ".join(corpus["missing_combined_sources"])
            )
        if corpus["placeholder_event_passages"]:
            warnings.append(
                f"{corpus['placeholder_event_passages']} passages use placeholder event windows."
            )
        if corpus["synthetic_passages"]:
            warnings.append(
                f"{corpus['synthetic_passages']} passages are marked synthetic in this real run."
            )
    for k, row in result["aggregate"].items():
        ndcg = "N/A" if row["ndcg"] is None else f"{row['ndcg']:.6f}"
        lines.append(
            f"| {k} | {row['precision']:.6f} | {ndcg} | "
            f"{row['source_coverage']:.6f} | {row['ndcg_queries']} |"
        )
    lines += [
        "",
        "Precision counts grades 1 and 2 as relevant and always divides by K. "
        "nDCG uses gain 2^grade - 1 and log2(rank + 1) discount; its ideal ranking "
        "uses all judged passages for that query. Undefined nDCG is excluded from its mean.",
        "",
        "Unjudged returned results cause an error. Other unjudged passages remain unknown; "
        "partial judgments can miss relevant evidence and change the ideal ranking.",
        "Source coverage@K is the number of distinct source types in the first K "
        "results divided by the number of source types in the corpus.",
        "",
        "## Single-source BM25 baselines",
        "",
        "Each baseline indexes only one source type but uses the same queries, "
        "judgments, cutoffs, and fixed-K denominator as the combined search.",
        "",
        "| Source | K | Mean Precision@K | Mean nDCG@K | Mean source coverage@K |",
        "| --- | --- | --- | --- | --- |",
    ]
    for source, cutoffs in sorted(result["single_source_baselines"].items()):
        for k, row in cutoffs.items():
            ndcg = "N/A" if row["ndcg"] is None else f"{row['ndcg']:.6f}"
            lines.append(
                f"| {source} | {k} | {row['precision']:.6f} | {ndcg} | "
                f"{row['source_coverage']:.6f} |"
            )
    lines += [
        "",
        f"Judgment selection: {result['manifest']['judgment_selection']}",
        "",
        "## Limitations and pending citation QA",
        "",
        *[f"- {item}" for item in result["manifest"]["limitations"]],
        *[f"- {message}" for message in warnings],
        f"- Earnings material kinds in the export: `{json.dumps(corpus['earnings_material_kinds'], sort_keys=True)}`.",
        f"- Manual citation sample: {result['citation_sample_counts']}. "
        "Complete citation_qa.tsv against the search page and original sources.",
        "",
        "## Reproduction",
        "",
        "Use the frozen manifest and inputs identified by SHA-256 in summary.json. "
        "Run the command in evaluation/README.md with a new output directory. "
        "summary.json records Python, package versions, the Git commit, dirty status, "
        "and package source hashes. A dirty checkout requires sharing those code changes too.",
        "",
        "Per-query metrics: per_query.tsv and baseline_per_query.tsv. "
        "Ranked passages and grades: rankings.jsonl.",
        "",
    ]
    return "\n".join(lines)


def evaluate(manifest_path: Path, output: Path) -> dict:
    manifest = Benchmark.model_validate_json(manifest_path.read_text(encoding="utf-8"))
    report, queries, judgments = checked_inputs(manifest, manifest_path.parent)
    retriever = BM25Retriever(report.documents)
    source_types = sorted({doc.source_type.value for doc in report.documents})
    baselines = {
        source: BM25Retriever([doc for doc in report.documents if doc.source_type.value == source])
        for source in source_types
    }
    per_query, baseline_per_query, rankings = [], [], []
    for query in queries:
        hits = retriever.search(query.query, top_k=max(manifest.cutoffs))
        ranked_ids = [hit.document.id for hit in hits]
        for k in manifest.cutoffs:
            try:
                scores = metrics(ranked_ids, judgments[query.query_id], k)
            except ValueError as error:
                raise ValueError(f"{query.query_id}: {error}") from error
            per_query.append(
                {
                    "query_id": query.query_id,
                    "k": k,
                    **scores,
                    "source_coverage": source_coverage(hits, k, len(source_types)),
                }
            )
        for source, baseline in baselines.items():
            baseline_hits = baseline.search(query.query, top_k=max(manifest.cutoffs))
            baseline_ids = [hit.document.id for hit in baseline_hits]
            for k in manifest.cutoffs:
                try:
                    scores = metrics(baseline_ids, judgments[query.query_id], k)
                except ValueError as error:
                    raise ValueError(f"{query.query_id} {source} baseline: {error}") from error
                baseline_per_query.append(
                    {
                        "source_type": source,
                        "query_id": query.query_id,
                        "k": k,
                        **scores,
                        "source_coverage": source_coverage(baseline_hits, k, len(source_types)),
                    }
                )
        rankings.append(
            {
                **query.model_dump(),
                "hits": [
                    {
                        "rank": hit.rank,
                        "passage_id": hit.document.id,
                        "score": hit.score,
                        "relevance": judgments[query.query_id][hit.document.id],
                    }
                    for hit in hits
                ],
            }
        )
    aggregate = aggregate_scores(per_query, manifest.cutoffs)
    baseline_aggregate = {
        source: aggregate_scores(
            [row for row in baseline_per_query if row["source_type"] == source], manifest.cutoffs
        )
        for source in source_types
    }
    judged_pairs = sum(len(values) for values in judgments.values())
    possible_pairs = len(queries) * len(report.documents)
    retrieved = sum(len(row["hits"]) for row in rankings)
    source_counts = Counter(doc.source_type.value for doc in report.documents)
    earnings_kinds = Counter()
    for doc in report.documents:
        if doc.source_type == SourceType.EARNINGS_CALL:
            kind = doc.metadata.get("material_kind")
            earnings_kinds[kind if isinstance(kind, str) and kind else "unspecified"] += 1
    sample = citation_sample(report.documents)
    result = {
        "generated_at": datetime.now(UTC).isoformat(),
        "manifest": manifest.model_dump(),
        "manifest_sha256": digest(manifest_path),
        "environment": {
            "python": platform.python_version(),
            "packages": dict(
                sorted((dist.metadata["Name"], dist.version) for dist in distributions())
            ),
        },
        "code": code_provenance(),
        "corpus": {
            "passages": len(report.documents),
            "source_counts": dict(source_counts),
            "missing_combined_sources": sorted(COMBINED_SOURCES.difference(source_counts)),
            "placeholder_event_passages": sum(
                doc.metadata.get("event_list") == "placeholder" for doc in report.documents
            ),
            "earnings_material_kinds": dict(earnings_kinds),
            "synthetic_passages": sum(
                doc.metadata.get("synthetic") is True for doc in report.documents
            ),
            "headline_only_passages": sum(
                doc.metadata.get("headline_only") is True for doc in report.documents
            ),
            "excerpt_only_passages": sum(
                doc.metadata.get("excerpt_only") is True for doc in report.documents
            ),
        },
        "query_count": len(queries),
        "citation_sample_counts": dict(Counter(doc.source_type.value for doc in sample)),
        "judgment_coverage": {
            "judged_pairs": judged_pairs,
            "possible_pairs": possible_pairs,
            "corpus_fraction": judged_pairs / possible_pairs,
            "retrieved": retrieved,
            "retrieved_judged": retrieved,
            "retrieved_fraction": 1.0 if retrieved else None,
            "per_query": {
                query.query_id: {
                    "judged": len(judgments[query.query_id]),
                    "relevant": sum(grade > 0 for grade in judgments[query.query_id].values()),
                }
                for query in queries
            },
        },
        "aggregate": aggregate,
        "single_source_baselines": baseline_aggregate,
    }
    # Validate and score everything before creating outputs; never overwrite an old run.
    output.mkdir(parents=True, exist_ok=False)
    write_citation_sheet(output / "citation_qa.tsv", sample, result["manifest_sha256"])
    (output / "summary.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    (output / "report.md").write_text(render_report(result), encoding="utf-8")
    (output / "rankings.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rankings), encoding="utf-8"
    )
    with (output / "per_query.tsv").open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(
            target,
            fieldnames=["query_id", "k", "precision", "ndcg", "source_coverage"],
            delimiter="\t",
        )
        writer.writeheader()
        writer.writerows(per_query)
    with (output / "baseline_per_query.tsv").open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(
            target,
            fieldnames=["source_type", "query_id", "k", "precision", "ndcg", "source_coverage"],
            delimiter="\t",
        )
        writer.writeheader()
        writer.writerows(baseline_per_query)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    freeze_parser = commands.add_parser("freeze", help="validate and fingerprint benchmark inputs")
    freeze_parser.add_argument("--output", type=Path, required=True)
    freeze_parser.add_argument("--corpus", type=Path, nargs="+", required=True)
    freeze_parser.add_argument("--queries", type=Path, required=True)
    freeze_parser.add_argument("--judgments", type=Path, required=True)
    freeze_parser.add_argument("--corpus-version", required=True)
    freeze_parser.add_argument("--kind", choices=["synthetic", "real"], required=True)
    freeze_parser.add_argument("--cutoffs", type=int, nargs="+", required=True)
    freeze_parser.add_argument("--judgment-selection", required=True)
    freeze_parser.add_argument("--limitation", action="append", required=True, dest="limitations")
    run_parser = commands.add_parser("run", help="verify frozen inputs and evaluate BM25")
    run_parser.add_argument("--manifest", type=Path, required=True)
    run_parser.add_argument("--output", type=Path, required=True)
    args = vars(parser.parse_args())
    command = args.pop("command")
    try:
        if command == "freeze":
            freeze(**args)
            print(f"Frozen benchmark: {args['output']}")
        else:
            result = evaluate(args["manifest"], args["output"])
            print(json.dumps(result["aggregate"], indent=2))
            print(f"Report: {args['output'] / 'report.md'}")
    except (OSError, ValueError) as error:
        parser.exit(1, f"error: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
