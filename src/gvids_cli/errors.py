"""Typed error hierarchy for gvids-cli."""

from __future__ import annotations


class GvidsError(Exception):
    """Base error for gvids-cli."""

    exit_code: int = 1


class AuthError(GvidsError):
    """Missing, expired, or invalid Google Vids authentication."""

    exit_code: int = 2


class PermissionDeniedError(GvidsError):
    """Authenticated user lacks permission for the target resource (HTTP 403)."""

    exit_code: int = 3


class ApiError(GvidsError):
    """Unexpected HTTP or RPC error from Google Vids backend."""

    exit_code: int = 4

    def __init__(self, message: str, *, status_code: int | None = None, detail: str = "") -> None:
        super().__init__(message)
        self.status_code = status_code
        self.detail = detail


class ExportError(GvidsError):
    """Failure during Google Vids cloud render/export or download."""

    exit_code: int = 5


class SpendBlockedError(GvidsError):
    """Operation blocked because --no-spend or dry-run policy is active."""

    exit_code: int = 6
