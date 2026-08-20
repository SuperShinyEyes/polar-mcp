"""OAuth and credential refresh owned by the reusable Polar core."""

from __future__ import annotations

import asyncio
import json
import os
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlencode

import httpx

from polar_core.errors import (
    AuthenticationError,
    AuthenticationRequired,
    InsecureTokenStore,
)

AUTHORIZATION_ENDPOINT = "https://flow.polar.com/oauth2/authorization"
TOKEN_ENDPOINT = "https://auth.polar.com/oauth/token"  # noqa: S105 - endpoint, not a token

DEFAULT_SCOPES = (
    "activity:read",
    "continuous_samples:read",
    "nightly_recharge:read",
    "sleep:read",
    "training_sessions:read",
)


@dataclass(slots=True)
class OAuthToken:
    """OAuth material whose representation never includes either token value."""

    access_token: str = field(repr=False)
    refresh_token: str | None = field(default=None, repr=False)
    expires_at: datetime | None = None
    token_type: str = "bearer"  # noqa: S105 - OAuth scheme name, not a credential
    scopes: tuple[str, ...] = ()

    @classmethod
    def from_oauth_response(
        cls,
        payload: dict[str, Any],
        *,
        previous_refresh_token: str | None = None,
        now: datetime | None = None,
    ) -> OAuthToken:
        access_token = payload.get("access_token")
        if not isinstance(access_token, str) or not access_token:
            raise AuthenticationError("Polar token response did not include an access token")

        refresh_value = payload.get("refresh_token", previous_refresh_token)
        refresh_token = refresh_value if isinstance(refresh_value, str) and refresh_value else None
        expires_in = payload.get("expires_in")
        expires_at: datetime | None = None
        if isinstance(expires_in, (int, float)):
            expires_at = (now or datetime.now(UTC)) + timedelta(seconds=float(expires_in))

        raw_scope = payload.get("scope", "")
        if isinstance(raw_scope, str):
            scopes = tuple(part for part in raw_scope.replace(",", " ").split() if part)
        elif isinstance(raw_scope, list):
            scopes = tuple(str(part) for part in raw_scope)
        else:
            scopes = ()

        return cls(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_at=expires_at,
            token_type=str(payload.get("token_type", "bearer")),
            scopes=scopes,
        )

    def is_expiring(self, *, leeway_seconds: int = 60, now: datetime | None = None) -> bool:
        if self.expires_at is None:
            return False
        current = now or datetime.now(UTC)
        expires_at = self.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        return expires_at <= current + timedelta(seconds=leeway_seconds)

    def to_storage_dict(self) -> dict[str, Any]:
        return {
            "access_token": self.access_token,
            "refresh_token": self.refresh_token,
            "expires_at": self.expires_at.astimezone(UTC).isoformat() if self.expires_at else None,
            "token_type": self.token_type,
            "scopes": list(self.scopes),
        }

    @classmethod
    def from_storage_dict(cls, payload: dict[str, Any]) -> OAuthToken:
        raw_expires_at = payload.get("expires_at")
        expires_at = (
            datetime.fromisoformat(raw_expires_at) if isinstance(raw_expires_at, str) else None
        )
        access_token = payload.get("access_token")
        if not isinstance(access_token, str) or not access_token:
            raise AuthenticationRequired("The Polar token file has no access token")
        raw_refresh = payload.get("refresh_token")
        raw_scopes = payload.get("scopes", [])
        return cls(
            access_token=access_token,
            refresh_token=raw_refresh if isinstance(raw_refresh, str) else None,
            expires_at=expires_at,
            token_type=str(payload.get("token_type", "bearer")),
            scopes=(
                tuple(str(scope) for scope in raw_scopes)
                if isinstance(raw_scopes, list)
                else ()
            ),
        )


class TokenStore(Protocol):
    async def load(self) -> OAuthToken | None: ...

    async def save(self, token: OAuthToken) -> None: ...


class InMemoryTokenStore:
    def __init__(self, token: OAuthToken | None = None) -> None:
        self._token = token

    async def load(self) -> OAuthToken | None:
        return self._token

    async def save(self, token: OAuthToken) -> None:
        self._token = token


class FileTokenStore:
    """Opt-in local single-user storage with strict owner-only permissions.

    Multi-user or hosted applications must provide an encrypted ``TokenStore`` implementation;
    this file store exists only for the local CLI/MCP proof-of-concept boundary.
    """

    def __init__(self, path: Path) -> None:
        self.path = path.expanduser()

    async def load(self) -> OAuthToken | None:
        return await asyncio.to_thread(self._load_sync)

    def _load_sync(self) -> OAuthToken | None:
        try:
            stat_result = self.path.stat()
        except FileNotFoundError:
            return None
        if stat_result.st_mode & 0o077:
            raise InsecureTokenStore(
                f"Refusing token file with group/other permissions: {self.path}; run chmod 600"
            )
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise AuthenticationRequired("The Polar token file could not be read") from exc
        if not isinstance(payload, dict):
            raise AuthenticationRequired("The Polar token file has an invalid format")
        return OAuthToken.from_storage_dict(payload)

    async def save(self, token: OAuthToken) -> None:
        await asyncio.to_thread(self._save_sync, token)

    def _save_sync(self, token: OAuthToken) -> None:
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            os.chmod(self.path.parent, 0o700)
        except OSError:
            pass
        temporary_path = self.path.with_name(f".{self.path.name}.{secrets.token_hex(8)}.tmp")
        data = json.dumps(token.to_storage_dict(), separators=(",", ":")).encode("utf-8")
        descriptor: int | None = None
        try:
            descriptor = os.open(temporary_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            os.write(descriptor, data)
            os.fsync(descriptor)
            os.close(descriptor)
            descriptor = None
            os.replace(temporary_path, self.path)
            os.chmod(self.path, 0o600)
        finally:
            if descriptor is not None:
                os.close(descriptor)
            try:
                temporary_path.unlink()
            except FileNotFoundError:
                pass


class PolarOAuthClient:
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        *,
        http_client: httpx.AsyncClient | None = None,
        token_endpoint: str = TOKEN_ENDPOINT,
    ) -> None:
        if not client_id or not client_secret:
            raise ValueError("Polar client ID and secret are required")
        self._client_id = client_id
        self._client_secret = client_secret
        self._http_client = http_client
        self._token_endpoint = token_endpoint

    @staticmethod
    def authorization_url(
        client_id: str,
        redirect_uri: str,
        state: str,
        *,
        scopes: tuple[str, ...] = DEFAULT_SCOPES,
    ) -> str:
        if not client_id or not redirect_uri or not state:
            raise ValueError("client_id, redirect_uri, and state are required")
        query = urlencode(
            {
                "response_type": "code",
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "scope": " ".join(scopes),
                "state": state,
            }
        )
        return f"{AUTHORIZATION_ENDPOINT}?{query}"

    async def exchange_code(self, code: str, redirect_uri: str) -> OAuthToken:
        return await self._request_token(
            {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri}
        )

    async def refresh(self, refresh_token: str) -> OAuthToken:
        return await self._request_token(
            {"grant_type": "refresh_token", "refresh_token": refresh_token},
            previous_refresh_token=refresh_token,
        )

    async def _request_token(
        self,
        form: dict[str, str],
        *,
        previous_refresh_token: str | None = None,
    ) -> OAuthToken:
        async def request(client: httpx.AsyncClient) -> httpx.Response:
            return await client.post(
                self._token_endpoint,
                data=form,
                auth=httpx.BasicAuth(self._client_id, self._client_secret),
                headers={"Accept": "application/json"},
            )

        try:
            if self._http_client is None:
                async with httpx.AsyncClient(timeout=20.0) as client:
                    response = await request(client)
            else:
                response = await request(self._http_client)
        except httpx.HTTPError as exc:
            raise AuthenticationError("Could not contact Polar authentication") from exc
        if not 200 <= response.status_code < 300:
            raise AuthenticationError(
                f"Polar authentication failed with HTTP {response.status_code}"
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise AuthenticationError("Polar returned an invalid token response") from exc
        if not isinstance(payload, dict):
            raise AuthenticationError("Polar returned an invalid token response")
        return OAuthToken.from_oauth_response(
            payload, previous_refresh_token=previous_refresh_token
        )


class OAuthRefresher(Protocol):
    async def refresh(self, refresh_token: str) -> OAuthToken: ...


class CredentialManager:
    """Serializes refreshes so concurrent API calls cannot rotate a token repeatedly."""

    def __init__(
        self,
        store: TokenStore,
        oauth_client: OAuthRefresher,
        *,
        refresh_leeway_seconds: int = 60,
    ) -> None:
        self._store = store
        self._oauth_client = oauth_client
        self._refresh_leeway_seconds = refresh_leeway_seconds
        self._lock = asyncio.Lock()

    async def get_access_token(self, *, force_refresh: bool = False) -> str:
        async with self._lock:
            token = await self._store.load()
            if token is None:
                raise AuthenticationRequired("Connect a Polar account with polar-auth first")
            if not force_refresh and not token.is_expiring(
                leeway_seconds=self._refresh_leeway_seconds
            ):
                return token.access_token
            if not token.refresh_token:
                raise AuthenticationRequired(
                    "The Polar credential cannot be refreshed; reconnect it"
                )
            refreshed = await self._oauth_client.refresh(token.refresh_token)
            await self._store.save(refreshed)
            return refreshed.access_token
