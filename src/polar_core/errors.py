"""Errors raised by the Polar core.

Error messages intentionally omit response bodies and authentication headers.  Callers may expose
these exceptions to a model without accidentally exposing credentials returned by an upstream.
"""

from __future__ import annotations


class PolarError(Exception):
    """Base class for safe-to-report Polar core failures."""


class ConfigurationError(PolarError):
    """Required server-side configuration is missing or invalid."""


class AuthenticationRequired(PolarError):
    """No usable Polar credential is available."""


class AuthenticationError(PolarError):
    """Polar rejected an authentication operation."""


class InsecureTokenStore(ConfigurationError):
    """A local token file has unsafe permissions."""


class PolicyViolation(PolarError, ValueError):
    """A request is outside the privacy or response-size policy."""


class PolarAPIError(PolarError):
    """A sanitized AccessLink API failure."""

    def __init__(self, status_code: int, endpoint: str) -> None:
        self.status_code = status_code
        self.endpoint = endpoint
        super().__init__(f"Polar API request failed with HTTP {status_code} at {endpoint}")

