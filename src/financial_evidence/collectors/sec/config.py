"""Company and event windows for the SEC and earnings collectors."""

import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path


@dataclass(frozen=True, slots=True)
class EventWindow:
    """Inclusive filing-date window for one named event."""

    name: str
    start: date
    end: date


@dataclass(frozen=True, slots=True)
class PermittedMaterial:
    """A local file the team has already marked as allowed to ingest."""

    event: str
    title: str
    source_url: str
    path: str
    reuse: str
    published_at: str | None = None
    kind: str | None = None


@dataclass(frozen=True, slots=True)
class CompanyEvents:
    """One issuer and the events the pipeline is allowed to read."""

    company: str
    ticker: str
    cik: str
    events: tuple[EventWindow, ...]
    permitted_materials: tuple[PermittedMaterial, ...] = ()
    additional_sec_items: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class EventConfig:
    """The only company list the collectors read."""

    path: Path
    placeholder: bool
    companies: tuple[CompanyEvents, ...]

    def event_list_label(self) -> str:
        return "placeholder" if self.placeholder else "configured"


def _text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a nonempty string")
    return value.strip()


def _day(value: object, field: str) -> date:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be an ISO date")
    try:
        return date.fromisoformat(value.strip())
    except ValueError as error:
        raise ValueError(f"{field} must be an ISO date") from error


def _permitted(raw: object, where: str) -> PermittedMaterial:
    if not isinstance(raw, dict):
        raise ValueError(f"{where} must be an object")
    published = raw.get("published_at")
    kind = raw.get("kind")
    if published is not None and not isinstance(published, str):
        raise ValueError(f"{where} published_at must be a string")
    if kind is not None and not isinstance(kind, str):
        raise ValueError(f"{where} kind must be a string")
    return PermittedMaterial(
        event=_text(raw.get("event"), f"{where} event"),
        title=_text(raw.get("title"), f"{where} title"),
        source_url=_text(raw.get("source_url"), f"{where} source_url"),
        path=_text(raw.get("path"), f"{where} path"),
        reuse=_text(raw.get("reuse"), f"{where} reuse"),
        published_at=published.strip()
        if isinstance(published, str) and published.strip()
        else None,
        kind=kind.strip() if isinstance(kind, str) and kind.strip() else None,
    )


def _company(raw: object, index: int) -> CompanyEvents:
    where = f"companies[{index}]"
    if not isinstance(raw, dict):
        raise ValueError(f"{where} must be an object")
    cik_text = _text(raw.get("cik"), f"{where} cik")
    if not cik_text.isdigit():
        raise ValueError(f"{where} cik must be digits")
    events_raw = raw.get("events")
    if not isinstance(events_raw, list) or not events_raw:
        raise ValueError(f"{where} needs at least one event")
    events = []
    for event_index, event in enumerate(events_raw):
        event_where = f"{where} events[{event_index}]"
        if not isinstance(event, dict):
            raise ValueError(f"{event_where} must be an object")
        start = _day(event.get("start"), f"{event_where} start")
        end = _day(event.get("end"), f"{event_where} end")
        if end < start:
            raise ValueError(f"{event_where} end is before start")
        events.append(EventWindow(_text(event.get("name"), f"{event_where} name"), start, end))
    materials_raw = raw.get("permitted_materials") or []
    if not isinstance(materials_raw, list):
        raise ValueError(f"{where} permitted_materials must be a list")
    materials = [
        _permitted(item, f"{where} permitted_materials[{item_index}]")
        for item_index, item in enumerate(materials_raw)
    ]
    extra_items = raw.get("additional_sec_items", [])
    if not isinstance(extra_items, list) or any(
        not isinstance(item, str) or not re.fullmatch(r"\d{1,2}\.\d{2}", item.strip())
        for item in extra_items
    ):
        raise ValueError(f"{where} additional_sec_items must be a list of item codes")
    return CompanyEvents(
        company=_text(raw.get("company"), f"{where} company"),
        ticker=_text(raw.get("ticker"), f"{where} ticker").upper(),
        cik=cik_text.zfill(10),
        events=tuple(events),
        permitted_materials=tuple(materials),
        additional_sec_items=tuple(item.strip() for item in extra_items),
    )


def load_config(path: Path) -> EventConfig:
    """Read the shared company and event file."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"{path} is not valid JSON") from error
    if not isinstance(payload, dict):
        raise ValueError(f"{path} must contain a JSON object")
    companies_raw = payload.get("companies")
    if not isinstance(companies_raw, list) or not companies_raw:
        raise ValueError(f"{path} needs a nonempty companies list")
    companies = tuple(_company(company, index) for index, company in enumerate(companies_raw))
    return EventConfig(
        path=path,
        placeholder=bool(payload.get("placeholder")),
        companies=companies,
    )


def matching_event(company: CompanyEvents, filed: date) -> EventWindow | None:
    """Return the first configured window that contains the filing date."""
    for event in company.events:
        if event.start <= filed <= event.end:
            return event
    return None
