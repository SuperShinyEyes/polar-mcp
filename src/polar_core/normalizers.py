"""Normalize versioned Polar response containers into domain records."""

from __future__ import annotations

from statistics import fmean
from typing import Any

from polar_core.clients.base import ApiPage
from polar_core.models import DataDomain


def extract_records(domain: DataDomain, pages: tuple[ApiPage, ...]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for page in pages:
        payload = page.payload
        extracted = _extract_page(domain, payload)
        records.extend(_as_records(extracted))
    return records


def _extract_page(domain: DataDomain, payload: Any) -> Any:
    if not isinstance(payload, dict):
        return payload
    if domain is DataDomain.ACTIVITY:
        activities = payload.get("activities", payload)
        return (
            activities.get("activityDays", activities)
            if isinstance(activities, dict)
            else activities
        )
    if domain is DataDomain.SLEEP:
        return payload.get("nightSleeps", payload.get("sleeps", payload))
    if domain is DataDomain.RECOVERY:
        recovery = payload.get("nightlyRechargeResults", payload)
        if isinstance(recovery, dict):
            return recovery.get("nightlyRechargeResults", recovery)
        return recovery
    if domain is DataDomain.TRAINING:
        return payload.get("trainingSessions", payload)
    if domain is DataDomain.HEART_RATE:
        samples = payload.get("continuousSamples", payload)
        if isinstance(samples, dict):
            return samples.get("heartRateSamplesPerDay", samples)
        return samples
    return payload


def _as_records(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return [item if isinstance(item, dict) else {"value": item} for item in value]
    if isinstance(value, dict):
        return [value]
    return [{"value": value}]


def summarize_heart_rate_record(record: dict[str, Any]) -> dict[str, Any]:
    raw_samples = record.get("samples", [])
    rates: list[float] = []
    if isinstance(raw_samples, list):
        for sample in raw_samples:
            if not isinstance(sample, dict):
                continue
            value = sample.get("heartRate")
            if isinstance(value, (int, float)):
                rates.append(float(value))
    summary: dict[str, Any] = {}
    if "date" in record:
        summary["date"] = record["date"]
    summary["sample_count"] = len(rates)
    if rates:
        summary.update(
            {
                "minimum_bpm": min(rates),
                "average_bpm": round(fmean(rates), 1),
                "maximum_bpm": max(rates),
            }
        )
    return summary


def summarize_long_series(value: Any, *, raw_data: bool, series_threshold: int = 20) -> Any:
    """Replace long numeric arrays with honest statistics unless raw access was confirmed."""

    if raw_data:
        return value
    if isinstance(value, dict):
        return {
            str(key): summarize_long_series(child, raw_data=False)
            for key, child in value.items()
        }
    if isinstance(value, list):
        if len(value) > series_threshold and all(isinstance(item, (int, float)) for item in value):
            numbers = [float(item) for item in value]
            return {
                "sample_count": len(numbers),
                "minimum": min(numbers),
                "average": round(fmean(numbers), 3),
                "maximum": max(numbers),
                "values_omitted": True,
            }
        return [summarize_long_series(child, raw_data=False) for child in value]
    return value
