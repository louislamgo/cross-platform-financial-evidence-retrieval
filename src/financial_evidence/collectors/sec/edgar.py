"""Polite, cached reads of the SEC EDGAR submissions and archives APIs."""

import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from financial_evidence.collectors.sec.config import CompanyEvents, EventWindow, matching_event

# SEC fair-access guidance asks for a declared user agent with a contact email
# and no more than 10 requests per second. data.sec.gov rejected a User-Agent
# that contained a github.com address as an undeclared automated tool. The
# default below uses the sample shape from the SEC developer page. Set
# SEC_EDGAR_USER_AGENT to a real name and mailbox before repeated collection.
DEFAULT_USER_AGENT = "CS410 Financial Evidence Shreyash Bhatkar admin@example.com"
USER_AGENT_ENV = "SEC_EDGAR_USER_AGENT"
MIN_INTERVAL_SECONDS = 0.2
FORMS = {"10-K", "10-Q", "8-K"}
ROW_FIELDS = (
    "form",
    "filingDate",
    "reportDate",
    "accessionNumber",
    "acceptanceDateTime",
    "items",
    "primaryDocument",
    "primaryDocDescription",
)


@dataclass(frozen=True, slots=True)
class SelectedFiling:
    """One filing chosen from the company event windows."""

    company: str
    ticker: str
    cik: str
    sec_name: str
    event: str
    form: str
    accession_number: str
    filing_date: str
    report_date: str
    acceptance_datetime: str
    items: str
    primary_document: str


def resolve_user_agent(override: str | None = None) -> tuple[str, bool]:
    """Return the user agent and whether the built-in default was used."""
    if override and override.strip():
        return override.strip(), False
    configured = os.environ.get(USER_AGENT_ENV, "").strip()
    if configured:
        return configured, False
    return DEFAULT_USER_AGENT, True


def canonical_document_url(cik: str, accession_number: str, filename: str) -> str:
    """Build the sec.gov archives URL for one filing document."""
    name = filename.strip().split("/")[-1]
    if not re.fullmatch(r"[A-Za-z0-9._-]+", name):
        raise ValueError(f"unsafe filing document name: {filename}")
    if not accession_number or not re.fullmatch(r"[0-9-]+", accession_number):
        raise ValueError("accession number is required")
    compact = accession_number.replace("-", "")
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{compact}/{name}"


class EdgarClient:
    """Fetch EDGAR JSON and filing bytes, with a disk cache and a request gap."""

    def __init__(
        self,
        cache_dir: Path,
        user_agent: str,
        *,
        min_interval: float = MIN_INTERVAL_SECONDS,
        timeout: float = 60,
    ) -> None:
        if not user_agent.strip():
            raise ValueError("SEC user agent is required")
        if min_interval <= 0:
            raise ValueError("min_interval must be positive")
        self.cache_dir = Path(cache_dir)
        self.user_agent = user_agent.strip()
        self.min_interval = min_interval
        self.timeout = timeout
        self._next_request = 0.0
        self.network_requests = 0

    def get_bytes(self, url: str) -> bytes:
        path = self._cache_path(url)
        if path.is_file() and path.stat().st_size > 0:
            return path.read_bytes()
        payload = self._fetch(url)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".partial")
        temporary.write_bytes(payload)
        temporary.replace(path)
        return payload

    def get_json(self, url: str) -> dict:
        try:
            payload = json.loads(self.get_bytes(url).decode("utf-8"))
        except json.JSONDecodeError as error:
            raise ValueError(f"EDGAR did not return JSON for {url}") from error
        if not isinstance(payload, dict):
            raise ValueError(f"EDGAR JSON was not an object for {url}")
        return payload

    def submissions(self, cik: str) -> dict:
        return self.get_json(f"https://data.sec.gov/submissions/CIK{cik.zfill(10)}.json")

    def submission_page(self, name: str) -> dict:
        if not re.fullmatch(r"CIK\d+-submissions-\d+\.json", name):
            raise ValueError(f"unexpected submissions file name: {name}")
        return self.get_json(f"https://data.sec.gov/submissions/{name}")

    def filing_index(self, cik: str, accession_number: str) -> dict:
        compact = accession_number.replace("-", "")
        url = (
            "https://www.sec.gov/Archives/edgar/data/"
            f"{int(cik)}/{compact}/{accession_number}-index.json"
        )
        return self.get_json(url)

    def document_text(self, url: str) -> str:
        raw = self.get_bytes(url)
        for encoding in ("utf-8", "latin-1"):
            try:
                return raw.decode(encoding)
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", errors="replace")

    def _cache_path(self, url: str) -> Path:
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:20]
        name = url.rstrip("/").split("/")[-1].split("?")[0]
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", name)[:80] or "body"
        return self.cache_dir / digest[:2] / f"{digest}-{safe}"

    def _fetch(self, url: str) -> bytes:
        delay = self._next_request - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": self.user_agent,
                "Accept": "application/json,text/html,text/plain,*/*",
            },
        )
        last_error: Exception | None = None
        for attempt in range(4):
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    payload = response.read()
                self.network_requests += 1
                self._next_request = time.monotonic() + self.min_interval
                return payload
            except urllib.error.HTTPError as error:
                last_error = error
                if error.code in {429, 503} and attempt < 3:
                    time.sleep(self.min_interval * (attempt + 2))
                    continue
                detail = error.read()[:180].decode("utf-8", errors="replace")
                raise RuntimeError(f"EDGAR HTTP {error.code} for {url}: {detail}") from error
            except urllib.error.URLError as error:
                last_error = error
                if attempt < 3:
                    time.sleep(self.min_interval * (attempt + 2))
                    continue
                raise RuntimeError(f"EDGAR request failed for {url}: {error}") from error
        raise RuntimeError(f"EDGAR request failed for {url}: {last_error}")


def _rows_from_block(block: dict) -> list[dict]:
    count = len(block.get("form") or [])
    rows = []
    for index in range(count):
        row = {}
        for field in ROW_FIELDS:
            values = block.get(field) or []
            value = values[index] if index < len(values) else ""
            row[field] = "" if value is None else str(value)
        rows.append(row)
    return rows


def filing_rows(
    client: EdgarClient, submissions: dict, window_start: date, window_end: date
) -> list[dict]:
    """Read the recent submissions page and any older page that overlaps the window."""
    filings = submissions.get("filings") or {}
    rows = _rows_from_block(filings.get("recent") or {})
    for entry in filings.get("files") or []:
        if not isinstance(entry, dict) or not entry.get("name"):
            continue
        filing_from = str(entry.get("filingFrom") or "0001-01-01")
        filing_to = str(entry.get("filingTo") or "9999-12-31")
        if filing_to < window_start.isoformat() or filing_from > window_end.isoformat():
            continue
        extra = client.submission_page(str(entry["name"]))
        rows.extend(_rows_from_block(extra))
    return rows


def select_filings(
    rows: list[dict],
    company: CompanyEvents,
    *,
    sec_name: str = "",
    additional_8k_items: tuple[str, ...] = (),
) -> list[SelectedFiling]:
    """Keep periodic reports and selected 8-K items inside the event windows."""
    chosen: list[SelectedFiling] = []
    seen: set[str] = set()
    for row in rows:
        form = row.get("form") or ""
        if form not in FORMS:
            continue
        try:
            filed = date.fromisoformat(row.get("filingDate") or "")
        except ValueError:
            continue
        event = matching_event(company, filed)
        if event is None:
            continue
        if form == "8-K" and not any(
            _has_item(row.get("items") or "", item) for item in ("2.02", *additional_8k_items)
        ):
            continue
        accession = row.get("accessionNumber") or ""
        if not accession or accession in seen:
            continue
        seen.add(accession)
        chosen.append(
            SelectedFiling(
                company=company.company,
                ticker=company.ticker,
                cik=company.cik,
                sec_name=sec_name,
                event=event.name,
                form=form,
                accession_number=accession,
                filing_date=row.get("filingDate") or "",
                report_date=row.get("reportDate") or "",
                acceptance_datetime=row.get("acceptanceDateTime") or "",
                items=row.get("items") or "",
                primary_document=row.get("primaryDocument") or "",
            )
        )
    chosen.sort(key=lambda filing: (filing.filing_date, filing.accession_number, filing.form))
    return chosen


def iter_index_documents(index: dict) -> list[dict]:
    """Flatten format files and data files from an EDGAR index.json payload."""
    documents = []
    filing_docs = index.get("filingDocs") or {}
    for group in ("format-files", "data-files"):
        files = (filing_docs.get(group) or {}).get("files") or []
        for entry in files:
            if isinstance(entry, dict) and isinstance(entry.get("file"), dict):
                documents.append(entry["file"])
            elif isinstance(entry, dict):
                documents.append(entry)
    return documents


def primary_document(index: dict, form: str) -> dict | None:
    """Choose the HTML or text cover document for a form."""
    matches = []
    for document in iter_index_documents(index):
        if str(document.get("type") or "").upper() != form.upper():
            continue
        name = str(document.get("doc") or "")
        description = str(document.get("desc") or "")
        if "complete submission" in description.lower():
            continue
        if name.lower().endswith((".htm", ".html", ".txt")):
            matches.append(document)
    html = [
        document for document in matches if str(document["doc"]).lower().endswith((".htm", ".html"))
    ]
    return (html or matches or [None])[0]


def exhibit_documents(index: dict) -> tuple[list[dict], list[str]]:
    """Return EX-99 HTML or text exhibits and the binary names that were skipped."""
    exhibits = []
    skipped = []
    for document in iter_index_documents(index):
        name = str(document.get("doc") or "")
        description = str(document.get("desc") or "")
        doc_type = str(document.get("type") or "").upper()
        if "complete submission" in description.lower() or not name:
            continue
        interesting = doc_type.startswith("EX-99") or bool(
            re.search(r"ex-?99", name, re.IGNORECASE)
        )
        if not interesting:
            continue
        lower = name.lower()
        if lower.endswith((".htm", ".html", ".txt")):
            exhibits.append(document)
        elif lower.endswith((".pdf", ".ppt", ".pptx", ".zip")):
            skipped.append(name)
    return exhibits, skipped


def _has_item(items: str, code: str) -> bool:
    return code in {part.strip() for part in items.split(",") if part.strip()}


def window_bounds(events: tuple[EventWindow, ...]) -> tuple[date, date]:
    return min(event.start for event in events), max(event.end for event in events)
