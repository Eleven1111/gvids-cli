"""Configuration and profile storage paths for gvids-cli."""

from __future__ import annotations

import os
import re
from pathlib import Path

DEFAULT_PROFILE = "default"
DEFAULT_TARGET_EMAIL = os.environ.get("GVIDS_TARGET_EMAIL", "")

VIDS_ORIGIN = "https://docs.google.com"
VIDS_BASE_URL = "https://docs.google.com/videos"
DRIVE_FRONTEND_HOST = "https://drivefrontend-pa.clients6.google.com"
GENAI_HOST = "https://appsgenaiserver-pa.clients6.google.com"
WORKSPACE_VIDEO_HOST = "https://workspacevideo-pa.clients6.google.com"

# Public first-party web client API keys embedded in docs.google.com/videos HTML
DEFAULT_DRIVE_API_KEY = "AIzaSyBZ9ox1m5OlY-5DBTLDbO3f8yDmxxqhBCM"
DEFAULT_GENAI_API_KEY = "AIzaSyA-njTXslyyMKk1VOogRfVP59F6fNGeNW8"

VIDS_MIME_TYPE = "application/vnd.google-apps.vid"

_PROFILE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def config_root() -> Path:
    override = os.environ.get("GVIDS_CONFIG_DIR")
    if override:
        return Path(override).expanduser().resolve()
    return Path.home() / ".config" / "gvids-cli"


def validate_profile_name(profile: str) -> str:
    name = (profile or DEFAULT_PROFILE).strip()
    if not _PROFILE_NAME_RE.match(name):
        raise ValueError(
            f"Invalid profile name {profile!r}: must match {_PROFILE_NAME_RE.pattern}"
        )
    return name


def resolve_profile_name(profile: str | None = None) -> str:
    raw = profile or os.environ.get("GVIDS_PROFILE") or DEFAULT_PROFILE
    return validate_profile_name(raw)


def profiles_dir() -> Path:
    return config_root() / "profiles"


def profile_session_path(profile: str | None = None) -> Path:
    name = resolve_profile_name(profile)
    return profiles_dir() / f"{name}.json"


def profile_browser_dir(profile: str | None = None) -> Path:
    name = resolve_profile_name(profile)
    return config_root() / "browser-profiles" / name


def ensure_private_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass
    return path
