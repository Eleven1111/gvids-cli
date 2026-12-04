"""Pure HTTP client for Google Vids (SAPISIDHASH + HTML bootstrap + XSSI decoding)."""

from __future__ import annotations

import json
import re
from typing import Any

import httpx

from gvids_cli.config import (
    DEFAULT_DRIVE_API_KEY,
    DEFAULT_GENAI_API_KEY,
    DRIVE_FRONTEND_HOST,
    GENAI_HOST,
    VIDS_BASE_URL,
    VIDS_ORIGIN,
)
from gvids_cli.errors import ApiError, AuthError, PermissionDeniedError
from gvids_cli.sapisidhash import build_sapisidhash_header
from gvids_cli.session import PageBootstrap, ProfileSession, load_session, parse_vids_html_bootstrap

_XSSI_PREFIX = ")]}'"
_DOC_ID_RE = re.compile(r"/videos/d/([A-Za-z0-9_-]{10,})")

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/132.0.0.0 Safari/537.36"
)


def extract_doc_id(doc_id_or_url: str) -> str:
    """Accept either a raw Google Vids doc ID or a full docs.google.com/videos/d/... URL."""
    raw = doc_id_or_url.strip()
    m = _DOC_ID_RE.search(raw)
    if m:
        return m.group(1)
    if "/" in raw or " " in raw or len(raw) < 10:
        raise ValueError(f"Invalid Google Vids document ID or URL: {doc_id_or_url!r}")
    return raw


def strip_xssi_prefix(text: str) -> str:
    """Strip Google's leading ``)]}'`` anti-XSSI prefix if present."""
    stripped = text.lstrip()
    if stripped.startswith(_XSSI_PREFIX):
        return stripped[len(_XSSI_PREFIX) :].lstrip()
    return stripped


def decode_google_json(text: str) -> Any:
    """Decode JSON or protojson response after stripping Google's XSSI prefix."""
    cleaned = strip_xssi_prefix(text)
    if not cleaned:
        return None
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ApiError(f"Failed to parse Google JSON response: {exc}", detail=cleaned[:300]) from exc


class GvidsHttpClient:
    """Synchronous HTTP client backed by stored Google cookies + SAPISIDHASH."""

    def __init__(
        self,
        session: ProfileSession,
        *,
        timeout: float = 30.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.session = session
        self._owns_client = http_client is None
        self._client = http_client or httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            headers={"User-Agent": DEFAULT_USER_AGENT},
        )
        self._home_bootstrap: PageBootstrap | None = None

    @classmethod
    def from_profile(cls, profile: str | None = None, *, timeout: float = 30.0) -> "GvidsHttpClient":
        return cls(load_session(profile), timeout=timeout)

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> "GvidsHttpClient":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _cookie_header(self) -> str:
        return "; ".join(f"{k}={v}" for k, v in self.session.cookies.items())

    def _check_status(self, response: httpx.Response, *, context: str) -> None:
        url_str = str(response.url)
        if "accounts.google.com/ServiceLogin" in url_str or "accounts.google.com/v3/signin" in url_str:
            raise AuthError(
                f"Session expired or unauthenticated while calling {context} (redirected to Google Sign-In). "
                f"Run `gvids auth login --profile {self.session.profile}`."
            )
        if response.status_code == 401:
            raise AuthError(
                f"HTTP 401 Unauthorized on {context}. Run `gvids auth login --profile {self.session.profile}`."
            )
        if response.status_code == 403:
            raise PermissionDeniedError(
                f"HTTP 403 Forbidden on {context}: {response.text[:240]}"
            )
        if response.status_code >= 400:
            raise ApiError(
                f"HTTP {response.status_code} on {context}",
                status_code=response.status_code,
                detail=response.text[:400],
            )

    def base_headers(self, *, origin: str = VIDS_ORIGIN) -> dict[str, str]:
        return {
            "User-Agent": DEFAULT_USER_AGENT,
            "Cookie": self._cookie_header(),
            "Origin": origin,
            "Referer": f"{VIDS_BASE_URL}/u/{self.session.authuser}/",
            "Accept-Language": "en-US,en;q=0.9",
        }

    def clients6_headers(
        self,
        *,
        server_token: str | None = None,
        content_type: str = "application/json+protobuf",
    ) -> dict[str, str]:
        try:
            auth_hdr = build_sapisidhash_header(self.session.cookies, origin=VIDS_ORIGIN)
        except ValueError as exc:
            raise AuthError(str(exc)) from exc

        headers = self.base_headers()
        headers.update(
            {
                "Authorization": auth_hdr,
                "X-Goog-AuthUser": str(self.session.authuser),
                "Content-Type": content_type,
            }
        )
        if server_token:
            headers["X-Server-Token"] = server_token
        return headers

    def fetch_home_bootstrap(self, *, force: bool = False) -> PageBootstrap:
        if self._home_bootstrap is not None and not force:
            return self._home_bootstrap
        url = f"{VIDS_BASE_URL}/u/{self.session.authuser}/"
        resp = self._client.get(url, headers=self.base_headers())
        self._check_status(resp, context="GET /videos/u/home")
        boot = parse_vids_html_bootstrap(resp.text)
        if not boot.token and not boot.ouid:
            raise AuthError(
                "Unable to extract Google Vids session token from homescreen HTML. "
                f"Re-authenticate with `gvids auth login --profile {self.session.profile}`."
            )
        self._home_bootstrap = boot
        return boot

    def fetch_editor_html_and_bootstrap(self, doc_id: str) -> tuple[str, PageBootstrap]:
        clean_id = extract_doc_id(doc_id)
        url = f"{VIDS_BASE_URL}/d/{clean_id}/edit"
        resp = self._client.get(url, headers=self.base_headers())
        self._check_status(resp, context=f"GET /videos/d/{clean_id}/edit")
        boot = parse_vids_html_bootstrap(resp.text)
        if not boot.token:
            raise AuthError(
                f"No editor CSRF token found for document {clean_id}. "
                "Verify you have edit/view access and a valid session."
            )
        return resp.text, boot

    def docs_rpc(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | str | None = None,
        timeout: float | None = None,
    ) -> Any:
        url = f"{VIDS_ORIGIN}{path}" if path.startswith("/") else path
        headers = self.base_headers()
        headers["X-Same-Domain"] = "1"
        if method.upper() == "POST":
            headers["Content-Type"] = "application/x-www-form-urlencoded;charset=UTF-8"
        resp = self._client.request(
            method.upper(),
            url,
            params=params,
            content=data if isinstance(data, str) else None,
            data=data if isinstance(data, dict) else None,
            headers=headers,
            timeout=timeout,
        )
        self._check_status(resp, context=f"{method.upper()} {path}")
        return decode_google_json(resp.text)

    def genai_post(
        self,
        endpoint: str,
        payload: Any,
        *,
        server_token: str | None = None,
        api_key: str = DEFAULT_GENAI_API_KEY,
        timeout: float | None = None,
    ) -> Any:
        url = f"{GENAI_HOST}/{endpoint.lstrip('/')}?key={api_key}"
        headers = self.clients6_headers(server_token=server_token, content_type="application/json+protobuf")
        resp = self._client.post(
            url,
            content=json.dumps(payload, separators=(",", ":")),
            headers=headers,
            timeout=timeout,
        )
        self._check_status(resp, context=f"POST {endpoint}")
        return decode_google_json(resp.text)

    def drive_frontend_post(
        self,
        endpoint: str,
        payload: Any,
        *,
        api_key: str = DEFAULT_DRIVE_API_KEY,
        timeout: float | None = None,
    ) -> Any:
        url = f"{DRIVE_FRONTEND_HOST}/{endpoint.lstrip('/')}?key={api_key}"
        headers = self.clients6_headers(content_type="application/json+protobuf")
        resp = self._client.post(
            url,
            content=json.dumps(payload, separators=(",", ":")),
            headers=headers,
            timeout=timeout,
        )
        self._check_status(resp, context=f"POST drivefrontend/{endpoint}")
        return decode_google_json(resp.text)

    def download_binary(self, url: str, *, timeout: float = 300.0) -> bytes:
        resp = self._client.get(url, headers=self.base_headers(), timeout=timeout)
        self._check_status(resp, context="GET download")
        return resp.content
