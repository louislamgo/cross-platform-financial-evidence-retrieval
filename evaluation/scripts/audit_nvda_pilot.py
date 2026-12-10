"""Check the NVIDIA pilot's citation sample against publisher pages and SEC cache.

This is a reproducible, automated spot check, not independent human review.
"""

import argparse
import csv
import hashlib
import html
import json
import os
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from financial_evidence.evaluation import QA_COLUMNS, Benchmark, checked_inputs
from financial_evidence.web.app import create_app

SEC_ACCEPTANCE = ZoneInfo("America/New_York")
LABELS = {
    "news": "News",
    "sec_filing": "SEC filing",
    "earnings_release": "Earnings release",
    "prepared_remarks": "CFO prepared remarks",
    "supplement": "Earnings supplement",
    "transcript": "Earnings call",
}


def cached_bytes(cache: Path, url: str) -> bytes:
    name = url.rstrip("/").split("/")[-1].split("?")[0]
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", name)[:80] or "body"
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:20]
    return (cache / digest[:2] / f"{digest}-{safe}").read_bytes()


def visible_words(markup: str) -> str:
    plain = html.unescape(re.sub(r"<[^>]*>", " ", markup))
    return " ".join(re.findall(r"[a-z0-9]+", plain.lower()))


def content_matches(contents: str, page: str) -> bool:
    words = re.findall(r"[a-z0-9]+", contents.lower())
    source = visible_words(page)
    if len(words) < 8:
        return " ".join(words) in source
    # SEC exhibit tables can join adjacent cells during passage extraction.
    # Check multiple surviving windows across the passage instead of its prefix.
    matches = sum(
        " ".join(words[start : start + 8]) in source for start in range(0, len(words) - 7, 4)
    )
    return matches >= (1 if len(words) <= 16 else 2)


def publisher_time(page: str) -> datetime:
    match = re.search(r'"datePublished":"([^"\\]+)', page)
    if not match:
        match = re.search(r'article:published_time" content="([^"]+)', page)
    if not match:
        raise ValueError("publisher time not found in live page metadata")
    value = datetime.fromisoformat(match.group(1).replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise ValueError("publisher time has no timezone")
    return value.astimezone(UTC)


def card_for(document: dict) -> str:
    # Isolate the passage so the live HTTP route must render its citation card.
    with tempfile.TemporaryDirectory() as temporary:
        corpus = Path(temporary) / "one.jsonl"
        corpus.write_text(json.dumps(document) + "\n", encoding="utf-8")
        query = " ".join(re.findall(r"[A-Za-z0-9]+", document["contents"])[:8])
        with TestClient(create_app(files=[corpus])) as client:
            response = client.get("/", params={"q": query, "top_k": 1})
        if response.status_code != 200:
            raise ValueError(f"search route returned HTTP {response.status_code}")
        match = re.search(r"<article>(.*?)</article>", response.text, re.S)
        if not match:
            raise ValueError("search route did not display the passage")
        return match.group(1)


def filing_evidence(document: dict, cache: Path) -> tuple[str, datetime, dict[str, str]]:
    metadata = document["metadata"]
    accession = metadata["accession_number"]
    cik = int(metadata["cik"])
    stem = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/"
    index_url = stem + accession + "-index.json"
    index = json.loads(cached_bytes(cache, index_url))
    accepted = (
        datetime.strptime(index["filingInfo"]["acceptance-datetime"], "%Y-%m-%d %H:%M:%S")
        .replace(tzinfo=SEC_ACCEPTANCE)
        .astimezone(UTC)
    )
    filings = {
        item["doc"]: item.get("type", "")
        for item in index["filingDocs"]["format-files"]["files"]
        if item.get("doc")
    }
    return stem + accession + "-index.htm", accepted, filings


def audit(template: Path, output: Path, manifest: Path, sec_cache: Path) -> dict[str, int]:
    benchmark = Benchmark.model_validate_json(manifest.read_text(encoding="utf-8"))
    report, _, _ = checked_inputs(benchmark, manifest.parent)
    documents = {doc.id: doc.model_dump(mode="json") for doc in report.documents}
    with template.open(encoding="utf-8", newline="") as source:
        rows = list(csv.DictReader(source, delimiter="\t"))
    expected_hash = hashlib.sha256(manifest.read_bytes()).hexdigest()
    if any(row["manifest_sha256"] != expected_hash for row in rows):
        raise ValueError("QA template belongs to a different manifest")

    pages: dict[str, str] = {}
    cards: dict[str, str] = {}
    filing_records: dict[str, tuple[str, datetime, dict[str, str]]] = {}
    os.environ["FINANCIAL_EVIDENCE_LLM_PROVIDER"] = "openai"
    os.environ.pop("OPENAI_API_KEY", None)
    checked_at = datetime.now(UTC).isoformat()
    for row in rows:
        doc = documents[row["passage_id"]]
        url = doc["source_url"]
        source_type = doc["source_type"]
        is_sec = source_type != "news"
        try:
            if is_sec and url not in filing_records:
                filing_records[url] = filing_evidence(doc, sec_cache)
            index_url, accepted, filings = filing_records.get(url, (url, None, {}))
            if url not in pages:
                if is_sec:
                    pages[url] = cached_bytes(sec_cache, url).decode("utf-8", "replace")
                else:
                    request = Request(url, headers={"User-Agent": "CS410-citation-audit/1.0"})
                    with urlopen(request, timeout=20) as response:
                        pages[url] = response.read().decode("utf-8", "replace")
            if doc["id"] not in cards:
                cards[doc["id"]] = card_for(doc)
            card = cards[doc["id"]]
            expected_label = LABELS.get(doc["metadata"].get("material_kind"), "")
            expected_label = expected_label or LABELS.get(source_type, "Earnings call")
            if row["field"] == "source_url":
                actual = re.search(r'class="citation" href="([^"]+)', card)
                row["actual_value"] = html.unescape(actual.group(1)) if actual else ""
                row["expected_value"] = url
                file_name = url.rsplit("/", 1)[-1]
                source_valid = (file_name in filings) if is_sec else True
                source_valid &= content_matches(doc["contents"], pages[url])
                if doc["metadata"].get("excerpt_only") is True:
                    source_valid &= doc["metadata"].get("author", "") in card
                    source_valid &= doc["metadata"].get("publisher", "") in card
                    source_valid &= not re.search(
                        r'<a class="citation"[^>]*rel="[^"]*nofollow', card
                    )
                row["status"] = (
                    "pass" if row["actual_value"] == url and source_valid else "mismatch"
                )
                row["evidence_url_or_location"] = index_url
                row["notes"] = (
                    "SEC original HTML from local EDGAR cache" if is_sec else "Live publisher page"
                )
            elif row["field"] == "source_type":
                match = re.search(r'<div class="result-meta">\s*<span>(.*?)</span>', card, re.S)
                row["actual_value"] = html.unescape(match.group(1).strip()) if match else ""
                row["expected_value"] = expected_label
                file_name = url.rsplit("/", 1)[-1]
                expected_sec_type = "8-K" if source_type == "sec_filing" else "EX-99"
                kind_valid = not is_sec or filings.get(file_name, "").startswith(expected_sec_type)
                row["status"] = (
                    "pass" if row["actual_value"] == expected_label and kind_valid else "mismatch"
                )
                row["evidence_url_or_location"] = index_url
                row["notes"] = (
                    f"Schema source_type={source_type}; material_kind={doc['metadata'].get('material_kind', '')}"
                )
            else:
                match = re.search(r'<time datetime="([^"]+)', card)
                actual = datetime.fromisoformat(match.group(1)) if match else None
                expected = accepted if is_sec else publisher_time(pages[url])
                row["actual_value"] = (
                    actual.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC") if actual else ""
                )
                row["expected_value"] = expected.strftime("%Y-%m-%d %H:%M UTC")
                row["status"] = (
                    "pass" if row["actual_value"] == row["expected_value"] else "mismatch"
                )
                row["evidence_url_or_location"] = index_url
                row["notes"] = "Compared displayed minute; source metadata may include seconds"
        except (OSError, ValueError, KeyError) as error:
            row["status"] = "not_verifiable"
            row["notes"] = f"{type(error).__name__}: {error}"
        row["checked_at"] = checked_at
        row["reviewer"] = "Codex-assisted automated spot check"
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=QA_COLUMNS, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return {
        status: sum(row["status"] == status for row in rows)
        for status in ("pass", "mismatch", "not_verifiable")
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--template", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--sec-cache", type=Path, required=True)
    args = parser.parse_args()
    print(audit(args.template, args.output, args.manifest, args.sec_cache))


if __name__ == "__main__":
    main()
