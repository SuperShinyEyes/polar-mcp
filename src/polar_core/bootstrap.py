"""Composition root for local adapters.

Hosted applications should construct these objects with their own encrypted, per-user TokenStore.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

from polar_core.auth import CredentialManager, FileTokenStore, PolarOAuthClient
from polar_core.clients.v4 import AccessLinkV4Client
from polar_core.errors import ConfigurationError
from polar_core.service import PolarService


def default_token_path() -> Path:
    override = os.environ.get("POLAR_TOKEN_FILE")
    if override:
        return Path(override).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "polar-mcp" / "tokens.json"
    config_home = os.environ.get("XDG_CONFIG_HOME")
    base = Path(config_home).expanduser() if config_home else Path.home() / ".config"
    return base / "polar-mcp" / "tokens.json"


@dataclass(frozen=True, slots=True)
class LocalSettings:
    client_id: str
    client_secret: str = field(repr=False)
    token_path: Path

    @classmethod
    def from_environment(cls) -> LocalSettings:
        client_id = os.environ.get("POLAR_CLIENT_ID", "").strip()
        client_secret = os.environ.get("POLAR_CLIENT_SECRET", "").strip()
        if not client_id or not client_secret:
            raise ConfigurationError(
                "POLAR_CLIENT_ID and POLAR_CLIENT_SECRET must be set in the server environment"
            )
        return cls(client_id, client_secret, default_token_path())


def create_local_service(settings: LocalSettings | None = None) -> PolarService:
    resolved = settings or LocalSettings.from_environment()
    store = FileTokenStore(resolved.token_path)
    oauth = PolarOAuthClient(resolved.client_id, resolved.client_secret)
    credentials = CredentialManager(store, oauth)
    return PolarService(AccessLinkV4Client(credentials))

