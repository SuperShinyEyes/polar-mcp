from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx

from polar_core.auth import (
    CredentialManager,
    FileTokenStore,
    InMemoryTokenStore,
    OAuthToken,
    PolarOAuthClient,
)
from polar_core.errors import AuthenticationRequired, InsecureTokenStore


class FakeRefresher:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def refresh(self, refresh_token: str) -> OAuthToken:
        self.calls.append(refresh_token)
        return OAuthToken(
            "new-access",
            "rotated-refresh",
            datetime.now(UTC) + timedelta(hours=12),
        )


class CredentialManagerTests(unittest.IsolatedAsyncioTestCase):
    async def test_refreshes_expiring_token_and_saves_rotation(self) -> None:
        store = InMemoryTokenStore(
            OAuthToken(
                "old-access",
                "old-refresh",
                datetime.now(UTC) + timedelta(seconds=10),
            )
        )
        refresher = FakeRefresher()
        manager = CredentialManager(store, refresher, refresh_leeway_seconds=60)

        access = await manager.get_access_token()

        self.assertEqual(access, "new-access")
        self.assertEqual(refresher.calls, ["old-refresh"])
        saved = await store.load()
        self.assertIsNotNone(saved)
        assert saved is not None
        self.assertEqual(saved.refresh_token, "rotated-refresh")

    async def test_missing_token_requires_authentication(self) -> None:
        manager = CredentialManager(InMemoryTokenStore(), FakeRefresher())
        with self.assertRaises(AuthenticationRequired):
            await manager.get_access_token()


class FileTokenStoreTests(unittest.IsolatedAsyncioTestCase):
    async def test_round_trip_uses_owner_only_permissions(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "nested" / "tokens.json"
            store = FileTokenStore(path)
            original = OAuthToken(
                "access-value",
                "refresh-value",
                datetime.now(UTC) + timedelta(hours=12),
                scopes=("sleep:read",),
            )

            await store.save(original)
            loaded = await store.load()

            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertIsNotNone(loaded)
            assert loaded is not None
            self.assertEqual(loaded.access_token, "access-value")
            self.assertNotIn("access-value", repr(loaded))

    async def test_rejects_group_readable_token_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tokens.json"
            path.write_text(json.dumps({"access_token": "value"}), encoding="utf-8")
            os.chmod(path, 0o640)
            with self.assertRaises(InsecureTokenStore):
                await FileTokenStore(path).load()


class OAuthClientTests(unittest.IsolatedAsyncioTestCase):
    def test_authorization_url_has_state_and_scopes(self) -> None:
        url = PolarOAuthClient.authorization_url(
            "client", "http://localhost/callback", "random-state", scopes=("sleep:read",)
        )
        params = parse_qs(urlparse(url).query)
        self.assertEqual(params["state"], ["random-state"])
        self.assertEqual(params["scope"], ["sleep:read"])
        self.assertNotIn("secret", params)

    async def test_refresh_preserves_refresh_token_when_not_rotated(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            self.assertTrue(request.headers["Authorization"].startswith("Basic "))
            return httpx.Response(
                200,
                json={"access_token": "next", "expires_in": 43199, "scope": "sleep:read"},
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            oauth = PolarOAuthClient("client", "client-secret", http_client=client)
            token = await oauth.refresh("existing-refresh")

        self.assertEqual(token.access_token, "next")
        self.assertEqual(token.refresh_token, "existing-refresh")


if __name__ == "__main__":
    unittest.main()

