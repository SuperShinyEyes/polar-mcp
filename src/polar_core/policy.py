"""Central request and disclosure limits shared by all adapters."""

from __future__ import annotations

from dataclasses import dataclass, field

from polar_core.errors import PolicyViolation
from polar_core.models import DataDomain, DateRange, DisclosureGrant


@dataclass(frozen=True, slots=True)
class AccessPolicy:
    max_range_days: dict[DataDomain, int] = field(
        default_factory=lambda: {
            DataDomain.ACTIVITY: 31,
            DataDomain.SLEEP: 30,
            DataDomain.RECOVERY: 28,
            DataDomain.TRAINING: 31,
            DataDomain.HEART_RATE: 30,
        }
    )
    max_result_items: int = 100
    max_nested_items: int = 200
    max_raw_nested_items: int = 2_000
    max_serialized_result_bytes: int = 100_000

    def validate(
        self,
        domain: DataDomain,
        period: DateRange,
        disclosure: DisclosureGrant,
    ) -> None:
        disclosure.validate()
        maximum = self.max_range_days[domain]
        if period.days > maximum:
            raise PolicyViolation(
                f"{domain.value} queries are limited to {maximum} days; requested {period.days}"
            )
        if (
            self.max_result_items < 1
            or self.max_nested_items < 1
            or self.max_serialized_result_bytes < 10_000
        ):
            raise PolicyViolation("response policy limits must be positive")
