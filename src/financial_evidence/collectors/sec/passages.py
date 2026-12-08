"""Turn filing HTML and permitted earnings text into cited passages."""

import hashlib
import re
from dataclasses import dataclass
from html.parser import HTMLParser

from pydantic import ValidationError

from financial_evidence.collectors.news.preprocess import split_passages
from financial_evidence.models.document import FinancialDocument

SECTION_MIN_WORDS = 30
EIGHT_K_MIN_WORDS = 20
EARNINGS_MIN_WORDS = 8
BLOCK_TAGS = {
    "p",
    "div",
    "br",
    "tr",
    "li",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "table",
    "section",
    "header",
    "article",
}
INTERESTING_TITLES = (
    "risk factor",
    "management's discussion",
    "market risk",
    "cybersecurity",
    "controls and procedures",
)
ITEM_RE = re.compile(
    r"^item\s+(\d{1,2}(?:\.\d{2})?[a-c]?)\.?\s*(.*)$",
    re.IGNORECASE,
)
ITEM_ONLY_RE = re.compile(r"^item\s+\d{1,2}(?:\.\d{2})?[a-c]?\.?$", re.IGNORECASE)
PART_RE = re.compile(r"^part\s+([ivx]+)\b", re.IGNORECASE)
SAID_RE = re.compile(r"said\s+([A-Z][A-Za-z.'-]+(?:\s+[A-Z][A-Za-z.'-]+){0,4})\s*,")
TURN_RE = re.compile(r"^([A-Z][A-Za-z.'-]+(?:\s+[A-Z][A-Za-z.'-]+){0,3}):\s+(\S.+)$")
TURN_STOP = {
    "exhibit",
    "note",
    "revenue",
    "gaap",
    "non-gaap",
    "item",
    "total",
    "document",
    "operator note",
}


@dataclass(frozen=True, slots=True)
class PassageIssue:
    label: str
    message: str


@dataclass(frozen=True, slots=True)
class PassageReport:
    documents: tuple[FinancialDocument, ...]
    issues: tuple[PassageIssue, ...]


@dataclass(frozen=True, slots=True)
class Section:
    part: str
    item: str
    title: str
    label: str
    text: str
    words: int


class _BlockParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip = 0
        self._chunks: list[str] = []
        self.blocks: list[str] = []

    def flush(self) -> None:
        text = normalize_space("".join(self._chunks))
        self._chunks = []
        if text:
            self.blocks.append(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        tag = tag.lower()
        if tag in {"script", "style", "noscript"}:
            self._skip += 1
        if tag in BLOCK_TAGS:
            self.flush()

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in {"script", "style", "noscript"} and self._skip:
            self._skip -= 1
        if tag in BLOCK_TAGS:
            self.flush()

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self._chunks.append(data)


def normalize_space(value: str) -> str:
    text = (
        value.replace("\xa0", " ")
        .replace("\u2009", " ")
        .replace("\u200b", "")
        .replace("’", "'")
        .replace("‘", "'")
        .replace("—", " ")
        .replace("–", " ")
    )
    return re.sub(r"\s+", " ", text).strip()


def is_noise(text: str) -> bool:
    lower = text.lower()
    return (
        "us-gaap:" in lower
        or "fasb.org" in lower
        or "xbrli:" in lower
        or "iso4217:" in lower
        or bool(re.search(r"\bfalse\d{6,}", lower))
    )


def digit_ratio(text: str) -> float:
    return sum(character.isdigit() for character in text) / max(len(text), 1)


def html_to_blocks(raw: str) -> list[str]:
    parser = _BlockParser()
    try:
        parser.feed(raw)
        parser.close()
        parser.flush()
        blocks = parser.blocks
    except Exception:
        blocks = []
    if len(blocks) < 3 and len(raw) > 2000:
        blocks = _regex_blocks(raw)
    return [block for block in blocks if not is_noise(block)]


def blocks_from_text(text: str) -> list[str]:
    if re.search(r"<\s*(html|body|p|div|br|table|tr)\b", text, re.IGNORECASE):
        return html_to_blocks(text)
    blocks = []
    for paragraph in re.split(r"\n\s*\n", text):
        block = normalize_space(paragraph.replace("\n", " "))
        if block and not is_noise(block):
            blocks.append(block)
    return blocks


def filing_documents(
    row: dict, *, max_words: int = 160, event_list: str = "configured"
) -> list[FinancialDocument]:
    """Build sec_filing passages from one primary filing document."""
    company, ticker, event, accession, source_url, text = _common_fields(row)
    form = _required_text(row.get("form"), "form").upper()
    sections = extract_sections(blocks_from_text(text), form)
    if not sections:
        raise ValueError("no filing sections found")
    documents = []
    for section in sections:
        for index, passage in enumerate(split_passages(section.text, max_words), start=1):
            documents.append(
                _document(
                    prefix="sec",
                    accession=accession,
                    key=f"{form}|{section.part}|{section.item}|{index}",
                    company=company,
                    ticker=ticker,
                    event=event,
                    source_type="sec_filing",
                    title=_filing_title(form, row.get("report_date")),
                    contents=passage,
                    source_url=source_url,
                    published_at=_published_at(row),
                    section=section.label,
                    speaker=None,
                    metadata=_base_metadata(row, event_list, accession, form)
                    | {"section_item": section.item, "document_name": _document_name(row)},
                )
            )
    return documents


def earnings_documents(
    row: dict, *, max_words: int = 160, event_list: str = "configured"
) -> list[FinancialDocument]:
    """Build earnings_call passages from one permitted exhibit or local text."""
    company, ticker, event, accession, source_url, text = _common_fields(row)
    blocks = [block for block in blocks_from_text(text) if _keep_earnings_block(block)]
    if not blocks:
        raise ValueError("no earnings narrative found")
    kind = _material_kind(row)
    turns = _transcript_turns(blocks)
    if turns:
        kind = "transcript"
        pieces = [(speech, speaker) for speaker, speech in turns]
    else:
        pieces = _paragraph_pieces(blocks)
    if not pieces:
        raise ValueError("no earnings narrative found")
    exhibit_type = str(row.get("exhibit_type") or "").upper()
    title = _exhibit_title(blocks_from_text(text), str(row.get("title") or "Earnings material"))
    if kind == "earnings_release" and _looks_like_reconciliation(title):
        kind = "supplement"
    label = _exhibit_label(exhibit_type, kind)
    documents = []
    for passage, speaker in pieces:
        for chunk in split_passages(passage, max_words):
            number = len(documents) + 1
            documents.append(
                _document(
                    prefix="earnings",
                    accession=accession,
                    key=f"{_document_name(row)}|{number}",
                    company=company,
                    ticker=ticker,
                    event=event,
                    source_type="earnings_call",
                    title=title,
                    contents=chunk,
                    source_url=source_url,
                    published_at=row.get("published_at") or _published_at(row),
                    section=label,
                    speaker=speaker,
                    metadata=_base_metadata(row, event_list, accession, str(row.get("form") or ""))
                    | {
                        "document_name": _document_name(row),
                        "exhibit_type": exhibit_type or None,
                        "material_kind": kind,
                        "access": row.get("access") or "sec_edgar_public_filing",
                        "reuse": row.get("reuse"),
                    },
                )
            )
    if not documents:
        raise ValueError("no earnings narrative found")
    return documents


def documents_from_rows(
    rows: list[dict],
    builder,
    *,
    max_words: int = 160,
    event_list: str = "configured",
) -> PassageReport:
    """Convert rows and keep going when one row is malformed."""
    documents: list[FinancialDocument] = []
    issues: list[PassageIssue] = []
    for index, row in enumerate(rows, start=1):
        label = str(index)
        if isinstance(row, dict) and row.get("accession_number"):
            label = str(row["accession_number"])
        try:
            documents.extend(builder(row, max_words=max_words, event_list=event_list))
        except (TypeError, ValueError, ValidationError) as error:
            issues.append(PassageIssue(label, _error_text(error)))
    return PassageReport(tuple(documents), tuple(issues))


def extract_sections(blocks: list[str], form: str) -> list[Section]:
    """Keep narrative item sections and ignore the table of contents."""
    blocks = _merge_split_headings(blocks)
    part = ""
    headings: list[tuple[int, str, str, str]] = []
    for index, block in enumerate(blocks):
        found_part = _part_number(block)
        if found_part:
            part = found_part
            continue
        parsed = _item_heading(block)
        if parsed:
            item, title = parsed
            headings.append((index, part, item, title))
    candidates: list[Section] = []
    for position, (start, section_part, item, title) in enumerate(headings):
        end = headings[position + 1][0] if position + 1 < len(headings) else len(blocks)
        body = []
        for block in blocks[start + 1 : end]:
            if block.upper() in {"SIGNATURE", "SIGNATURES"}:
                break
            if _keep_filing_block(block):
                body.append(block)
        text = "\n\n".join(body).strip()
        words = len(text.split())
        if not _keep_section(form, item, title, words):
            continue
        candidates.append(
            Section(
                part=section_part,
                item=item,
                title=title,
                label=_section_label(section_part, item, title),
                text=text,
                words=words,
            )
        )
    best: dict[tuple[str, str], Section] = {}
    for section in candidates:
        key = (section.part, section.item)
        current = best.get(key)
        if current is None or section.words > current.words:
            best[key] = section
    return [section for section in candidates if best.get((section.part, section.item)) is section]


def passage_id(prefix: str, accession: str, key: str) -> str:
    """Stable id from the accession, section or document key, and passage index."""
    digest = hashlib.sha256(f"{accession}|{key}".encode()).hexdigest()[:16]
    return f"{prefix}:{accession.replace('-', '')}:{digest}"


def _common_fields(row: dict) -> tuple[str, str | None, str | None, str, str, str]:
    if not isinstance(row, dict):
        raise ValueError("expected a JSON object")
    company = _required_text(row.get("company"), "company")
    ticker = row.get("ticker")
    event = row.get("event")
    if ticker is not None and not isinstance(ticker, str):
        raise ValueError("ticker must be a string")
    if event is not None and not isinstance(event, str):
        raise ValueError("event must be a string")
    accession = _required_text(row.get("accession_number"), "accession_number")
    source_url = _required_text(row.get("source_url"), "source_url")
    text = row.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("text is required")
    return company, ticker or None, event or None, accession, source_url, text


def _required_text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} is required")
    return value.strip()


def _document_name(row: dict) -> str:
    name = row.get("document_name")
    return name.strip() if isinstance(name, str) else ""


def _published_at(row: dict) -> str | None:
    acceptance = row.get("acceptance_datetime")
    if isinstance(acceptance, str) and acceptance.strip():
        return acceptance.strip()
    filed = row.get("filing_date")
    if isinstance(filed, str) and filed.strip():
        return filed.strip()
    return None


def _filing_title(form: str, report_date: object) -> str:
    if isinstance(report_date, str) and report_date.strip():
        return f"Form {form} for the period ended {report_date.strip()}"
    return f"Form {form}"


def _base_metadata(row: dict, event_list: str, accession: str, form: str) -> dict:
    metadata: dict = {
        "accession_number": accession,
        "cik": str(row.get("cik") or ""),
        "filing_date": str(row.get("filing_date") or ""),
        "event_list": event_list,
        "access": row.get("access") or "sec_edgar_public_filing",
    }
    if form:
        metadata["form_type"] = form
    report_date = row.get("report_date")
    if isinstance(report_date, str) and report_date.strip():
        metadata["report_date"] = report_date.strip()
    acceptance = row.get("acceptance_datetime")
    if isinstance(acceptance, str) and acceptance.strip():
        metadata["acceptance_datetime"] = acceptance.strip()
    items = row.get("items")
    if isinstance(items, str) and items.strip():
        metadata["items"] = items.strip()
    sec_name = row.get("sec_name")
    if isinstance(sec_name, str) and sec_name.strip():
        metadata["sec_name"] = sec_name.strip()
    return {key: value for key, value in metadata.items() if value not in {"", None}}


def _document(
    *,
    prefix: str,
    accession: str,
    key: str,
    company: str,
    ticker: str | None,
    event: str | None,
    source_type: str,
    title: str,
    contents: str,
    source_url: str,
    published_at: str | None,
    section: str,
    speaker: str | None,
    metadata: dict,
) -> FinancialDocument:
    metadata = {key: value for key, value in metadata.items() if value not in {None, ""}}
    return FinancialDocument.model_validate(
        {
            "id": passage_id(prefix, accession, key),
            "company": company,
            "ticker": ticker,
            "event": event,
            "source_type": source_type,
            "title": title,
            "contents": contents,
            "source_url": source_url,
            "published_at": published_at,
            "section": section,
            "speaker": speaker,
            "metadata": metadata,
        }
    )


def _merge_split_headings(blocks: list[str]) -> list[str]:
    merged = []
    index = 0
    while index < len(blocks):
        block = blocks[index]
        if ITEM_ONLY_RE.fullmatch(block) and index + 1 < len(blocks):
            nxt = blocks[index + 1]
            if not ITEM_RE.match(nxt) and _part_number(nxt) is None and len(nxt) <= 120:
                merged.append(normalize_space(f"{block} {nxt}"))
                index += 2
                continue
        merged.append(block)
        index += 1
    return merged


def _part_number(block: str) -> str | None:
    """Recognize a part header such as 'PART I. FINANCIAL INFORMATION'."""
    if len(block) > 80:
        return None
    match = PART_RE.match(block)
    if not match:
        return None
    rest = block[match.end() :].strip(" .:-")
    if not rest:
        return match.group(1).upper()
    # A sentence such as "Part I of this report" is not a header.
    if any(character.islower() for character in rest) or len(rest.split()) > 6:
        return None
    return match.group(1).upper()


def _item_heading(block: str) -> tuple[str, str] | None:
    if len(block) > 180 or len(block.split()) > 24:
        return None
    match = ITEM_RE.match(block)
    if not match:
        return None
    title = match.group(2).strip(" .:-")
    if not re.search(r"[A-Za-z]", title):
        return None
    if re.search(r"\.\s+[A-Za-z]", title):
        return None
    return match.group(1).upper(), title


def _keep_section(form: str, item: str, title: str, words: int) -> bool:
    if form == "8-K":
        return words >= EIGHT_K_MIN_WORDS
    if words < SECTION_MIN_WORDS:
        return False
    norm = title.lower()
    if any(key in norm for key in INTERESTING_TITLES):
        return True
    return form == "10-K" and item == "1" and bool(re.match(r"business\b", norm))


def _section_label(part: str, item: str, title: str) -> str:
    norm = title.lower()
    if "risk factor" in norm:
        name = "Risk Factors"
    elif "management's discussion" in norm:
        name = "MD&A"
    elif "market risk" in norm:
        name = "Market Risk"
    elif "cybersecurity" in norm:
        name = "Cybersecurity"
    elif "controls and procedures" in norm:
        name = "Controls and Procedures"
    elif re.match(r"business\b", norm):
        name = "Business"
    else:
        name = _pretty_heading(title)[:80].rstrip()
    prefix = f"Part {part} " if part else ""
    return f"{prefix}Item {item} {name}".strip()


def _keep_filing_block(block: str) -> bool:
    if is_noise(block) or _part_number(block) or ITEM_ONLY_RE.fullmatch(block):
        return False
    if block.lower() in {"table of contents", "index"}:
        return False
    if digit_ratio(block) > 0.30:
        return False
    if len(block.split()) < 4 and digit_ratio(block) > 0:
        return False
    return True


def _keep_earnings_block(block: str) -> bool:
    if is_noise(block) or ITEM_ONLY_RE.fullmatch(block) or _looks_like_table(block):
        return False
    if len(block.split()) < EARNINGS_MIN_WORDS:
        return False
    if digit_ratio(block) > 0.25:
        return False
    lower = block.lower()
    return lower not in {"ex-99.1", "ex-99.2", "ex-99.3", "document"} and not lower.startswith(
        "ex-99"
    )


def _looks_like_table(block: str) -> bool:
    """Drop exhibit rows that are financial-statement grids rather than prose."""
    tokens = block.split()
    if not tokens:
        return True
    numeric = sum(any(character.isdigit() for character in token) for token in tokens)
    if numeric / len(tokens) >= 0.4:
        return True
    if len(tokens) < 16 and (
        "Q/Q" in block or len(re.findall(r"FY\d{2}", block, re.IGNORECASE)) >= 2
    ):
        return True
    return bool(
        len(tokens) < 14
        and any(
            sum(character.isdigit() for character in token) >= 4 and len(token) >= 8
            for token in tokens
        )
    )


def _paragraph_pieces(blocks: list[str]) -> list[tuple[str, str | None]]:
    pieces: list[tuple[str, str | None]] = []
    buffer: list[str] = []
    speaker: str | None = None

    def flush() -> None:
        nonlocal buffer, speaker
        if buffer:
            pieces.append(("\n\n".join(buffer), speaker))
        buffer = []
        speaker = None

    for block in blocks:
        current = _said_speaker(block)
        if buffer and current != speaker:
            flush()
        speaker = current
        buffer.append(block)
    flush()
    return pieces


def _said_speaker(paragraph: str) -> str | None:
    names = []
    for name in SAID_RE.findall(paragraph):
        cleaned = normalize_space(name).strip(" .")
        if cleaned and cleaned not in names:
            names.append(cleaned)
    if len(names) == 1:
        return names[0]
    return None


def _transcript_turns(blocks: list[str]) -> list[tuple[str, str]] | None:
    turns: list[tuple[str, str]] = []
    for block in blocks:
        match = TURN_RE.match(block)
        if not match:
            continue
        speaker = normalize_space(match.group(1))
        speech = normalize_space(match.group(2))
        if speaker.lower() in TURN_STOP or len(speech.split()) < 5:
            continue
        turns.append((speaker, speech))
    if len(turns) >= 4 and len({speaker for speaker, _speech in turns}) >= 2:
        return turns
    return None


def _material_kind(row: dict) -> str:
    explicit = row.get("kind")
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()
    # Use the filing label, not the body. A press release often mentions commentary.
    blob = " ".join(
        [
            str(row.get("document_name") or ""),
            str(row.get("exhibit_type") or ""),
            str(row.get("description") or ""),
            str(row.get("title") or ""),
        ]
    ).lower()
    if "transcript" in blob:
        return "transcript"
    if "commentary" in blob or "prepared remark" in blob or "shareholder letter" in blob:
        return "prepared_remarks"
    if "supplement" in blob or "slide" in blob:
        return "supplement"
    return "earnings_release"


def _pretty_heading(title: str) -> str:
    letters = [character for character in title if character.isalpha()]
    if not letters or sum(character.isupper() for character in letters) / len(letters) < 0.8:
        return title
    small = {"a", "an", "and", "of", "the", "for", "on", "in", "to", "or"}
    words = []
    for index, word in enumerate(title.split()):
        lower = word.lower()
        words.append(lower if index and lower in small else lower.capitalize())
    return " ".join(words)


def _exhibit_label(exhibit_type: str, kind: str) -> str:
    match = re.search(r"99(?:\.\d+)?", exhibit_type)
    number = match.group(0) if match else "99"
    names = {
        "earnings_release": "Earnings release",
        "prepared_remarks": "Prepared remarks",
        "transcript": "Transcript",
        "supplement": "Supplemental information",
    }
    return f"Exhibit {number} {names.get(kind, 'Earnings material')}"


def _looks_like_reconciliation(title: str) -> bool:
    lower = title.lower()
    return "non-gaap" in lower or "regulation g" in lower


def _exhibit_title(blocks: list[str], fallback: str) -> str:
    for block in blocks:
        lower = block.lower()
        if lower.startswith("ex-") or lower.startswith("exhibit 99") or lower == "document":
            continue
        if len(block.split()) >= 4:
            return block[:180]
    return fallback


def _regex_blocks(raw: str) -> list[str]:
    text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", raw)
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</(p|div|tr|h1|h2|h3|li|table)>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    return [normalize_space(part) for part in text.splitlines() if normalize_space(part)]


def _error_text(error: Exception) -> str:
    if isinstance(error, ValidationError):
        return "; ".join(
            f"{'.'.join(map(str, detail['loc'])) or 'record'}: {detail['msg']}"
            for detail in error.errors(
                include_url=False, include_context=False, include_input=False
            )
        )
    return str(error)
