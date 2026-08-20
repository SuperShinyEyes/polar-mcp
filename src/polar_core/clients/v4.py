"""Polar AccessLink Dynamic API v4 client.

Only GET operations exist here.  OAuth exchange and refresh live in ``polar_core.auth`` and are not
reachable from an agent tool.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

import httpx

from polar_core.auth import CredentialManager
from polar_core.cache import AsyncCache, MemoryTTLCache
from polar_core.clients.base import ApiPage
from polar_core.errors import PolarAPIError
from polar_core.models import DateRange

V4_BASE_URL = "https://www.polaraccesslink.com/v4/data"


class AccessLinkV4Client:
    api_version = "v4"

    def __init__(
        self,
        credentials: CredentialManager,
        *,
        http_client: httpx.AsyncClient | None = None,
        cache: AsyncCache | None = None,
        cache_ttl_seconds: int = 300,
        base_url: str = V4_BASE_URL,
    ) -> None:
        self._credentials = credentials
        self._http_client = http_client
        self._cache = cache if cache is not None else MemoryTTLCache()
        self._cache_ttl_seconds = cache_ttl_seconds
        self._base_url = base_url.rstrip("/")

    async def fetch_activity(self, period: DateRange) -> tuple[ApiPage, ...]:
        # v4 permits only one day when any feature is requested.  Physical information is omitted;
        # it is unnecessary for activity questions and contains extra personal attributes.
        return await self._fetch_period(
            "/activity/list",
            period,
            maximum_api_days=1,
            features=("samples", "activity-target"),
        )

    async def fetch_sleep(self, period: DateRange) -> tuple[ApiPage, ...]:
        return await self._fetch_period(
            "/sleeps",
            period,
            maximum_api_days=1,
            features=("sleep-result", "sleep-evaluation", "sleep-score"),
        )

    async def fetch_recovery(self, period: DateRange) -> tuple[ApiPage, ...]:
        # Summary fields are returned without the optional raw samples feature (maximum 28 days).
        return await self._fetch_period(
            "/nightly-recharge-results", period, maximum_api_days=28
        )

    async def fetch_training(self, period: DateRange) -> tuple[ApiPage, ...]:
        # No samples, routes, or physical-information features cross the default boundary.
        return await self._fetch_period(
            "/training-sessions/list",
            period,
            maximum_api_days=1,
            features=("statistics", "zones", "training-load-report"),
        )

    async def fetch_heart_rate(self, period: DateRange) -> tuple[ApiPage, ...]:
        return await self._fetch_period(
            "/continuous-samples",
            period,
            maximum_api_days=30,
            features=("heart-rate-samples",),
        )

    async def _fetch_period(
        self,
        endpoint: str,
        period: DateRange,
        *,
        maximum_api_days: int,
        features: tuple[str, ...] = (),
    ) -> tuple[ApiPage, ...]:
        pages: list[ApiPage] = []
        for chunk in period.chunks(maximum_api_days):
            params: dict[str, str | list[str]] = {
                key: value for key, value in chunk.as_params().items()
            }
            if features:
                params["features"] = list(features)
            payload = await self._get_json(endpoint, params=params)
            pages.append(ApiPage(endpoint=endpoint, payload=payload))
        return tuple(pages)

    async def _get_json(
        self, endpoint: str, *, params: dict[str, str | list[str]]
    ) -> dict[str, Any] | list[Any]:
        if not endpoint.startswith("/") or "://" in endpoint or ".." in endpoint:
            raise ValueError("endpoint must be a relative absolute path")
        cache_material = json.dumps(
            [self.api_version, endpoint, sorted((key, value) for key, value in params.items())],
            separators=(",", ":"),
        )
        cache_key = hashlib.sha256(cache_material.encode()).hexdigest()
        cached = await self._cache.get(cache_key)
        if isinstance(cached, (dict, list)):
            return cached

        response = await self._authenticated_get(endpoint, params=params, force_refresh=False)
        if response.status_code == 401:
            response = await self._authenticated_get(endpoint, params=params, force_refresh=True)
        if not 200 <= response.status_code < 300:
            raise PolarAPIError(response.status_code, endpoint)
        try:
            payload = response.json()
        except ValueError as exc:
            raise PolarAPIError(response.status_code, endpoint) from exc
        if not isinstance(payload, (dict, list)):
            raise PolarAPIError(response.status_code, endpoint)
        await self._cache.set(cache_key, payload, ttl_seconds=self._cache_ttl_seconds)
        return payload

    async def _authenticated_get(
        self,
        endpoint: str,
        *,
        params: dict[str, str | list[str]],
        force_refresh: bool,
    ) -> httpx.Response:
        token = await self._credentials.get_access_token(force_refresh=force_refresh)
        headers = {"Accept": "application/json", "Authorization": f"Bearer {token}"}
        url = f"{self._base_url}{endpoint}"
        try:
            if self._http_client is not None:
                return await self._http_client.get(url, params=params, headers=headers)
            async with httpx.AsyncClient(timeout=30.0) as client:
                return await client.get(url, params=params, headers=headers)
        except httpx.HTTPError as exc:
            raise PolarAPIError(0, endpoint) from exc
