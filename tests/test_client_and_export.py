"""Unit tests for GvidsHttpClient, transcript parsing, presets, and export polling."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from gvids_cli.client import GvidsHttpClient
from gvids_cli.errors import AuthError, PermissionDeniedError
from gvids_cli.ops_read import (
    export_video,
    get_transcript,
    list_videos,
    parse_export_operation,
    parse_transcript_response,
)
from gvids_cli.session import ProfileSession


def _make_session() -> ProfileSession:
    return ProfileSession(
        profile="test",
        cookies={"SAPISID": "secret_sapisid", "SID": "secret_sid"},
        email="demo.user@gmail.com",
        ouid="100000000000000000001",
    )


def test_parse_transcript_response_japanese_and_english() -> None:
    ja_raw = [
        [
            "flix_transcript_get_transcript_response",
            [
                [
                    [[None, 120000000], "な", [None, 200000000]],
                    [[None, 320000000], "の", [None, 240000000]],
                    [[None, 560000000], "バナナ", [7, 440000000]],
                ],
                "ja",
            ],
            1,
        ]
    ]
    parsed = parse_transcript_response(ja_raw)
    assert parsed["language"] == "ja"
    assert parsed["word_count"] == 3
    assert parsed["text"] == "なのバナナ"
    assert parsed["words"][0]["start"] == 0.12
    assert parsed["words"][2]["duration"] == 7.44


def test_parse_export_operation_extracts_op_and_download_url() -> None:
    pending = ["operations/export-123", None, False, None, None]
    p = parse_export_operation(pending)
    assert p["operation_name"] == "operations/export-123"
    assert p["done"] is False
    assert p["download_url"] is None

    done = [
        "operations/export-123",
        None,
        True,
        None,
        ["apps.flix.lroproto.DownloadLinkResponse", "https://lh3.googleusercontent.com/vids-export/video.mp4"],
    ]
    d = parse_export_operation(done)
    assert d["done"] is True
    assert d["download_url"] == "https://lh3.googleusercontent.com/vids-export/video.mp4"


def test_client_separates_401_and_403() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if "401" in str(request.url):
            return httpx.Response(401, text="unauth")
        if "403" in str(request.url):
            return httpx.Response(403, text="forbidden")
        return httpx.Response(200, text=")]}'\n[]")

    http = httpx.Client(transport=httpx.MockTransport(handler))
    client = GvidsHttpClient(_make_session(), http_client=http)

    with pytest.raises(AuthError):
        client.docs_rpc("POST", "/videos/d/401/getexports")
    with pytest.raises(PermissionDeniedError):
        client.docs_rpc("POST", "/videos/d/403/getexports")


def test_export_video_full_poll_and_download(tmp_path: Path) -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        calls.append(url)
        if "/edit" in url:
            return httpx.Response(
                200,
                text='<title>Demo - Google Vids</title>{"token":"AMtJHwTest:123","ouid":"100000000000000000001"}',
            )
        if "/startexport" in url:
            return httpx.Response(200, text=")]}'\n" + json.dumps(["operations/op-99", None, False, None, None]))
        if "/operations/op-99" in url:
            return httpx.Response(
                200,
                text=")]}'\n"
                + json.dumps(
                    [
                        "operations/op-99",
                        None,
                        True,
                        None,
                        ["apps.flix.lroproto.DownloadLinkResponse", "https://lh3.googleusercontent.com/final.mp4"],
                    ]
                ),
            )
        if "lh3.googleusercontent.com/final.mp4" in url:
            return httpx.Response(200, content=b"\x00\x00\x00\x18ftypmp42FAKEVIDEO")
        raise AssertionError(f"Unexpected URL: {url}")

    http = httpx.Client(transport=httpx.MockTransport(handler))
    client = GvidsHttpClient(_make_session(), http_client=http)

    out_file = tmp_path / "demo.mp4"
    res = export_video(
        client,
        "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-AbCd",
        output_format="mp4",
        out_path=out_file,
        poll_interval=0.0,
    )
    assert res["status"] == "completed"
    assert res["polls"] == 1
    assert out_file.read_bytes().startswith(b"\x00\x00\x00\x18ftypmp42")
    assert len(calls) == 4


def test_list_videos_and_transcript_via_mock() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "drive/v2internal/files" in url:
            assert "SAPISIDHASH" in request.headers.get("Authorization", "")
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "id": "1abcDEFghiJKLmno",
                            "title": "Q4 Launch",
                            "modifiedDate": "2026-12-01T00:00:00Z",
                            "owners": [{"emailAddress": "demo.user@gmail.com"}],
                        }
                    ]
                },
            )
        if "/edit" in url:
            return httpx.Response(200, text='{"token":"AMtJHwTest:1","ouid":"100000000000000000001"}')
        if "/gettranscript" in url:
            return httpx.Response(
                200,
                text=")]}'\n"
                + json.dumps(
                    [["flix_transcript_get_transcript_response", [[[[1, 0], "Hello", [0, 500000000]]], "en"], 1]]
                ),
            )
        raise AssertionError(f"Unexpected URL: {url}")

    http = httpx.Client(transport=httpx.MockTransport(handler))
    client = GvidsHttpClient(_make_session(), http_client=http)

    vids = list_videos(client, limit=10)
    assert len(vids) == 1
    assert vids[0]["title"] == "Q4 Launch"
    assert vids[0]["owner"] == "demo.user@gmail.com"

    tr = get_transcript(client, "1abcDEFghiJKLmno", media_id="media1234567890123")
    assert tr["text"] == "Hello"
    assert tr["language"] == "en"
