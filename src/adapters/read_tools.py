"""The common read-only function surface used by MCP and Agent SDK adapters."""

from __future__ import annotations

from typing import Any

from polar_core.models import DataDomain, DateRange
from polar_core.service import PolarService


class ReadOnlyPolarTools:
    """No authentication, raw-data, or location operation belongs on this surface."""

    def __init__(self, service: PolarService) -> None:
        self._service = service

    async def get_activity(self, start_date: str, end_date: str) -> dict[str, Any]:
        return await self._query(DataDomain.ACTIVITY, start_date, end_date)

    async def get_sleep(self, start_date: str, end_date: str) -> dict[str, Any]:
        return await self._query(DataDomain.SLEEP, start_date, end_date)

    async def get_recovery(self, start_date: str, end_date: str) -> dict[str, Any]:
        return await self._query(DataDomain.RECOVERY, start_date, end_date)

    async def get_training_sessions(self, start_date: str, end_date: str) -> dict[str, Any]:
        return await self._query(DataDomain.TRAINING, start_date, end_date)

    async def get_heart_rate(self, start_date: str, end_date: str) -> dict[str, Any]:
        return await self._query(DataDomain.HEART_RATE, start_date, end_date)

    async def _query(
        self, domain: DataDomain, start_date: str, end_date: str
    ) -> dict[str, Any]:
        period = DateRange.parse(start_date, end_date)
        # The default DisclosureGrant is deliberate.  Adapters cannot elevate it.
        result = await self._service.query(domain, period)
        return result.to_dict()

