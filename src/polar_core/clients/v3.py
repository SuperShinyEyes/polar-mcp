"""Complementary AccessLink v3 client kept behind a version-specific boundary."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from urllib.parse import quote

import httpx

from polar_core.auth import CredentialManager
from polar_core.clients.base import ApiPage
from polar_core.errors import PolarAPIError
from polar_core.models import DateRange

V3_BASE_URL = "https://www.polaraccesslink.com/v3"


class AccessLinkV3Client:
    """Narrow v3 complement for resources not available in v4.

    This class is deliberately not used by agent adapters yet.  It establishes the isolation point
    for Cardio Load, SleepWise, and exercise exports without leaking v3 shapes into tool results.
    """

    api_version = "v3"

    def __init__(
        self,
        credentials: CredentialManager,
        *,
        http_client: httpx.AsyncClient | None = None,
        base_url: str = V3_BASE_URL,
    ) -> None:
        self._credentials = credentials
        self._http_client = http_client
        self._base_url = base_url.rstrip("/")

    async def fetch_cardio_load(self, period: DateRange) -> tuple[ApiPage, ...]:
        endpoint = "/users/cardio-load/date"
        # The v3 range endpoint treats both dates as inclusive; convert from the core's
        # exclusive-end convention at this version boundary.
        params = {
            "from": period.start.isoformat(),
            "to": (period.end - timedelta(days=1)).isoformat(),
        }
        return (ApiPage(endpoint, await self._get_json(endpoint, params=params)),)

    async def fetch_sleepwise_alertness(self) -> tuple[ApiPage, ...]:
        # Polar defines this v3 endpoint without date parameters and returns its available window.
        endpoint = "/users/sleepwise/alertness"
        payload = await self._get_json(endpoint)
        return (ApiPage(endpoint, payload),)

    async def fetch_exercise_export(
        self,
        polar_user_id: str,
        transaction_id: str,
        exercise_id: str,
        file_type: str = "fit",
    ) -> bytes:
        """Fetch an export for an explicit non-agent flow.

        The identifier and format are strictly encoded/allow-listed.  No adapter in this repository
        calls this method.
        """

        normalized_type = file_type.lower()
        if normalized_type not in {"fit", "tcx", "gpx"}:
            raise ValueError("file_type must be fit, tcx, or gpx")
        encoded_values = [
            quote(value, safe="")
            for value in (polar_user_id, transaction_id, exercise_id)
        ]
        user, transaction, exercise = encoded_values
        endpoint = (
            f"/users/{user}/exercise-transactions/{transaction}/exercises/"
            f"{exercise}/{normalized_type}"
        )
        accept = {
            "fit": "application/octet-stream",
            "tcx": "application/vnd.garmin.tcx+xml",
            "gpx": "application/gpx+xml",
        }[normalized_type]
        response = await self._get(endpoint, accept=accept)
        if not 200 <= response.status_code < 300:
            raise PolarAPIError(response.status_code, endpoint)
        return response.content

    async def _get_json(
        self, endpoint: str, *, params: dict[str, str] | None = None
    ) -> dict[str, Any] | list[Any]:
        response = await self._get(endpoint, params=params)
        if not 200 <= response.status_code < 300:
            raise PolarAPIError(response.status_code, endpoint)
        try:
            payload = response.json()
        except ValueError as exc:
            raise PolarAPIError(response.status_code, endpoint) from exc
        if not isinstance(payload, (dict, list)):
            raise PolarAPIError(response.status_code, endpoint)
        return payload

    async def _get(
        self,
        endpoint: str,
        *,
        params: dict[str, str] | None = None,
        accept: str = "application/json",
    ) -> httpx.Response:
        if not endpoint.startswith("/") or "://" in endpoint or ".." in endpoint:
            raise ValueError("endpoint must be a relative absolute path")
        token = await self._credentials.get_access_token()
        headers = {"Accept": accept, "Authorization": f"Bearer {token}"}
        url = f"{self._base_url}{endpoint}"
        try:
            if self._http_client is not None:
                return await self._http_client.get(url, params=params, headers=headers)
            async with httpx.AsyncClient(timeout=30.0) as client:
                return await client.get(url, params=params, headers=headers)
        except httpx.HTTPError as exc:
            raise PolarAPIError(0, endpoint) from exc
