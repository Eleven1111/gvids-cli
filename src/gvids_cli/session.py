"""Session storage, HTML bootstrap parsing, and interactive browser login."""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from gvids_cli.config import (
    DEFAULT_DRIVE_API_KEY,
    DEFAULT_GENAI_API_KEY,
    DEFAULT_TARGET_EMAIL,
    VIDS_BASE_URL,
    ensure_private_dir,
    profile_browser_dir,
    profile_session_path,
    profiles_dir,
    resolve_profile_name,
)
from gvids_cli.errors import AuthError

_TOKEN_PATTERNS = (
    re.compile(r'"token"\s*:\s*"([^"]+)"'),
    re.compile(r"token=([A-Za-z0-9_%-]+(?:%3A|:)\d+)"),
    re.compile(r"(AMtJHw[A-Za-z0-9_-]+:\d+)"),
)
_OUID_PATTERNS = (
    re.compile(r'"ouid"\s*:\s*"(\d{15,25})"'),
    re.compile(r"ouid=(\d{15,25})"),
)
_SERVER_TOKEN_RE = re.compile(r"(CAMS[A-Za-z0-9_-]{20,}=*)")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_TITLE_RE = re.compile(r"<title>([^<]+)</title>", re.IGNORECASE)
_MEDIA_ID_RE = re.compile(r"/v1/drive/media/([A-Za-z0-9_-]{15,})/playback|mediaId=([A-Za-z0-9_-]{15,})")

_GOOGLE_COOKIE_DOMAINS = (
    ".google.com",
    "docs.google.com",
    ".docs.google.com",
    "accounts.google.com",
    "drive.google.com",
)


@dataclass
class PageBootstrap:
    """Session tokens and metadata extracted from Google Vids HTML."""

    token: str | None = None
    ouid: str | None = None
    server_token: str | None = None
    email: str | None = None
    title: str | None = None
    drive_api_key: str = DEFAULT_DRIVE_API_KEY
    genai_api_key: str = DEFAULT_GENAI_API_KEY


@dataclass
class ProfileSession:
    """Persisted session metadata for a Google Vids profile (`http` or `ego` backend)."""

    profile: str
    cookies: dict[str, str] = field(default_factory=dict)
    backend: str = "http"
    authuser: int = 0
    email: str | None = None
    ouid: str | None = None
    saved_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "profile": self.profile,
            "backend": self.backend,
            "cookies": self.cookies,
            "authuser": self.authuser,
            "email": self.email,
            "ouid": self.ouid,
            "saved_at": self.saved_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], *, profile: str) -> "ProfileSession":
        backend = str(data.get("backend", "http"))
        cookies = data.get("cookies") or {}
        if backend == "http" and (not isinstance(cookies, dict) or not cookies):
            raise AuthError(f"Profile {profile!r} has no stored cookies. Run `gvids auth login` or `gvids auth use-ego`.")
        return cls(
            profile=profile,
            backend=backend,
            cookies={str(k): str(v) for k, v in cookies.items()} if isinstance(cookies, dict) else {},
            authuser=int(data.get("authuser", 0)),
            email=data.get("email"),
            ouid=data.get("ouid"),
            saved_at=float(data.get("saved_at", 0.0)),
        )


def parse_vids_html_bootstrap(html: str) -> PageBootstrap:
    """Extract CSRF token, ouid, X-Server-Token, email, and title from Vids HTML."""
    from urllib.parse import unquote

    token: str | None = None
    for pat in _TOKEN_PATTERNS:
        m = pat.search(html)
        if m:
            token = unquote(m.group(1))
            break

    ouid: str | None = None
    for pat in _OUID_PATTERNS:
        m = pat.search(html)
        if m:
            ouid = m.group(1)
            break

    server_token_m = _SERVER_TOKEN_RE.search(html)
    server_token = server_token_m.group(1) if server_token_m else None

    email: str | None = None
    for m in _EMAIL_RE.finditer(html):
        cand = m.group(0)
        if not cand.endswith((".png", ".jpg", ".svg", ".js", ".css")) and "example.com" not in cand:
            email = cand
            break

    title_m = _TITLE_RE.search(html)
    title = title_m.group(1).strip() if title_m else None
    if title and title.endswith(" - Google Vids"):
        title = title[: -len(" - Google Vids")]

    drive_key = DEFAULT_DRIVE_API_KEY
    genai_key = DEFAULT_GENAI_API_KEY
    if DEFAULT_DRIVE_API_KEY in html:
        drive_key = DEFAULT_DRIVE_API_KEY
    if DEFAULT_GENAI_API_KEY in html:
        genai_key = DEFAULT_GENAI_API_KEY

    return PageBootstrap(
        token=token,
        ouid=ouid,
        server_token=server_token,
        email=email,
        title=title,
        drive_api_key=drive_key,
        genai_api_key=genai_key,
    )


def extract_media_ids_from_html(html: str) -> list[str]:
    """Extract Drive media IDs referenced in a Google Vids editor HTML page."""
    seen: list[str] = []
    for m in _MEDIA_ID_RE.finditer(html):
        mid = m.group(1) or m.group(2)
        if mid and mid not in seen:
            seen.append(mid)
    return seen


def save_session(session: ProfileSession) -> Path:
    path = profile_session_path(session.profile)
    ensure_private_dir(path.parent)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(session.to_dict(), indent=2), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    tmp.replace(path)
    return path


def load_session(profile: str | None = None) -> ProfileSession:
    name = resolve_profile_name(profile)
    path = profile_session_path(name)
    if not path.exists():
        raise AuthError(
            f"No saved session for profile {name!r} at {path}. "
            f"Run `gvids auth login --profile {name}` first."
        )
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AuthError(f"Failed to read session file {path}: {exc}") from exc
    return ProfileSession.from_dict(raw, profile=name)


def list_profiles() -> list[dict[str, Any]]:
    pdir = profiles_dir()
    if not pdir.exists():
        return []
    out: list[dict[str, Any]] = []
    for f in sorted(pdir.glob("*.json")):
        name = f.stem
        try:
            sess = load_session(name)
            out.append(
                {
                    "profile": name,
                    "email": sess.email,
                    "ouid": sess.ouid,
                    "authuser": sess.authuser,
                    "cookie_count": len(sess.cookies),
                    "saved_at": sess.saved_at,
                    "browser_profile_exists": profile_browser_dir(name).exists(),
                }
            )
        except AuthError:
            out.append({"profile": name, "error": "invalid session file"})
    return out


def interactive_browser_login(
    *,
    profile: str | None = None,
    target_email: str = DEFAULT_TARGET_EMAIL,
    authuser: int = 0,
    timeout_seconds: int = 300,
    channel: str | None = "chrome",
) -> ProfileSession:
    """Launch a persistent Chrome/Chromium window so the user can sign into Google Vids.

    Saves both the persistent browser profile directory (used by hybrid GenAI commands)
    and the extracted Google cookies (used by pure HTTP commands).
    """
    from playwright.sync_api import sync_playwright

    name = resolve_profile_name(profile)
    user_data_dir = ensure_private_dir(profile_browser_dir(name))
    target_url = f"{VIDS_BASE_URL}/u/{authuser}/"

    with sync_playwright() as pw:
        launch_kwargs: dict[str, Any] = {
            "user_data_dir": str(user_data_dir),
            "headless": False,
            "args": ["--disable-blink-features=AutomationControlled"],
        }
        if channel:
            launch_kwargs["channel"] = channel

        try:
            context = pw.chromium.launch_persistent_context(**launch_kwargs)
        except Exception:
            launch_kwargs.pop("channel", None)
            context = pw.chromium.launch_persistent_context(**launch_kwargs)

        try:
            page = context.pages[0] if context.pages else context.new_page()
            login_hint = f"?Email={target_email}" if target_email else ""
            page.goto(f"{target_url}{login_hint}", wait_until="domcontentloaded", timeout=60_000)

            deadline = time.time() + timeout_seconds
            bootstrap = PageBootstrap()
            cookies_map: dict[str, str] = {}

            while time.time() < deadline:
                cur_url = page.url or ""
                if cur_url.startswith(f"{VIDS_BASE_URL}/"):
                    raw_cookies = context.cookies(["https://docs.google.com", "https://www.google.com"])
                    cookies_map = {
                        c["name"]: c["value"]
                        for c in raw_cookies
                        if any(c.get("domain", "").endswith(d.lstrip(".")) for d in _GOOGLE_COOKIE_DOMAINS)
                    }
                    if "SAPISID" in cookies_map or "__Secure-3PAPISID" in cookies_map:
                        html = page.content()
                        bootstrap = parse_vids_html_bootstrap(html)
                        if bootstrap.token or bootstrap.ouid:
                            break
                time.sleep(1.5)
            else:
                raise AuthError(
                    f"Timed out after {timeout_seconds}s waiting for Google Vids login at {target_url}."
                )

            session = ProfileSession(
                profile=name,
                cookies=cookies_map,
                authuser=authuser,
                email=bootstrap.email or target_email,
                ouid=bootstrap.ouid,
            )
            save_session(session)
            return session
        finally:
            context.close()


def bind_ego_browser_profile(
    *,
    profile: str | None = None,
    target_email: str | None = DEFAULT_TARGET_EMAIL,
    max_authuser: int = 4,
) -> ProfileSession:
    """Bind a gvids-cli profile to an already-logged-in `ego-browser` Google account.

    No raw cookies are extracted or saved to disk; runtime commands execute via
    `ego_transport` inside the authenticated `ego-browser` context.
    """
    from gvids_cli.ego_transport import ego_detect_account

    name = resolve_profile_name(profile)
    detected = ego_detect_account(target_email=target_email, max_authuser=max_authuser)
    session = ProfileSession(
        profile=name,
        backend="ego",
        cookies={},
        authuser=int(detected.get("authuser", 0)),
        email=detected.get("email") or target_email,
        ouid=detected.get("ouid"),
    )
    save_session(session)
    return session

