"""Shared passage and citation fields for all sources."""

import json
from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Annotated, Any, Self

from pydantic import (
    AnyHttpUrl,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StringConstraints,
    TypeAdapter,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_core import from_json


class SourceType(StrEnum):
    """Normalized source names used in handoff files."""

    NEWS = "news"
    SEC_FILING = "sec_filing"
    EARNINGS_CALL = "earnings_call"
    COMPANY_ANNOUNCEMENT = "company_announcement"


NonEmptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
HTTP_URL = TypeAdapter(AnyHttpUrl)


class FinancialDocument(BaseModel):
    """One searchable passage and the information needed to cite it."""

    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    id: NonEmptyText
    company: NonEmptyText | None
    ticker: NonEmptyText | None = None
    event: NonEmptyText | None = None
    source_type: SourceType | None
    title: NonEmptyText | None = None
    contents: NonEmptyText
    source_url: NonEmptyText | None
    published_at: datetime | None = None
    observed_at: datetime | None = None
    section: NonEmptyText | None = None
    speaker: NonEmptyText | None = None
    metadata: dict[str, JsonValue] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def supply_missing_citation_fields(cls, value: Any, info: ValidationInfo) -> Any:
        if (info.context or {}).get("allow_incomplete") and isinstance(value, dict):
            return {"company": None, "source_type": None, "source_url": None, **value}
        return value

    @field_validator("company", "source_type", "source_url")
    @classmethod
    def require_citation_fields(cls, value: str | None, info: ValidationInfo) -> str | None:
        if value is None and not (info.context or {}).get("allow_incomplete"):
            raise ValueError("field is required for a complete citation")
        return value

    @field_validator("source_url")
    @classmethod
    def validate_source_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        url = HTTP_URL.validate_python(value)
        if url.username is not None or url.password is not None:
            raise ValueError("citation URL cannot contain credentials")
        return str(url)

    @field_validator("published_at", "observed_at", mode="before")
    @classmethod
    def validate_timestamp_input(cls, value: object) -> object:
        if isinstance(value, str):
            return datetime.fromisoformat(value.strip())
        if value is not None and not isinstance(value, date):
            raise ValueError("expected an ISO 8601 date or datetime")
        return value

    @field_validator("published_at", "observed_at")
    @classmethod
    def normalize_timestamp(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        try:
            return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
        except OverflowError as error:
            raise ValueError("timestamp falls outside the UTC datetime range") from error

    @field_validator("metadata")
    @classmethod
    def validate_metadata(cls, value: dict[str, JsonValue]) -> dict[str, JsonValue]:
        json.dumps(value, allow_nan=False)
        return value

    @property
    def citation_time(self) -> datetime | None:
        """Prefer publication time and fall back to observation time."""
        return self.published_at or self.observed_at

    def to_jsonl(self) -> str:
        """Serialize one record without its trailing newline."""
        return self.model_dump_json()

    @classmethod
    def from_jsonl(cls, line: str, *, allow_incomplete: bool = True) -> Self:
        """Parse one record, optionally accepting missing citation fields."""
        record = from_json(line, allow_inf_nan=False)
        return cls.model_validate(record, context={"allow_incomplete": allow_incomplete})
