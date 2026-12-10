"""Download configured filings and write passage JSONL."""

import argparse
import hashlib
import sys
from pathlib import Path

from financial_evidence.collectors.sec.config import CompanyEvents, EventConfig, load_config
from financial_evidence.collectors.sec.edgar import (
    EdgarClient,
    SelectedFiling,
    canonical_document_url,
    exhibit_documents,
    filing_rows,
    primary_document,
    resolve_user_agent,
    select_filings,
    window_bounds,
)
from financial_evidence.collectors.sec.passages import (
    PassageIssue,
    earnings_documents,
    filing_documents,
)
from financial_evidence.models.document import FinancialDocument


def collect(
    config: EventConfig,
    client: EdgarClient,
    *,
    mode: str,
    max_words: int,
) -> tuple[tuple[FinancialDocument, ...], tuple[PassageIssue, ...], tuple[str, ...]]:
    """Read EDGAR for the config and return passages, issues, and coverage gaps."""
    if mode not in {"sec", "earnings"}:
        raise ValueError("mode must be sec or earnings")
    documents: list[FinancialDocument] = []
    issues: list[PassageIssue] = []
    gaps: list[str] = []
    event_list = config.event_list_label()
    for company in config.companies:
        try:
            submissions = client.submissions(company.cik)
            start, end = window_bounds(company.events)
            rows = filing_rows(client, submissions, start, end)
            selected = select_filings(
                rows,
                company,
                sec_name=str(submissions.get("name") or ""),
                additional_8k_items=company.additional_sec_items if mode == "sec" else (),
            )
        except (OSError, RuntimeError, ValueError) as error:
            issues.append(PassageIssue(company.ticker, str(error)))
            continue
        if not selected:
            gaps.append(f"{company.ticker}: no selected filings in the configured windows")
        for filing in selected:
            _collect_filing(
                filing,
                client,
                mode=mode,
                max_words=max_words,
                event_list=event_list,
                documents=documents,
                issues=issues,
                gaps=gaps,
            )
        if mode == "earnings":
            _collect_permitted(
                company,
                max_words=max_words,
                event_list=event_list,
                documents=documents,
                issues=issues,
            )
    return tuple(documents), tuple(issues), tuple(gaps)


def run_collection(
    mode: str,
    *,
    config_path: Path,
    output: Path,
    cache_dir: Path,
    max_words: int,
    user_agent: str | None,
) -> int:
    """Load the config, collect passages, and write one JSONL file."""
    try:
        config = load_config(config_path)
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if max_words < 20:
        print("error: --max-words must be at least 20", file=sys.stderr)
        return 1
    resolved, used_default = resolve_user_agent(user_agent)
    if used_default:
        print(
            f"{'SEC_EDGAR_USER_AGENT'} is unset. Using the built-in declared user agent. "
            "Set a reachable contact email before repeated collection.",
            file=sys.stderr,
        )
    client = EdgarClient(cache_dir, resolved)
    documents, issues, gaps = collect(config, client, mode=mode, max_words=max_words)
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("w", encoding="utf-8") as target:
            for document in documents:
                target.write(document.to_jsonl() + "\n")
    except OSError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    for issue in issues:
        print(f"{issue.label}: {issue.message}", file=sys.stderr)
    for gap in gaps:
        print(f"gap: {gap}")
    print(_summary(mode, documents, issues, gaps, client.network_requests, output))
    return int(bool(issues))


def build_parser(mode: str) -> argparse.ArgumentParser:
    description = (
        "Export SEC filing passages from EDGAR."
        if mode == "sec"
        else "Export permitted earnings-call passages from EDGAR exhibits and local files."
    )
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--config", type=Path, default=Path("config/events.json"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cache", type=Path, default=Path("data/raw/sec"))
    parser.add_argument("--max-words", type=int, default=160)
    parser.add_argument("--user-agent", help="overrides SEC_EDGAR_USER_AGENT")
    return parser


def main_for(mode: str) -> int:
    parser = build_parser(mode)
    args = parser.parse_args()
    return run_collection(
        mode,
        config_path=args.config,
        output=args.output,
        cache_dir=args.cache,
        max_words=args.max_words,
        user_agent=args.user_agent,
    )


def _collect_filing(
    filing: SelectedFiling,
    client: EdgarClient,
    *,
    mode: str,
    max_words: int,
    event_list: str,
    documents: list[FinancialDocument],
    issues: list[PassageIssue],
    gaps: list[str],
) -> None:
    try:
        index = client.filing_index(filing.cik, filing.accession_number)
    except (OSError, RuntimeError, ValueError) as error:
        issues.append(PassageIssue(filing.accession_number, str(error)))
        return
    if mode == "sec":
        _collect_primary(
            filing,
            index,
            client,
            max_words=max_words,
            event_list=event_list,
            documents=documents,
            issues=issues,
        )
        return
    if filing.form != "8-K":
        return
    exhibits, skipped = exhibit_documents(index)
    for name in skipped:
        gaps.append(
            f"{filing.ticker} {filing.event} {filing.accession_number}: "
            f"skipped binary exhibit {name}"
        )
    if not exhibits:
        gaps.append(
            f"{filing.ticker} {filing.event} {filing.accession_number}: "
            "no HTML or text EX-99 exhibit"
        )
    for exhibit in exhibits:
        name = str(exhibit.get("doc") or "")
        try:
            url = canonical_document_url(filing.cik, filing.accession_number, name)
            text = client.document_text(url)
            produced = earnings_documents(
                _row(filing, source_url=url, text=text, document_name=name)
                | {
                    "exhibit_type": str(exhibit.get("type") or ""),
                    "description": str(exhibit.get("desc") or ""),
                },
                max_words=max_words,
                event_list=event_list,
            )
        except (OSError, RuntimeError, ValueError) as error:
            message = str(error)
            if "no earnings narrative" in message:
                gaps.append(
                    f"{filing.ticker} {filing.event} {filing.accession_number} {name}: "
                    "exhibit has no narrative text"
                )
            else:
                issues.append(PassageIssue(f"{filing.accession_number}:{name}", message))
            continue
        documents.extend(produced)


def _collect_primary(
    filing: SelectedFiling,
    index: dict,
    client: EdgarClient,
    *,
    max_words: int,
    event_list: str,
    documents: list[FinancialDocument],
    issues: list[PassageIssue],
) -> None:
    document = primary_document(index, filing.form)
    name = str(document.get("doc") or "") if document else filing.primary_document
    if not name:
        issues.append(PassageIssue(filing.accession_number, "primary filing document is missing"))
        return
    try:
        url = canonical_document_url(filing.cik, filing.accession_number, name)
        text = client.document_text(url)
        produced = filing_documents(
            _row(filing, source_url=url, text=text, document_name=name),
            max_words=max_words,
            event_list=event_list,
        )
    except (OSError, RuntimeError, ValueError) as error:
        issues.append(PassageIssue(filing.accession_number, str(error)))
        return
    documents.extend(produced)


def _collect_permitted(
    company: CompanyEvents,
    *,
    max_words: int,
    event_list: str,
    documents: list[FinancialDocument],
    issues: list[PassageIssue],
) -> None:
    for material in company.permitted_materials:
        path = Path(material.path)
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as error:
            issues.append(PassageIssue(material.path, error.strerror or "cannot read file"))
            continue
        digest = hashlib.sha256(material.source_url.encode("utf-8")).hexdigest()[:12]
        row = {
            "company": company.company,
            "ticker": company.ticker,
            "cik": company.cik,
            "event": material.event,
            "accession_number": f"local-{digest}",
            "source_url": material.source_url,
            "text": text,
            "published_at": material.published_at,
            "title": material.title,
            "document_name": path.name,
            "kind": material.kind,
            "access": "permitted_local",
            "reuse": material.reuse,
        }
        try:
            documents.extend(earnings_documents(row, max_words=max_words, event_list=event_list))
        except (ValueError, OSError) as error:
            issues.append(PassageIssue(material.path, str(error)))


def _row(filing: SelectedFiling, *, source_url: str, text: str, document_name: str) -> dict:
    return {
        "company": filing.company,
        "ticker": filing.ticker,
        "cik": filing.cik,
        "sec_name": filing.sec_name,
        "event": filing.event,
        "form": filing.form,
        "accession_number": filing.accession_number,
        "filing_date": filing.filing_date,
        "report_date": filing.report_date,
        "acceptance_datetime": filing.acceptance_datetime,
        "items": filing.items,
        "source_url": source_url,
        "text": text,
        "document_name": document_name,
    }


def _summary(
    mode: str,
    documents: tuple[FinancialDocument, ...],
    issues: tuple[PassageIssue, ...],
    gaps: tuple[str, ...],
    network_requests: int,
    output: Path,
) -> str:
    counts: dict[tuple[str, str], int] = {}
    for document in documents:
        key = (document.company or "", document.event or "")
        counts[key] = counts.get(key, 0) + 1
    lines = [f"{company} / {event}: {count}" for (company, event), count in counts.items()]
    detail = "; ".join(lines)
    label = "SEC" if mode == "sec" else "earnings"
    return (
        f"{label}: wrote {len(documents)} passages to {output}; "
        f"{len(issues)} issues; {len(gaps)} gaps; "
        f"{network_requests} network requests" + (f"; {detail}" if detail else "")
    )
