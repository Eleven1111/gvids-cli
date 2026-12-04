"""Unit tests for SAPISIDHASH, HTML bootstrap extraction, and doc ID parsing."""

from __future__ import annotations

import hashlib
import pytest

from gvids_cli.client import decode_google_json, extract_doc_id, strip_xssi_prefix
from gvids_cli.sapisidhash import build_sapisidhash_header, compute_sapisidhash
from gvids_cli.session import extract_media_ids_from_html, parse_vids_html_bootstrap


def test_compute_sapisidhash_matches_spec() -> None:
    ts = 1796396000
    sapisid = "test_sapisid_value"
    origin = "https://docs.google.com"
    expected_digest = hashlib.sha1(f"{ts} {sapisid} {origin}".encode()).hexdigest()
    assert compute_sapisidhash(timestamp=ts, sapisid=sapisid, origin=origin) == f"{ts}_{expected_digest}"


def test_build_sapisidhash_header_includes_1p_and_3p() -> None:
    hdr = build_sapisidhash_header(
        {
            "SAPISID": "abc",
            "__Secure-1PAPISID": "def",
            "__Secure-3PAPISID": "ghi",
        },
        timestamp=1700000000,
    )
    assert "SAPISIDHASH 1700000000_" in hdr
    assert "SAPISID1PHASH 1700000000_" in hdr
    assert "SAPISID3PHASH 1700000000_" in hdr


def test_build_sapisidhash_header_missing_cookies_raises() -> None:
    with pytest.raises(ValueError, match="SAPISID"):
        build_sapisidhash_header({"SID": "only_sid"})


def test_parse_vids_html_bootstrap_extracts_all_fields() -> None:
    sample_html = """
    <html><head><title>Demo Deck - Google Vids</title></head>
    <body>
    <script>
      var cfg = {"token":"AMtJHwFAKETOKENFAKETOKEN-0000:1700000000000","ouid":"100000000000000000001"};
      var st = "CAMSFAKESERVERTOKEN0123456789abcdef=";
      var email = "demo.user@gmail.com";
    </script>
    </body></html>
    """
    boot = parse_vids_html_bootstrap(sample_html)
    assert boot.token == "AMtJHwFAKETOKENFAKETOKEN-0000:1700000000000"
    assert boot.ouid == "100000000000000000001"
    assert boot.server_token == "CAMSFAKESERVERTOKEN0123456789abcdef="
    assert boot.email == "demo.user@gmail.com"
    assert boot.title == "Demo Deck"


def test_extract_media_ids_and_doc_id() -> None:
    url = "https://docs.google.com/videos/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-AbCd/edit#scene=id.1"
    assert extract_doc_id(url) == "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-AbCd"
    assert extract_doc_id("1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-AbCd") == "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-AbCd"

    with pytest.raises(ValueError):
        extract_doc_id("bad id")

    html = (
        'https://workspacevideo-pa.clients6.google.com/v1/drive/media/1MediaFakeIdAbCdEfGhIjKlMnOpQrStUvWx/playback '
        'mediaId=1lwtTFlluxd-3s3oieBUR2gbLkk2mqB3HOZJwZA'
    )
    assert extract_media_ids_from_html(html) == [
        "1MediaFakeIdAbCdEfGhIjKlMnOpQrStUvWx",
        "1lwtTFlluxd-3s3oieBUR2gbLkk2mqB3HOZJwZA",
    ]


def test_strip_xssi_and_decode_google_json() -> None:
    raw = ")]}'\n\n[[\"ok\", 123]]"
    assert strip_xssi_prefix(raw) == '[["ok", 123]]'
    assert decode_google_json(raw) == [["ok", 123]]
