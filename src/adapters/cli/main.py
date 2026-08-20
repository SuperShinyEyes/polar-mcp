"""Authentication CLI.  It never prints token values or the client secret."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
from collections.abc import Sequence

from polar_core.auth import DEFAULT_SCOPES, FileTokenStore, PolarOAuthClient
from polar_core.bootstrap import default_token_path
from polar_core.errors import PolarError


def _required_environment(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ValueError(f"{name} must be set")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="polar-auth", description="Connect Polar outside any model or agent session."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    url_parser = commands.add_parser("authorization-url", help="Create a Polar consent URL")
    url_parser.add_argument("--redirect-uri", required=True)
    url_parser.add_argument("--state", required=True, help="Unpredictable callback state to verify")
    url_parser.add_argument("--scope", action="append", dest="scopes")

    exchange_parser = commands.add_parser("exchange", help="Exchange an approved code securely")
    exchange_parser.add_argument("--redirect-uri", required=True)
    exchange_parser.add_argument(
        "--code", help="Authorization code; omit this option to avoid shell history"
    )

    commands.add_parser("status", help="Show non-secret connection status")
    return parser


async def _run(args: argparse.Namespace) -> int:
    if args.command == "authorization-url":
        client_id = _required_environment("POLAR_CLIENT_ID")
        scopes = tuple(args.scopes) if args.scopes else DEFAULT_SCOPES
        print(
            PolarOAuthClient.authorization_url(
                client_id, args.redirect_uri, args.state, scopes=scopes
            )
        )
        return 0

    store = FileTokenStore(default_token_path())
    if args.command == "exchange":
        client_id = _required_environment("POLAR_CLIENT_ID")
        client_secret = _required_environment("POLAR_CLIENT_SECRET")
        code = args.code or getpass.getpass("Polar authorization code: ")
        oauth = PolarOAuthClient(client_id, client_secret)
        token = await oauth.exchange_code(code.strip(), args.redirect_uri)
        await store.save(token)
        expires = token.expires_at.isoformat() if token.expires_at else "unknown"
        print(f"Polar connection saved securely; expires_at={expires}")
        return 0

    if args.command == "status":
        stored_token = await store.load()
        if stored_token is None:
            print("Polar connection: not configured")
            return 1
        expires = stored_token.expires_at.isoformat() if stored_token.expires_at else "unknown"
        scopes_text = ",".join(stored_token.scopes) if stored_token.scopes else "unknown"
        print(f"Polar connection: configured; expires_at={expires}; scopes={scopes_text}")
        return 0

    raise AssertionError(f"Unhandled command: {args.command}")


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return asyncio.run(_run(args))
    except (PolarError, ValueError) as exc:
        print(f"error: {exc}")
        return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
