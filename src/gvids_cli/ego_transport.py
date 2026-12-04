"""Native `ego-browser` transport backend for gvids-cli.

Executes documented `ego-browser nodejs` commands (`page.fetch`, `page.goto`,
`page.snapshot`, `page.click`) against the user's already-authenticated
Google Vids session without ever extracting or storing raw HttpOnly cookies.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from gvids_cli.client import extract_doc_id
from gvids_cli.config import DEFAULT_TARGET_EMAIL
from gvids_cli.errors import ApiError, AuthError, ExportError
from gvids_cli.ops_genai import enforce_spend_policy
from gvids_cli.ops_read import PRESET_ACTOR_IDS, PRESET_VOICE_IDS, parse_export_operation, parse_transcript_response

_MARKER = "__GVIDS_EGO_JSON__"


def _run_ego_script(script: str, *, timeout: int = 120) -> dict[str, Any]:
    if not shutil.which("ego-browser"):
        raise AuthError("`ego-browser` CLI not found in PATH.")
    proc = subprocess.run(
        ["ego-browser", "nodejs"],
        input=script,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    payload_line = None
    combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
    for line in combined.splitlines():
        if _MARKER in line:
            payload_line = line.split(_MARKER, 1)[1].strip()
            break
    if not payload_line:
        raise ApiError(
            f"ego-browser execution failed (rc={proc.returncode})",
            detail=(proc.stderr or proc.stdout)[:400],
        )
    data = json.loads(payload_line)
    if isinstance(data, dict) and data.get("error"):
        err_type = data.get("error_type", "")
        if err_type == "AuthError":
            raise AuthError(str(data["error"]))
        if err_type == "ExportError":
            raise ExportError(str(data["error"]))
        raise ApiError(str(data["error"]))
    return data


def ego_detect_account(
    *,
    target_email: str | None = DEFAULT_TARGET_EMAIL,
    max_authuser: int = 4,
) -> dict[str, Any]:
    """Locate the `u/N` index matching `target_email` in `ego-browser`."""
    target_lower = (target_email or "").strip().lower()
    script = f"""
const targetEmail = {json.dumps(target_lower)};
const maxIdx = {int(max_authuser)};
const task = await taskSpace("gvids detect account");
const page = task.page("p1");
try {{
  const seen = [];
  let matched = null;
  for (let idx = 0; idx <= maxIdx; idx++) {{
    await page.goto(`https://docs.google.com/videos/u/${{idx}}/`, {{ timeout: 25000 }});
    await page.waitForLoadState("load");
    await page.waitForTimeout(1200);
    const curUrl = await page.url();
    if (!curUrl.startsWith("https://docs.google.com/videos/")) continue;
    const html = (await page.fetch(curUrl)).body || "";
    const emails = [...new Set(
      (html.match(/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{{2,}}/g) || [])
        .filter(e => !e.endsWith(".png") && !e.endsWith(".jpg") && !e.endsWith(".svg") && !e.endsWith(".js") && !e.endsWith(".css"))
    )];
    const mOuid = html.match(/"ouid"\\s*:\\s*"(\\d{{15,25}})"/) || html.match(/ouid=(\\d{{15,25}})/);
    const mToken = html.match(/"token"\\s*:\\s*"([^"]+)"/) || html.match(/(AMtJHw[A-Za-z0-9_-]+:\\d+)/);
    const mUser = curUrl.match(/\\/videos\\/u\\/(\\d+)/);
    const resolvedIdx = mUser ? parseInt(mUser[1], 10) : idx;
    seen.push({{ authuser: resolvedIdx, emails: emails.slice(0, 3) }});
    const emailHit = targetEmail ? emails.find(e => e.toLowerCase() === targetEmail) : emails[0];
    if (emailHit) {{
      matched = {{
        authuser: resolvedIdx,
        email: emailHit,
        ouid: mOuid ? mOuid[1] : null,
        has_token: Boolean(mToken),
      }};
      break;
    }}
    if (resolvedIdx < idx) break;
  }}
  if (!matched) {{
    console.log({_MARKER!r} + JSON.stringify({{
      error: `Account ${{targetEmail || "(any)"}} not found in ego-browser. Seen: ${{JSON.stringify(seen)}}`,
      error_type: "AuthError",
    }}));
  }} else {{
    console.log({_MARKER!r} + JSON.stringify(matched));
  }}
}} finally {{
  await task.finish({{ keep: [] }});
}}
"""
    return _run_ego_script(script, timeout=90)


def ego_list_videos(*, authuser: int = 0, limit: int = 25, query: str | None = None) -> list[dict[str, Any]]:
    """List recent Google Vids projects via `ego-browser` homescreen DOM/snapshot."""
    q_lower = (query or "").strip().lower()
    script = f"""
const authuser = {int(authuser)};
const limit = {int(limit)};
const qLower = {json.dumps(q_lower)};
const task = await taskSpace("gvids list");
const page = task.page("p1");
try {{
  await page.goto(`https://docs.google.com/videos/u/${{authuser}}/`, {{ timeout: 25000 }});
  await page.waitForLoadState("load");
  await page.waitForTimeout(2500);
  const curUrl = await page.url();
  if (!curUrl.startsWith("https://docs.google.com/videos/")) {{
    console.log({_MARKER!r} + JSON.stringify({{ error: "Not authenticated in ego-browser", error_type: "AuthError" }}));
  }} else {{
    const items = await page.evaluate(() => {{
      const rows = [...document.querySelectorAll('[role="option"], .docs-homescreen-grid-item, .docs-homescreen-list-item')];
      const out = [];
      const seen = new Set();
      for (const el of rows) {{
        const id = el.getAttribute("data-id") || el.dataset?.id || "";
        const titleEl = el.querySelector('.docs-homescreen-grid-item-title, .docs-homescreen-list-item-title');
        const metaEl = el.querySelector('.docs-homescreen-grid-item-time, .docs-homescreen-list-item-time');
        const title = (titleEl?.textContent || el.getAttribute("title") || el.textContent || "").trim().split("\\n")[0];
        if (!title) continue;
        const key = id || title;
        if (seen.has(key)) continue;
        seen.add(key);
        out.push({{
          id: id || null,
          title,
          modified_date: (metaEl?.textContent || "").trim() || null,
          url: id ? `https://docs.google.com/videos/d/${{id}}/edit` : null,
        }});
      }}
      return out;
    }});
    const filtered = qLower ? items.filter(i => i.title.toLowerCase().includes(qLower)) : items;
    console.log({_MARKER!r} + JSON.stringify({{ videos: filtered.slice(0, limit) }}));
  }}
}} finally {{
  await task.finish({{ keep: [] }});
}}
"""
    data = _run_ego_script(script, timeout=60)
    return data.get("videos", [])


def ego_create_blank_video(*, authuser: int = 0) -> dict[str, Any]:
    """Create a new blank Google Vids project via `ego-browser`."""
    script = f"""
const task = await taskSpace("gvids create");
const page = task.page("p1");
try {{
  await page.goto("https://docs.google.com/videos/u/{int(authuser)}/create", {{ timeout: 30000 }});
  await page.waitForURL(/\\/videos\\/d\\//, {{ timeout: 25000 }});
  const url = await page.url();
  const m = url.match(/\\/videos\\/d\\/([A-Za-z0-9_-]{{10,}})/);
  if (!m) {{
    console.log({_MARKER!r} + JSON.stringify({{ error: "Failed to resolve new doc ID from " + url }}));
  }} else {{
    console.log({_MARKER!r} + JSON.stringify({{ id: m[1], url: `https://docs.google.com/videos/d/${{m[1]}}/edit` }}));
  }}
}} finally {{
  await task.finish({{ keep: [] }});
}}
"""
    return _run_ego_script(script, timeout=60)


def ego_get_video_info(*, doc_id: str, authuser: int = 0) -> dict[str, Any]:
    """Inspect a Google Vids project's title, media IDs, and exports via `ego-browser`."""
    clean_id = extract_doc_id(doc_id)
    script = f"""
const docId = {json.dumps(clean_id)};
const task = await taskSpace("gvids info");
const page = task.page("p1");
try {{
  await page.goto(`https://docs.google.com/videos/u/{int(authuser)}/d/${{docId}}/edit`, {{ timeout: 30000 }});
  await page.waitForLoadState("load");
  await page.waitForTimeout(2500);
  const html = (await page.fetch(`/videos/d/${{docId}}/edit`)).body || "";
  const mToken = html.match(/"token"\\s*:\\s*"([^"]+)"/) || html.match(/(AMtJHw[A-Za-z0-9_-]+:\\d+)/);
  const mOuid = html.match(/"ouid"\\s*:\\s*"(\\d{{15,25}})"/);
  const mTitle = html.match(/<title>([^<]+)<\\/title>/i);
  const token = mToken ? mToken[1] : "";
  const ouid = mOuid ? mOuid[1] : "";
  const mediaIds = await page.evaluate(() => {{
    const ids = new Set();
    for (const r of performance.getEntriesByType("resource")) {{
      const m = r.name.match(/\\/v1\\/drive\\/media\\/([A-Za-z0-9_-]{{15,}})\\/playback/) || r.name.match(/mediaId=([A-Za-z0-9_-]{{15,}})/);
      if (m) ids.add(m[1]);
    }}
    return [...ids];
  }});
  let exportsRaw = null;
  if (token && ouid) {{
    const exRes = await page.fetch(
      `/videos/d/${{docId}}/getexports?token=${{encodeURIComponent(token)}}&ouid=${{encodeURIComponent(ouid)}}`,
      {{ method: "POST", headers: {{ "X-Same-Domain": "1", "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8" }}, body: "" }}
    );
    const cleaned = String(exRes.body || "").replace(/^\\)\\]\\}}'?\\s*/, "");
    try {{ exportsRaw = cleaned ? JSON.parse(cleaned) : []; }} catch {{ exportsRaw = cleaned; }}
  }}
  let title = mTitle ? mTitle[1].replace(/ - Google Vids$/, "") : "Untitled video";
  console.log({_MARKER!r} + JSON.stringify({{
    id: docId,
    title,
    url: `https://docs.google.com/videos/d/${{docId}}/edit`,
    ouid,
    media_ids: mediaIds,
    exports: exportsRaw,
  }}));
}} finally {{
  await task.finish({{ keep: [] }});
}}
"""
    return _run_ego_script(script, timeout=60)


def ego_get_transcript(*, doc_id: str, media_id: str, authuser: int = 0) -> dict[str, Any]:
    """Fetch word-level transcript via `ego-browser` `page.fetch()`."""
    clean_id = extract_doc_id(doc_id)
    script = f"""
const docId = {json.dumps(clean_id)};
const mediaId = {json.dumps(media_id)};
const task = await taskSpace("gvids transcript");
const page = task.page("p1");
try {{
  await page.goto(`https://docs.google.com/videos/u/{int(authuser)}/d/${{docId}}/edit`, {{ timeout: 30000 }});
  await page.waitForLoadState("load");
  const html = (await page.fetch(`/videos/d/${{docId}}/edit`)).body || "";
  const mToken = html.match(/"token"\\s*:\\s*"([^"]+)"/) || html.match(/(AMtJHw[A-Za-z0-9_-]+:\\d+)/);
  const mOuid = html.match(/"ouid"\\s*:\\s*"(\\d{{15,25}})"/);
  const res = await page.fetch(
    `/videos/d/${{docId}}/gettranscript?mediaId=${{encodeURIComponent(mediaId)}}&token=${{encodeURIComponent(mToken[1])}}&ouid=${{encodeURIComponent(mOuid[1])}}`,
    {{ headers: {{ "X-Same-Domain": "1" }} }}
  );
  const cleaned = String(res.body || "").replace(/^\\)\\]\\}}'?\\s*/, "");
  console.log({_MARKER!r} + JSON.stringify({{ raw: JSON.parse(cleaned) }}));
}} finally {{
  await task.finish({{ keep: [] }});
}}
"""
    data = _run_ego_script(script, timeout=60)
    parsed = parse_transcript_response(data.get("raw"))
    parsed["doc_id"] = clean_id
    parsed["media_id"] = media_id
    return parsed


def ego_list_presets(*, doc_id: str, authuser: int = 0) -> dict[str, Any]:
    """Fetch preset AI avatar actors and Gemini voices via `ego-browser`."""
    clean_id = extract_doc_id(doc_id)
    qs_actors = "&".join(f"actor_ids={a}" for a in PRESET_ACTOR_IDS)
    qs_voices = "&".join(f"voice_ids={v}" for v in PRESET_VOICE_IDS)
    script = f"""
const docId = {json.dumps(clean_id)};
const task = await taskSpace("gvids presets");
const page = task.page("p1");
try {{
  await page.goto(`https://docs.google.com/videos/u/{int(authuser)}/d/${{docId}}/edit`, {{ timeout: 30000 }});
  await page.waitForLoadState("load");
  const html = (await page.fetch(`/videos/d/${{docId}}/edit`)).body || "";
  const mToken = html.match(/"token"\\s*:\\s*"([^"]+)"/) || html.match(/(AMtJHw[A-Za-z0-9_-]+:\\d+)/);
  const mOuid = html.match(/"ouid"\\s*:\\s*"(\\d{{15,25}})"/);
  const res = await page.fetch(
    `/videos/d/${{docId}}/getencryptedpresetassets?{qs_actors}&{qs_voices}&token=${{encodeURIComponent(mToken[1])}}&ouid=${{encodeURIComponent(mOuid[1])}}`,
    {{ headers: {{ "X-Same-Domain": "1" }} }}
  );
  const cleaned = String(res.body || "").replace(/^\\)\\]\\}}'?\\s*/, "");
  console.log({_MARKER!r} + JSON.stringify({{ raw: JSON.parse(cleaned) }}));
}} finally {{
  await task.finish({{ keep: [] }});
}}
"""
    data = _run_ego_script(script, timeout=60)
    raw = data.get("raw")
    actors_out: list[dict[str, str]] = []
    voices_out: list[dict[str, str]] = []
    if isinstance(raw, list):
        for entry in raw:
            if isinstance(entry, list) and len(entry) >= 3 and entry[0] == "flix_get_encrypted_preset_assets_response":
                for item in entry[1] or []:
                    if isinstance(item, list) and len(item) >= 2 and isinstance(item[1], list):
                        actors_out.append({"id": str(item[0]), "mime_type": str(item[1][2] if len(item[1]) > 2 else "image/png")})
                for item in entry[2] or []:
                    if isinstance(item, list) and len(item) >= 2 and isinstance(item[1], list):
                        voices_out.append({"id": str(item[0]), "mime_type": str(item[1][2] if len(item[1]) > 2 else "audio/wav")})
                break
    return {
        "doc_id": clean_id,
        "actor_count": len(actors_out),
        "voice_count": len(voices_out),
        "actors": actors_out,
        "voices": voices_out,
    }


def ego_export_video(
    *,
    doc_id: str,
    authuser: int = 0,
    output_format: str = "mp4",
    out_path: str | Path | None = None,
    poll_interval: float = 5.0,
    max_polls: int = 60,
    no_wait: bool = False,
) -> dict[str, Any]:
    """Start Google Vids cloud export, poll until ready, and save via `ego-browser`."""
    fmt = output_format.lower().strip()
    if fmt not in {"mp4", "gif"}:
        raise ValueError("output_format must be 'mp4' or 'gif'.")
    clean_id = extract_doc_id(doc_id)
    abs_out = str(Path(out_path).expanduser().resolve()) if out_path else None
    if abs_out:
        Path(abs_out).parent.mkdir(parents=True, exist_ok=True)

    script = f"""
const docId = {json.dumps(clean_id)};
const fmt = {json.dumps(fmt)};
const absOut = {json.dumps(abs_out)};
const noWait = {json.dumps(bool(no_wait))};
const pollMs = {int(max(1.0, poll_interval) * 1000)};
const maxPolls = {int(max_polls)};
const task = await taskSpace("gvids export");
const page = task.page("p1");
try {{
  await page.goto(`https://docs.google.com/videos/u/{int(authuser)}/d/${{docId}}/edit`, {{ timeout: 30000 }});
  await page.waitForLoadState("load");
  const html = (await page.fetch(`/videos/d/${{docId}}/edit`)).body || "";
  const mToken = html.match(/"token"\\s*:\\s*"([^"]+)"/) || html.match(/(AMtJHw[A-Za-z0-9_-]+:\\d+)/);
  const mOuid = html.match(/"ouid"\\s*:\\s*"(\\d{{15,25}})"/);
  const token = mToken[1], ouid = mOuid[1];
  const parseResp = (b) => JSON.parse(String(b || "").replace(/^\\)\\]\\}}'?\\s*/, ""));

  const startRes = await page.fetch(
    `/videos/d/${{docId}}/startexport?token=${{encodeURIComponent(token)}}&ouid=${{encodeURIComponent(ouid)}}&outputFormat=${{fmt}}`,
    {{ method: "GET", headers: {{ "X-Same-Domain": "1" }} }}
  );
  let raw = parseResp(startRes.body);
  if (noWait) {{
    console.log({_MARKER!r} + JSON.stringify({{ raw, polls: 0, no_wait: true }}));
  }} else {{
    let polls = 0;
    const findStrs = (v) => typeof v === "string" ? [v] : Array.isArray(v) ? v.flatMap(findStrs) : (v && typeof v === "object" ? Object.values(v).flatMap(findStrs) : []);
    while (polls < maxPolls) {{
      const strs = findStrs(raw);
      const dl = strs.find(s => s.startsWith("https://") && (s.includes("googleusercontent.com") || s.includes("usercontent.google.com") || s.includes("drive.google.com") || s.includes("docs.google.com")));
      const done = Boolean(dl) || (Array.isArray(raw) && (raw[2] === true || raw[2] === 1));
      if (done) {{
        if (dl && absOut) {{
          const downloadPromise = page.waitForEvent("download", {{ timeout: 180000 }});
          await page.evaluate((u) => {{
            const a = document.createElement("a");
            a.href = u;
            a.rel = "noopener";
            document.body.appendChild(a);
            a.click();
            a.remove();
          }}, dl);
          const download = await downloadPromise;
          await download.saveAs(absOut);
        }}
        console.log({_MARKER!r} + JSON.stringify({{ raw, polls, download_url: dl || null, out_path: absOut }}));
        break;
      }}
      const op = strs.find(s => s.includes("operations/")) || (Array.isArray(raw) && typeof raw[0] === "string" ? raw[0] : null);
      if (!op) {{
        console.log({_MARKER!r} + JSON.stringify({{ error: "Export did not return an operation name", error_type: "ExportError" }}));
        break;
      }}
      await page.waitForTimeout(pollMs);
      polls++;
      const pollRes = await page.fetch(
        `/videos/d/${{docId}}/${{op.replace(/^\\//, "")}}?token=${{encodeURIComponent(token)}}&ouid=${{encodeURIComponent(ouid)}}`,
        {{ method: "GET", headers: {{ "X-Same-Domain": "1" }} }}
      );
      raw = parseResp(pollRes.body);
    }}
  }}
}} finally {{
  await task.finish({{ keep: [] }});
}}
"""
    data = _run_ego_script(script, timeout=int(max(120, poll_interval * max_polls + 60)))
    state = parse_export_operation(data.get("raw"))
    if state["error"]:
        raise ExportError(f"Google Vids export failed: {state['error']}")
    byte_size = Path(abs_out).stat().st_size if abs_out and Path(abs_out).exists() else None
    return {
        "doc_id": clean_id,
        "format": fmt,
        "status": "started" if no_wait else "completed",
        "polls": data.get("polls", 0),
        "operation_name": state["operation_name"],
        "download_url": data.get("download_url") or state["download_url"],
        "out_path": abs_out if byte_size is not None else None,
        "bytes": byte_size,
    }


def ego_generate_action(
    *,
    action: str,
    doc_id: str | None = None,
    authuser: int = 0,
    prompt: str = "",
    script_text: str = "",
    mode: str = "create",
    scope: str = "current",
    dry_run: bool = False,
    no_spend: bool = False,
) -> dict[str, Any]:
    """Run AI Video / Avatar / Voiceover / Docs-to-Video / Slides-to-Video in `ego-browser`."""
    if not dry_run:
        enforce_spend_policy(action=action, no_spend=no_spend)
    else:
        return {
            "status": "dry_run",
            "backend": "ego",
            "action": action,
            "doc_id": extract_doc_id(doc_id) if doc_id else None,
            "mode": mode,
            "scope": scope,
            "prompt": prompt,
            "script": script_text,
        }

    clean_id = extract_doc_id(doc_id) if doc_id else None
    if action in {"generate_ai_video", "generate_avatar", "generate_voiceover"} and not clean_id:
        raise ValueError(f"{action} requires doc_id")

    if action == "generate_ai_video":
        tab_label = {"create": "Create", "edit": "Edit", "animate": "Animate", "extend": "Extend"}[mode.lower()]
        body_js = f"""
  await page.goto("https://docs.google.com/videos/u/{int(authuser)}/d/{clean_id}/edit", {{ timeout: 30000 }});
  await page.waitForLoadState("load");
  await page.waitForSelector('loc=css:button[aria-label="Generate an AI video clip"]', {{ timeout: 25000 }});
  await page.click('loc=css:button[aria-label="Generate an AI video clip"]', {{ label: "open AI Video panel" }});
  await page.waitForSelector('loc=css:button[aria-label="{tab_label}"]', {{ timeout: 15000 }});
  await page.click('loc=css:button[aria-label="{tab_label}"]', {{ label: "select {tab_label} tab" }});
  await page.fill('div[role="tabpanel"] textarea, div[role="tabpanel"] [contenteditable="true"]', {json.dumps(prompt.strip())});
  await page.click('div[role="tabpanel"] button:has-text("Create")', {{ label: "submit AI video" }});
  await page.waitForTimeout(3000);
"""
    elif action == "generate_avatar":
        tab_name = "Current scene" if scope == "current" else "All scenes"
        body_js = f"""
  await page.goto("https://docs.google.com/videos/u/{int(authuser)}/d/{clean_id}/edit", {{ timeout: 30000 }});
  await page.waitForLoadState("load");
  await page.waitForTimeout(2500);
  await page.keyboard.press("Escape");
  await page.waitForTimeout(500);
  await page.waitForSelector('loc=css:button[aria-label="Generate an avatar"]', {{ timeout: 25000 }});
  await page.click('loc=css:button[aria-label="Generate an avatar"]', {{ label: "open Avatar panel" }});
  await page.waitForTimeout(1800);
  await page.click('loc=role:tab[name="{tab_name}"]', {{ label: "select {tab_name}" }});
  await page.waitForTimeout(500);

  // Focus Google Docs Kix SVG script editor and paste script
  const box = await page.evaluate(() => {{
    const svg = document.querySelector('[aria-label="Scripts"] svg') || document.querySelector('[aria-label="Scripts"]');
    if (!svg) return null;
    const r = svg.getBoundingClientRect();
    return {{ x: r.left + Math.min(80, r.width / 2), y: r.top + Math.min(30, r.height / 2) }};
  }});
  if (!box) {{
    throw new Error("Could not locate Scripts SVG box in AI avatar panel");
  }}
  await page.mouse.click(box.x, box.y, {{ label: "focus avatar script editor" }});
  await page.waitForTimeout(300);
  await page.keyboard.press("ControlOrMeta+a");
  await page.waitForTimeout(200);
  await page.keyboard.press("Backspace");
  await page.waitForTimeout(200);
  await page.keyboard.paste({json.dumps(script_text.strip())});
  await page.waitForTimeout(1200);

  // Click Preview button in right panel
  const prevBtn = await page.evaluate(() => {{
    const cands = [...document.querySelectorAll('button, [role="button"]')].filter(el => {{
      const t = (el.textContent || "").trim();
      const r = el.getBoundingClientRect();
      return t === "Preview" && r.width > 20 && r.left > 500;
    }});
    if (!cands.length) return null;
    const r = cands[cands.length - 1].getBoundingClientRect();
    return {{ x: r.left + r.width / 2, y: r.top + r.height / 2 }};
  }});
  if (!prevBtn) {{
    throw new Error("Preview button not found in AI avatar panel");
  }}
  await page.mouse.click(prevBtn.x, prevBtn.y, {{ label: "click Preview avatar" }});
  await page.waitForTimeout(3500);

  // Check for unsupported language toast before waiting for preview video
  const unsupported = await page.evaluate(() => {{
    const txt = document.body.innerText || "";
    return txt.includes("language isn't supported") || txt.includes("Preview unavailable");
  }});
  if (unsupported) {{
    throw new Error("Google Vids AI Avatar does not support this script language yet (e.g. zh is currently unsupported; use en/ja/es/fr/de/etc.).");
  }}

  // Wait up to 40s for Avatar preview video to render
  let previewReady = false;
  for (let i = 0; i < 14; i++) {{
    previewReady = await page.evaluate(() => Boolean(document.querySelector('video[aria-label="Avatar preview video"], video')));
    if (previewReady) break;
    await page.waitForTimeout(3000);
  }}
  if (!previewReady) {{
    throw new Error("Timed out waiting for Avatar preview video");
  }}

  // Scroll right panel down and click Generate
  await page.mouse.move(760, 450, {{ label: "hover avatar panel" }});
  await page.mouse.wheel(0, 600, {{ label: "scroll avatar panel down" }});
  await page.waitForTimeout(800);
  const genBtn = await page.evaluate(() => {{
    const cands = [...document.querySelectorAll('button, [role="button"]')].filter(el => {{
      const t = (el.textContent || "").trim();
      const r = el.getBoundingClientRect();
      return t === "Generate" && r.width > 20 && r.left > 500;
    }});
    if (!cands.length) return null;
    const r = cands[cands.length - 1].getBoundingClientRect();
    return {{ x: r.left + r.width / 2, y: r.top + r.height / 2 }};
  }});
  if (!genBtn) {{
    throw new Error("Generate button not found after Avatar preview");
  }}
  await page.mouse.click(genBtn.x, genBtn.y, {{ label: "click Generate avatar" }});

  // Keep tab alive until lip-sync render inserts into timeline (up to 6 minutes)
  let insertedTimer = null;
  for (let p = 0; p < 36; p++) {{
    await page.waitForTimeout(10000);
    const st = await page.evaluate(() => {{
      const timer = document.querySelector('[role="timer"]')?.textContent?.trim() || "";
      const txt = document.body.innerText || "";
      const generating = /Generating avatar/i.test(txt);
      return {{ timer, generating }};
    }});
    if (st.timer && !st.timer.includes("00:05.0")) {{
      insertedTimer = st.timer;
      break;
    }}
    if (!st.generating && p >= 3) {{
      break;
    }}
  }}
  if (!insertedTimer) {{
    throw new Error("Timed out waiting for AI Avatar to finish rendering and insert onto timeline");
  }}

  // Wait up to 30s for Drive auto-save ("Saved to Drive") before closing tab
  for (let s = 0; s < 15; s++) {{
    const saved = await page.evaluate(() => Boolean(document.querySelector('[aria-label*="Saved to Drive"]')));
    if (saved) break;
    await page.waitForTimeout(2000);
  }}
  await page.waitForTimeout(2000);
"""
    elif action == "generate_voiceover":
        tab_name = "Current scene" if scope == "current" else "All scenes"
        body_js = f"""
  await page.goto("https://docs.google.com/videos/u/{int(authuser)}/d/{clean_id}/edit", {{ timeout: 30000 }});
  await page.waitForLoadState("load");
  await page.waitForSelector('loc=css:button[aria-label="Generate a voiceover"]', {{ timeout: 25000 }});
  await page.click('loc=css:button[aria-label="Generate a voiceover"]', {{ label: "open Voiceover panel" }});
  await page.click('loc=role:tab[name="{tab_name}"]', {{ label: "select {tab_name}" }});
  await page.fill('aside[aria-label="AI voiceover"] [contenteditable="true"], aside[aria-label="AI voiceover"] textarea', {json.dumps(script_text.strip())});
  await page.click('aside[aria-label="AI voiceover"] button:has-text("Insert voiceover")', {{ label: "insert voiceover" }});
  await page.waitForTimeout(3000);
"""
    else:
        btn_text = "Docs to video" if action == "create_from_docs" else "Slides to video"
        body_js = f"""
  await page.goto("https://docs.google.com/videos/u/{int(authuser)}/", {{ timeout: 30000 }});
  await page.waitForLoadState("load");
  await page.click('button:has-text("{btn_text}")', {{ label: "open {btn_text}" }});
  await page.waitForTimeout(2500);
"""

    script = f"""
const task = await taskSpace("gvids {action}");
const page = task.page("p1");
try {{
{body_js}
  console.log({_MARKER!r} + JSON.stringify({{ status: "submitted", backend: "ego", action: {json.dumps(action)}, doc_id: {json.dumps(clean_id)}, url: await page.url() }}));
}} catch (err) {{
  console.log({_MARKER!r} + JSON.stringify({{ error: String(err?.message || err) }}));
}} finally {{
  await task.finish({{ keep: [] }});
}}
"""
    return _run_ego_script(script, timeout=450 if action == "generate_avatar" else 120)
