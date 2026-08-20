from __future__ import annotations

import unittest
from collections.abc import Callable

import httpx

from polar_core.cache import MemoryTTLCache
from polar_core.clients.v4 import AccessLinkV4Client
from polar_core.models import DateRange


class FakeCredentials:
    def __init__(self) -> None:
        self.force_refresh_calls: list[bool] = []

    async def get_access_token(self, *, force_refresh: bool = False) -> str:
        self.force_refresh_calls.append(force_refresh)
        return "new-token" if force_refresh else "old-token"


class V4ClientTests(unittest.IsolatedAsyncioTestCase):
    async def _client(
        self, handler: Callable[[httpx.Request], httpx.Response]
    ) -> tuple[AccessLinkV4Client, FakeCredentials, httpx.AsyncClient]:
        credentials = FakeCredentials()
        http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        client = AccessLinkV4Client(
            credentials,  # type: ignore[arg-type]
            http_client=http_client,
            cache=MemoryTTLCache(),
        )
        return client, credentials, http_client

    async def test_detail_features_are_split_into_one_day_requests(self) -> None:
        requests: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(200, json={"trainingSessions": []})

        client, _, http_client = await self._client(handler)
        try:
            pages = await client.fetch_training(DateRange.parse("2026-08-01", "2026-08-04"))
        finally:
            await http_client.aclose()

        self.assertEqual(len(pages), 3)
        self.assertEqual(len(requests), 3)
        self.assertEqual(
            [request.url.params["from"] for request in requests],
            ["2026-08-01", "2026-08-02", "2026-08-03"],
        )
        self.assertEqual(requests[0].url.params.get_list("features"), [
            "statistics",
            "zones",
            "training-load-report",
        ])
        self.assertNotIn("routes", requests[0].url.params.get_list("features"))

    async def test_401_forces_one_refresh_without_exposing_token_in_error(self) -> None:
        seen_authorizations: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            authorization = request.headers["Authorization"]
            seen_authorizations.append(authorization)
            if authorization == "Bearer old-token":
                return httpx.Response(401, json={"access_token": "upstream-secret"})
            return httpx.Response(200, json={"nightlyRechargeResults": []})

        client, credentials, http_client = await self._client(handler)
        try:
            await client.fetch_recovery(DateRange.parse("2026-08-01", "2026-08-02"))
        finally:
            await http_client.aclose()

        self.assertEqual(credentials.force_refresh_calls, [False, True])
        self.assertEqual(seen_authorizations, ["Bearer old-token", "Bearer new-token"])

    async def test_identical_request_is_served_from_memory_cache(self) -> None:
        call_count = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal call_count
            call_count += 1
            return httpx.Response(200, json={"nightSleeps": []})

        client, _, http_client = await self._client(handler)
        period = DateRange.parse("2026-08-01", "2026-08-02")
        try:
            await client.fetch_sleep(period)
            await client.fetch_sleep(period)
        finally:
            await http_client.aclose()

        self.assertEqual(call_count, 1)


if __name__ == "__main__":
    unittest.main()

