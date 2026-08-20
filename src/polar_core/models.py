"""Transport-independent models used by the core and every adapter."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from typing import Any

from polar_core.errors import PolicyViolation


class DataDomain(StrEnum):
    ACTIVITY = "activity"
    SLEEP = "sleep"
    RECOVERY = "recovery"
    TRAINING = "training"
    HEART_RATE = "heart_rate"


@dataclass(frozen=True, slots=True)
class DateRange:
    """An inclusive-start, exclusive-end range, matching AccessLink v4."""

    start: date
    end: date

    def __post_init__(self) -> None:
        if self.end <= self.start:
            raise PolicyViolation("end_date must be later than start_date (end is exclusive)")

    @classmethod
    def parse(cls, start: str | date, end: str | date) -> DateRange:
        try:
            parsed_start = date.fromisoformat(start) if isinstance(start, str) else start
            parsed_end = date.fromisoformat(end) if isinstance(end, str) else end
        except ValueError as exc:
            raise PolicyViolation("dates must use ISO 8601 YYYY-MM-DD format") from exc
        return cls(start=parsed_start, end=parsed_end)

    @property
    def days(self) -> int:
        return (self.end - self.start).days

    def chunks(self, maximum_days: int) -> tuple[DateRange, ...]:
        if maximum_days < 1:
            raise ValueError("maximum_days must be positive")
        chunks: list[DateRange] = []
        cursor = self.start
        while cursor < self.end:
            chunk_end = min(cursor + timedelta(days=maximum_days), self.end)
            chunks.append(DateRange(cursor, chunk_end))
            cursor = chunk_end
        return tuple(chunks)

    def as_params(self) -> dict[str, str]:
        return {"from": self.start.isoformat(), "to": self.end.isoformat()}


@dataclass(frozen=True, slots=True)
class DisclosureGrant:
    """A non-agent disclosure decision recorded by an authenticated user flow.

    Merely setting ``raw_data`` or ``precise_location`` in code is insufficient.  The caller must
    also state that the current user explicitly confirmed that disclosure.  Agent adapters never
    accept this object.
    """

    raw_data: bool = False
    precise_location: bool = False
    user_confirmed: bool = False

    def validate(self) -> None:
        if (self.raw_data or self.precise_location) and not self.user_confirmed:
            raise PolicyViolation(
                "raw or precise-location data requires explicit confirmation in an "
                "authenticated flow"
            )


@dataclass(frozen=True, slots=True)
class Provenance:
    provider: str
    api_version: str
    endpoints: tuple[str, ...]
    fetched_at: datetime
    period: DateRange
    units: dict[str, str]
    precise_location: str = "redacted"

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "api_version": self.api_version,
            "endpoints": list(self.endpoints),
            "fetched_at": self.fetched_at.astimezone(UTC).isoformat(),
            "date_range": {
                "start": self.period.start.isoformat(),
                "end": self.period.end.isoformat(),
                "end_inclusive": False,
            },
            "units": dict(self.units),
            "precise_location": self.precise_location,
        }


@dataclass(frozen=True, slots=True)
class QueryResult:
    domain: DataDomain
    items: tuple[dict[str, Any], ...]
    provenance: Provenance
    truncated: bool = False
    warnings: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return {
            "domain": self.domain.value,
            "items": list(self.items),
            "item_count": len(self.items),
            "truncated": self.truncated,
            "warnings": list(self.warnings),
            "provenance": self.provenance.to_dict(),
        }
