"""Privacy filtering and deterministic response-size shaping."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


def _canonical_key(key: object) -> str:
    return re.sub(r"[^a-z0-9]", "", str(key).lower())


# Values with these keys must never cross an agent boundary.  Training-session identifiers are
# deliberately not on the list; they identify a record, not a Polar account.
_SECRET_OR_SUBJECT_KEYS = {
    "accesstoken",
    "refreshtoken",
    "authorization",
    "clientsecret",
    "clientid",
    "password",
    "secret",
    "token",
    "userid",
    "polaruserid",
    "memberid",
    "customerid",
    "email",
    "deviceid",
    "deviceuuid",
    "uuid",
}

_LOCATION_KEYS = {
    "latitude",
    "longitude",
    "lat",
    "lon",
    "lng",
    "location",
    "startlocation",
    "endlocation",
    "coordinates",
    "coordinate",
    "gps",
    "gpsdata",
    "route",
    "routes",
    "polyline",
}


def _is_secret_or_subject_key(canonical: str) -> bool:
    return canonical in _SECRET_OR_SUBJECT_KEYS or canonical.endswith(
        (
            "accesstoken",
            "refreshtoken",
            "clientsecret",
            "userid",
            "memberid",
            "customerid",
            "deviceid",
            "deviceuuid",
        )
    )


def _is_location_key(canonical: str) -> bool:
    return (
        canonical in _LOCATION_KEYS
        or canonical.endswith(("latitude", "longitude", "location"))
        or "coordinate" in canonical
        or canonical.startswith("gps")
    )


def redact_payload(value: Any, *, allow_precise_location: bool = False) -> Any:
    """Copy a JSON-like value while omitting credentials, identifiers, and location."""

    if isinstance(value, dict):
        clean: dict[str, Any] = {}
        for key, child in value.items():
            canonical = _canonical_key(key)
            if _is_secret_or_subject_key(canonical):
                continue
            if not allow_precise_location and _is_location_key(canonical):
                continue
            clean[str(key)] = redact_payload(
                child, allow_precise_location=allow_precise_location
            )
        return clean
    if isinstance(value, (list, tuple)):
        return [
            redact_payload(child, allow_precise_location=allow_precise_location)
            for child in value
        ]
    return value


@dataclass(frozen=True, slots=True)
class ShapedValue:
    value: Any
    truncated: bool


def bound_nested_sequences(
    value: Any,
    *,
    maximum_items: int,
    maximum_total_nodes: int = 2_000,
    maximum_string_chars: int = 4_000,
    maximum_depth: int = 20,
) -> ShapedValue:
    """Bound sequences, total nodes, strings, and depth in a JSON-like value."""

    if min(maximum_items, maximum_total_nodes, maximum_string_chars, maximum_depth) < 1:
        raise ValueError("all response bounds must be positive")

    truncated = False
    visited_nodes = 0
    omitted = object()

    def visit(current: Any, depth: int) -> Any:
        nonlocal truncated, visited_nodes
        if depth > maximum_depth or visited_nodes >= maximum_total_nodes:
            truncated = True
            return omitted
        visited_nodes += 1
        if isinstance(current, dict):
            result: dict[str, Any] = {}
            for key, child in current.items():
                shaped_child = visit(child, depth + 1)
                if shaped_child is omitted:
                    break
                result[str(key)] = shaped_child
            return result
        if isinstance(current, (list, tuple)):
            if len(current) > maximum_items:
                truncated = True
            result_list: list[Any] = []
            for child in current[:maximum_items]:
                shaped_child = visit(child, depth + 1)
                if shaped_child is omitted:
                    break
                result_list.append(shaped_child)
            return result_list
        if isinstance(current, str) and len(current) > maximum_string_chars:
            truncated = True
            return current[:maximum_string_chars]
        return current

    shaped = visit(value, 0)
    return ShapedValue(None if shaped is omitted else shaped, truncated)


def contains_forbidden_keys(value: Any, *, allow_precise_location: bool = False) -> bool:
    """Return whether a JSON-like object still has a forbidden key (useful for QA)."""

    if isinstance(value, dict):
        for key, child in value.items():
            canonical = _canonical_key(key)
            if _is_secret_or_subject_key(canonical):
                return True
            if not allow_precise_location and _is_location_key(canonical):
                # The result envelope may explicitly attest that location was redacted.
                if not (canonical == "preciselocation" and child == "redacted"):
                    return True
            if contains_forbidden_keys(child, allow_precise_location=allow_precise_location):
                return True
    elif isinstance(value, (list, tuple)):
        return any(
            contains_forbidden_keys(child, allow_precise_location=allow_precise_location)
            for child in value
        )
    return False
