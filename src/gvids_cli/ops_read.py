"""Pure HTTP operations for Google Vids (list, create, info, quota, transcript, presets, export)."""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

from gvids_cli.client import GvidsHttpClient, extract_doc_id
from gvids_cli.config import (
    DEFAULT_DRIVE_API_KEY,
    VIDS_BASE_URL,
    VIDS_MIME_TYPE,
)
from gvids_cli.errors import ApiError, ExportError
from gvids_cli.session import extract_media_ids_from_html

# Verified preset actor IDs (actor01..actor53) and Gemini voices observed on Google Vids
PRESET_ACTOR_IDS: tuple[str, ...] = tuple(f"actor{i:02d}" for i in range(1, 54))
PRESET_VOICE_IDS: tuple[str, ...] = (
    "achernar",
    "achird",
    "algenib",
    "algieba",
    "alnilam",
    "aoede",
    "autonoe",
    "callirrhoe",
    "charon",
    "despina",
    "enceladus",
    "erinome",
    "fenrir",
    "gacrux",
    "iapetus",
    "kore",
    "laomedeia",
    "leda",
    "orus",
    "puck",
    "pulcherrima",
    "rasalgethi",
    "sadachbia",
    "sadaltager",
    "schedar",
    "sulafat",
    "umbriel",
    "vindemiatrix",
    "zephyr",
    "zubenelgenubi",
)

# Verified quotaSummary feature buckets observed when opening Vids AI panels
QUOTA_FEATURE_BUCKETS: dict[str, list[Any]] = {
    "overview": [None, 1, [9]],
    "ai_video_374": [None, 1, [9], 374, None, [[None, "1", 1189]]],
    "ai_video_375": [None, 1, [9], 375, None, [[None, "1", 1189]]],
    "ai_video_376": [None, 1, [9], 376, None, [[None, "1", 1189]]],
    "ai_video_377": [None, 1, [9], 377, None, [[None, "1", 1189]]],
    "ai_video_378": [None, 1, [9], 378, None, [[None, "1", 1189]]],
    "avatar_279": [None, 1, [9], 279, None, [[None, "1", 1189]]],
    "voiceover_124": [None, 1, [9], 124, None, [[None, "1", 1187]]],
}

_DOWNLOAD_URL_RE = re.compile(r"https://[^\s\"']+")
_OP_NAME_RE = re.compile(r"operations/[A-Za-z0-9._:/-]+")


def _extract_strings(obj: Any) -> list[str]:
    out: list[str] = []
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, list):
        for item in obj:
            out.extend(_extract_strings(item))
    elif isinstance(obj, dict):
        for val in obj.values():
            out.extend(_extract_strings(val))
    return out


def list_videos(
    client: GvidsHttpClient,
    *,
    limit: int = 25,
    query: str | None = None,
) -> list[dict[str, Any]]:
    """List Google Vids files owned by or shared with the authenticated user."""
    q_parts = [f"mimeType = '{VIDS_MIME_TYPE}'", "trashed = false"]
    if query:
        escaped = query.replace("\\", "\\\\").replace("'", "\\'")
        q_parts.append(f"title contains '{escaped}'")

    url = "https://clients6.google.com/drive/v2internal/files"
    headers = client.clients6_headers(content_type="application/json")
    params = {
        "q": " and ".join(q_parts),
        "maxResults": str(max(1, min(limit, 100))),
        "orderBy": "modifiedDate desc",
        "fields": "items(id,title,mimeType,modifiedDate,createdDate,alternateLink,owners(emailAddress,displayName))",
        "key": DEFAULT_DRIVE_API_KEY,
    }
    resp = client._client.get(url, params=params, headers=headers)
    client._check_status(resp, context="GET drive/v2internal/files")
    data = resp.json()
    items = data.get("items") or []
    results: list[dict[str, Any]] = []
    for item in items:
        doc_id = item.get("id", "")
        owners = item.get("owners") or []
        owner_email = owners[0].get("emailAddress") if owners else None
        results.append(
            {
                "id": doc_id,
                "title": item.get("title") or "Untitled video",
                "modified_date": item.get("modifiedDate"),
                "created_date": item.get("createdDate"),
                "owner": owner_email,
                "url": item.get("alternateLink") or f"{VIDS_BASE_URL}/d/{doc_id}/edit",
            }
        )
    return results


def create_blank_video(client: GvidsHttpClient) -> dict[str, Any]:
    """Create a new blank Google Vids project via `/videos/u/{authuser}/create`."""
    url = f"{VIDS_BASE_URL}/u/{client.session.authuser}/create"
    resp = client._client.get(url, headers=client.base_headers())
    client._check_status(resp, context="GET /videos/create")
    final_url = str(resp.url)
    doc_id = extract_doc_id(final_url)
    return {
        "id": doc_id,
        "url": f"{VIDS_BASE_URL}/d/{doc_id}/edit",
    }


def get_video_info(client: GvidsHttpClient, doc_id: str) -> dict[str, Any]:
    """Fetch project title, session metadata, embedded media IDs, and active exports."""
    clean_id = extract_doc_id(doc_id)
    html, boot = client.fetch_editor_html_and_bootstrap(clean_id)
    media_ids = extract_media_ids_from_html(html)
    exports = get_exports(client, clean_id, token=boot.token, ouid=boot.ouid)
    return {
        "id": clean_id,
        "title": boot.title or "Untitled video",
        "url": f"{VIDS_BASE_URL}/d/{clean_id}/edit",
        "email": boot.email or client.session.email,
        "ouid": boot.ouid or client.session.ouid,
        "has_server_token": bool(boot.server_token),
        "media_ids": media_ids,
        "exports": exports,
    }


def get_exports(
    client: GvidsHttpClient,
    doc_id: str,
    *,
    token: str | None = None,
    ouid: str | None = None,
) -> Any:
    """Query existing/in-progress exports for a Vids project (`POST /getexports`)."""
    clean_id = extract_doc_id(doc_id)
    if not token or not ouid:
        _, boot = client.fetch_editor_html_and_bootstrap(clean_id)
        token = token or boot.token
        ouid = ouid or boot.ouid
    return client.docs_rpc(
        "POST",
        f"/videos/d/{clean_id}/getexports",
        params={"token": token, "ouid": ouid},
        data="",
    )


def get_quota_summary(
    client: GvidsHttpClient,
    *,
    doc_id: str | None = None,
    bucket: str = "overview",
) -> dict[str, Any]:
    """Query Google Vids GenAI quota summary from `appsgenaiserver-pa`."""
    if bucket not in QUOTA_FEATURE_BUCKETS:
        raise ValueError(
            f"Unknown quota bucket {bucket!r}. Valid buckets: {', '.join(sorted(QUOTA_FEATURE_BUCKETS))}"
        )
    if doc_id:
        _, boot = client.fetch_editor_html_and_bootstrap(doc_id)
    else:
        boot = client.fetch_home_bootstrap()

    raw = client.genai_post(
        "v1/genai/quotaSummary",
        QUOTA_FEATURE_BUCKETS[bucket],
        server_token=boot.server_token,
        api_key=boot.genai_api_key,
    )
    return {
        "bucket": bucket,
        "email": boot.email or client.session.email,
        "raw": raw,
    }


def _proto_ts_to_seconds(ts: Any) -> float:
    if not isinstance(ts, list):
        return 0.0
    sec = float(ts[0]) if len(ts) > 0 and ts[0] is not None else 0.0
    nanos = float(ts[1]) if len(ts) > 1 and ts[1] is not None else 0.0
    return round(sec + nanos / 1_000_000_000.0, 3)


def parse_transcript_response(raw: Any) -> dict[str, Any]:
    """Parse `flix_transcript_get_transcript_response` into structured words and text."""
    words: list[dict[str, Any]] = []
    language: str | None = None

    payload = None
    if isinstance(raw, list):
        for entry in raw:
            if isinstance(entry, list) and len(entry) >= 2 and entry[0] == "flix_transcript_get_transcript_response":
                payload = entry[1]
                break

    if isinstance(payload, list) and payload:
        word_entries = payload[0] if isinstance(payload[0], list) else []
        if len(payload) > 1 and isinstance(payload[1], str):
            language = payload[1]
        for w in word_entries:
            if isinstance(w, list) and len(w) >= 2:
                start = _proto_ts_to_seconds(w[0])
                text = str(w[1])
                duration = _proto_ts_to_seconds(w[2]) if len(w) > 2 else 0.0
                words.append({"start": start, "duration": duration, "text": text})

    separator = "" if language in {"ja", "zh", "zh-cn", "zh-tw"} else " "
    full_text = separator.join(w["text"] for w in words).strip()
    return {
        "language": language,
        "word_count": len(words),
        "text": full_text,
        "words": words,
    }


def get_transcript(
    client: GvidsHttpClient,
    doc_id: str,
    *,
    media_id: str,
) -> dict[str, Any]:
    """Fetch word-level transcript for a media clip inside a Google Vids project."""
    clean_id = extract_doc_id(doc_id)
    _, boot = client.fetch_editor_html_and_bootstrap(clean_id)
    raw = client.docs_rpc(
        "GET",
        f"/videos/d/{clean_id}/gettranscript",
        params={"mediaId": media_id, "token": boot.token, "ouid": boot.ouid},
    )
    parsed = parse_transcript_response(raw)
    parsed["doc_id"] = clean_id
    parsed["media_id"] = media_id
    return parsed


def list_presets(
    client: GvidsHttpClient,
    doc_id: str,
    *,
    actor_ids: list[str] | None = None,
    voice_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Fetch preset AI avatar actors and Gemini voices from `/getencryptedpresetassets`."""
    clean_id = extract_doc_id(doc_id)
    _, boot = client.fetch_editor_html_and_bootstrap(clean_id)

    req_actors = actor_ids if actor_ids is not None else list(PRESET_ACTOR_IDS)
    req_voices = voice_ids if voice_ids is not None else list(PRESET_VOICE_IDS)

    params: list[tuple[str, str]] = [("actor_ids", a) for a in req_actors]
    params.extend(("voice_ids", v) for v in req_voices)
    params.append(("token", boot.token or ""))
    params.append(("ouid", boot.ouid or ""))

    url = f"{VIDS_BASE_URL}/d/{clean_id}/getencryptedpresetassets"
    headers = client.base_headers()
    headers["X-Same-Domain"] = "1"
    resp = client._client.get(url, params=params, headers=headers)
    client._check_status(resp, context="GET /getencryptedpresetassets")
    from gvids_cli.client import decode_google_json

    raw = decode_google_json(resp.text)
    actors_out: list[dict[str, str]] = []
    voices_out: list[dict[str, str]] = []

    if isinstance(raw, list):
        for entry in raw:
            if isinstance(entry, list) and len(entry) >= 3 and entry[0] == "flix_get_encrypted_preset_assets_response":
                for item in entry[1] or []:
                    if isinstance(item, list) and len(item) >= 2 and isinstance(item[1], list):
                        mime = item[1][2] if len(item[1]) > 2 else "image/png"
                        actors_out.append({"id": str(item[0]), "mime_type": str(mime)})
                for item in entry[2] or []:
                    if isinstance(item, list) and len(item) >= 2 and isinstance(item[1], list):
                        mime = item[1][2] if len(item[1]) > 2 else "audio/wav"
                        voices_out.append({"id": str(item[0]), "mime_type": str(mime)})
                break

    return {
        "doc_id": clean_id,
        "actor_count": len(actors_out),
        "voice_count": len(voices_out),
        "actors": actors_out,
        "voices": voices_out,
    }


def parse_export_operation(raw: Any) -> dict[str, Any]:
    """Extract operation name, done flag, error, and download URL from a Vids LRO response."""
    op_name: str | None = None
    download_url: str | None = None
    done = False
    error_msg: str | None = None

    strings = _extract_strings(raw)
    for s in strings:
        if op_name is None:
            m = _OP_NAME_RE.search(s)
            if m:
                op_name = m.group(0)
        if download_url is None and ("https://" in s) and (
            "googleusercontent.com" in s
            or "usercontent.google.com" in s
            or "drive.google.com" in s
            or "docs.google.com" in s
        ):
            m_url = _DOWNLOAD_URL_RE.search(s)
            if m_url:
                download_url = m_url.group(0)

    if isinstance(raw, dict):
        done = bool(raw.get("done", False))
        if raw.get("name"):
            op_name = str(raw["name"])
        if raw.get("error"):
            error_msg = str(raw["error"])
    elif isinstance(raw, list):
        # Google protobuf-JSON LRO: [name, metadata, done (bool|1|0), error, response]
        if len(raw) >= 1 and isinstance(raw[0], str) and raw[0]:
            op_name = op_name or raw[0]
        if len(raw) >= 3 and isinstance(raw[2], (bool, int)):
            done = bool(raw[2])
        if len(raw) >= 4 and raw[3]:
            error_msg = str(raw[3])
        if download_url:
            done = True

    return {
        "operation_name": op_name,
        "done": done,
        "error": error_msg,
        "download_url": download_url,
    }


def export_video(
    client: GvidsHttpClient,
    doc_id: str,
    *,
    output_format: str = "mp4",
    out_path: str | Path | None = None,
    poll_interval: float = 5.0,
    max_polls: int = 180,
    no_wait: bool = False,
) -> dict[str, Any]:
    """Start a Google Vids cloud export (`mp4` or `gif`), poll until done, and download."""
    fmt = output_format.lower().strip()
    if fmt not in {"mp4", "gif"}:
        raise ValueError(f"Unsupported output_format {output_format!r}: must be 'mp4' or 'gif'.")

    clean_id = extract_doc_id(doc_id)
    _, boot = client.fetch_editor_html_and_bootstrap(clean_id)

    start_raw = client.docs_rpc(
        "GET",
        f"/videos/d/{clean_id}/startexport",
        params={"token": boot.token, "ouid": boot.ouid, "outputFormat": fmt},
        timeout=60.0,
    )
    state = parse_export_operation(start_raw)
    if state["error"]:
        raise ExportError(f"Google Vids export failed to start: {state['error']}")

    if no_wait:
        return {
            "doc_id": clean_id,
            "format": fmt,
            "status": "started",
            **state,
        }

    polls = 0
    while not state["done"]:
        if polls >= max_polls:
            raise ExportError(
                f"Export timed out after {polls} polls for doc {clean_id} "
                f"(operation={state['operation_name']})."
            )
        op_name = state["operation_name"]
        if not op_name:
            raise ExportError(f"Export did not return an operation name: {start_raw!r}")
        time.sleep(poll_interval)
        polls += 1
        poll_path = f"/videos/d/{clean_id}/{op_name.lstrip('/')}"
        poll_raw = client.docs_rpc(
            "GET",
            poll_path,
            params={"token": boot.token, "ouid": boot.ouid},
            timeout=60.0,
        )
        state = parse_export_operation(poll_raw)
        if state["error"]:
            raise ExportError(f"Google Vids export failed: {state['error']}")

    download_url = state["download_url"]
    if not download_url:
        raise ExportError(f"Export finished without a download URL for doc {clean_id}.")

    saved_path: str | None = None
    byte_size: int | None = None
    if out_path is not None:
        dest = Path(out_path).expanduser().resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
        payload = client.download_binary(download_url, timeout=300.0)
        dest.write_bytes(payload)
        saved_path = str(dest)
        byte_size = len(payload)

    return {
        "doc_id": clean_id,
        "format": fmt,
        "status": "completed",
        "polls": polls,
        "operation_name": state["operation_name"],
        "download_url": download_url,
        "out_path": saved_path,
        "bytes": byte_size,
    }
