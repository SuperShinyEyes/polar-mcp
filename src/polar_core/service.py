"""Reusable Polar domain service; adapters only validate strings and call this layer."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from polar_core.clients.base import ApiPage
from polar_core.clients.v4 import AccessLinkV4Client
from polar_core.models import (
    DataDomain,
    DateRange,
    DisclosureGrant,
    Provenance,
    QueryResult,
)
from polar_core.normalizers import (
    extract_records,
    summarize_heart_rate_record,
    summarize_long_series,
)
from polar_core.policy import AccessPolicy
from polar_core.privacy import ShapedValue, bound_nested_sequences, redact_payload

_UNITS: dict[DataDomain, dict[str, str]] = {
    DataDomain.ACTIVITY: {
        "durationMillis": "ms",
        "distanceMeters": "m",
        "calories": "kcal",
        "heartRate": "bpm",
        "steps": "count",
    },
    DataDomain.SLEEP: {
        "durationMillis": "ms",
        "sleepScore": "score (Polar scale)",
        "heartRate": "bpm",
    },
    DataDomain.RECOVERY: {
        "meanNightlyRecoveryRri": "ms",
        "meanNightlyRecoveryRmssd": "ms",
        "heartRate": "bpm",
    },
    DataDomain.TRAINING: {
        "durationMillis": "ms",
        "distanceMeters": "m",
        "calories": "kcal",
        "hrAvg": "bpm",
        "hrMax": "bpm",
        "speed": "m/s",
        "power": "W",
    },
    DataDomain.HEART_RATE: {
        "minimum_bpm": "bpm",
        "average_bpm": "bpm",
        "maximum_bpm": "bpm",
    },
}


class PolarService:
    def __init__(
        self,
        v4: AccessLinkV4Client,
        *,
        policy: AccessPolicy | None = None,
    ) -> None:
        self._v4 = v4
        self._policy = policy or AccessPolicy()

    async def query(
        self,
        domain: DataDomain,
        period: DateRange,
        *,
        disclosure: DisclosureGrant | None = None,
    ) -> QueryResult:
        grant = disclosure or DisclosureGrant()
        self._policy.validate(domain, period, grant)
        pages = await self._fetch(domain, period)
        records = extract_records(domain, pages)

        if domain is DataDomain.HEART_RATE and not grant.raw_data:
            records = [summarize_heart_rate_record(record) for record in records]

        clean_records: list[dict[str, Any]] = []
        nested_truncated = False
        response_size_truncated = False
        item_bytes = 0
        # Reserve room for the stable envelope, provenance, units, and warnings.
        item_byte_budget = int(self._policy.max_serialized_result_bytes * 0.75)
        nested_limit = (
            self._policy.max_raw_nested_items
            if grant.raw_data
            else self._policy.max_nested_items
        )
        for record in records[: self._policy.max_result_items]:
            summarized = summarize_long_series(record, raw_data=grant.raw_data)
            redacted = redact_payload(
                summarized, allow_precise_location=grant.precise_location
            )
            remaining_bytes = item_byte_budget - item_bytes
            if remaining_bytes <= 2:
                response_size_truncated = True
                break
            shaped, byte_reduced = _shape_record_to_byte_budget(
                redacted,
                maximum_items=nested_limit,
                maximum_bytes=remaining_bytes,
            )
            nested_truncated = nested_truncated or shaped.truncated
            response_size_truncated = response_size_truncated or byte_reduced
            if isinstance(shaped.value, dict):
                clean_records.append(shaped.value)
                item_bytes += len(
                    json.dumps(shaped.value, ensure_ascii=False, separators=(",", ":")).encode()
                )

        top_level_truncated = len(records) > self._policy.max_result_items
        warnings: list[str] = []
        if top_level_truncated:
            warnings.append(
                f"Result contained more than {self._policy.max_result_items} records; "
                "later records omitted."
            )
        if nested_truncated:
            warnings.append(f"Nested series were limited to {nested_limit} values.")
        if response_size_truncated:
            warnings.append(
                f"The structured payload was bounded to approximately {item_byte_budget} bytes."
            )
        if not grant.raw_data:
            warnings.append(
                "Long numeric time series are summarized; raw values require explicit consent."
            )

        endpoints = tuple(dict.fromkeys(page.endpoint for page in pages))
        provenance = Provenance(
            provider="Polar AccessLink",
            api_version=self._v4.api_version,
            endpoints=endpoints,
            fetched_at=datetime.now(UTC),
            period=period,
            units=_UNITS[domain],
            precise_location=(
                "included with explicit user confirmation"
                if grant.precise_location
                else "redacted"
            ),
        )
        return QueryResult(
            domain=domain,
            items=tuple(clean_records),
            provenance=provenance,
            truncated=top_level_truncated or nested_truncated or response_size_truncated,
            warnings=tuple(warnings),
        )

    async def _fetch(self, domain: DataDomain, period: DateRange) -> tuple[ApiPage, ...]:
        if domain is DataDomain.ACTIVITY:
            return await self._v4.fetch_activity(period)
        if domain is DataDomain.SLEEP:
            return await self._v4.fetch_sleep(period)
        if domain is DataDomain.RECOVERY:
            return await self._v4.fetch_recovery(period)
        if domain is DataDomain.TRAINING:
            return await self._v4.fetch_training(period)
        if domain is DataDomain.HEART_RATE:
            return await self._v4.fetch_heart_rate(period)
        raise AssertionError(f"Unhandled data domain: {domain}")


def _shape_record_to_byte_budget(
    record: dict[str, Any], *, maximum_items: int, maximum_bytes: int
) -> tuple[ShapedValue, bool]:
    """Fit one record to its remaining envelope budget without splitting JSON values."""

    maximum_nodes = 2_000
    maximum_string_chars = min(4_000, max(1, maximum_bytes // 2))
    was_reduced = False
    while True:
        shaped = bound_nested_sequences(
            record,
            maximum_items=maximum_items,
            maximum_total_nodes=maximum_nodes,
            maximum_string_chars=maximum_string_chars,
        )
        encoded_size = len(
            json.dumps(shaped.value, ensure_ascii=False, separators=(",", ":")).encode()
        )
        if encoded_size <= maximum_bytes:
            if was_reduced and not shaped.truncated:
                shaped = ShapedValue(shaped.value, True)
            return shaped, was_reduced
        was_reduced = True
        maximum_nodes = max(1, maximum_nodes // 2)
        maximum_string_chars = max(1, maximum_string_chars // 2)
