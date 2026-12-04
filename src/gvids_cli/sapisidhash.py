"""Google SAPISIDHASH computation and first-party request header helpers."""

from __future__ import annotations

import hashlib
import time

from gvids_cli.config import VIDS_ORIGIN


def compute_sapisidhash(*, timestamp: int, sapisid: str, origin: str = VIDS_ORIGIN) -> str:
    """Return ``<timestamp>_<sha1("<timestamp> <sapisid> <origin>")>``."""
    payload = f"{timestamp} {sapisid} {origin}".encode("utf-8")
    digest = hashlib.sha1(payload, usedforsecurity=False).hexdigest()  # noqa: S324
    return f"{timestamp}_{digest}"


def build_sapisidhash_header(
    cookies: dict[str, str],
    *,
    origin: str = VIDS_ORIGIN,
    timestamp: int | None = None,
) -> str:
    """Build the ``Authorization`` header value for Google clients6 RPCs.

    Supports both ``SAPISID`` and ``__Secure-3PAPISID`` / ``__Secure-1PAPISID``
    cookies. Raises ``ValueError`` if none are present.
    """
    ts = int(time.time()) if timestamp is None else int(timestamp)
    parts: list[str] = []

    sapisid = cookies.get("SAPISID") or cookies.get("__Secure-3PAPISID")
    if sapisid:
        parts.append(f"SAPISIDHASH {compute_sapisidhash(timestamp=ts, sapisid=sapisid, origin=origin)}")

    p1 = cookies.get("__Secure-1PAPISID")
    if p1:
        parts.append(f"SAPISID1PHASH {compute_sapisidhash(timestamp=ts, sapisid=p1, origin=origin)}")

    p3 = cookies.get("__Secure-3PAPISID")
    if p3:
        parts.append(f"SAPISID3PHASH {compute_sapisidhash(timestamp=ts, sapisid=p3, origin=origin)}")

    if not parts:
        raise ValueError("Missing SAPISID / __Secure-3PAPISID cookie required for SAPISIDHASH.")
    return " ".join(parts)
