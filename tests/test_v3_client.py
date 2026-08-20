from __future__ import annotations

import unittest

import httpx

from polar_core.clients.v3 import AccessLinkV3Client
from polar_core.models import DateRange


class FakeCredentials:
    async def get_access_token(self, *, force_refresh: bool = False) -> str:
        return "token"


class V3ClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_cardio_range_converts_exclusive_end_to_v3_inclusive_end(self) -> None:
        requests: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(200, json=[])

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
            client = AccessLinkV3Client(
                FakeCredentials(),  # type: ignore[arg-type]
                http_client=http_client,
            )
            pages = await client.fetch_cardio_load(
                DateRange.parse("2026-08-01", "2026-08-04")
            )

        self.assertEqual(len(pages), 1)
        self.assertEqual(requests[0].url.path, "/v3/users/cardio-load/date")
        self.assertEqual(requests[0].url.params["from"], "2026-08-01")
        self.assertEqual(requests[0].url.params["to"], "2026-08-03")

    async def test_exercise_export_encodes_each_identifier_and_sets_media_type(self) -> None:
        requests: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(200, content=b"fit-data")

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
            client = AccessLinkV3Client(
                FakeCredentials(),  # type: ignore[arg-type]
                http_client=http_client,
            )
            content = await client.fetch_exercise_export("user/id", "tx id", "exercise", "fit")

        self.assertEqual(content, b"fit-data")
        self.assertIn("user%2Fid", requests[0].url.raw_path.decode())
        self.assertIn("tx%20id", requests[0].url.raw_path.decode())
        self.assertEqual(requests[0].headers["Accept"], "application/octet-stream")


if __name__ == "__main__":
    unittest.main()
