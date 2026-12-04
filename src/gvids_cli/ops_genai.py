"""Hybrid browser-backed GenAI operations for Google Vids with spend guards.

These operations reuse the persistent Chrome profile created by `gvids auth login`
to drive Google Vids' AI Video, AI Avatar, AI Voiceover, Docs-to-Video, and
Slides-to-Video workflows while intercepting `appsgenaiserver-pa` responses.
"""

from __future__ import annotations

import time
from typing import Any

from gvids_cli.client import extract_doc_id
from gvids_cli.config import VIDS_BASE_URL, profile_browser_dir, resolve_profile_name
from gvids_cli.errors import AuthError, GvidsError, SpendBlockedError


def enforce_spend_policy(*, action: str, no_spend: bool = False) -> None:
    """Raise `SpendBlockedError` when `--no-spend` policy is enabled."""
    if no_spend:
        raise SpendBlockedError(
            f"Blocked quota-consuming action {action!r} because --no-spend is active."
        )


def _ensure_browser_profile_ready(profile: str | None) -> tuple[str, str]:
    name = resolve_profile_name(profile)
    bdir = profile_browser_dir(name)
    if not bdir.exists():
        raise AuthError(
            f"No persistent browser profile found for {name!r} at {bdir}. "
            f"Run `gvids auth login --profile {name}` first."
        )
    return name, str(bdir)


def _open_vids_editor_page(
    *,
    profile: str | None,
    doc_id: str,
    headless: bool = True,
    channel: str | None = "chrome",
):
    from playwright.sync_api import sync_playwright

    _, bdir = _ensure_browser_profile_ready(profile)
    clean_id = extract_doc_id(doc_id)
    pw = sync_playwright().start()
    launch_kwargs: dict[str, Any] = {
        "user_data_dir": bdir,
        "headless": headless,
        "args": ["--disable-blink-features=AutomationControlled"],
    }
    if channel:
        launch_kwargs["channel"] = channel
    try:
        context = pw.chromium.launch_persistent_context(**launch_kwargs)
    except Exception:
        launch_kwargs.pop("channel", None)
        context = pw.chromium.launch_persistent_context(**launch_kwargs)

    page = context.pages[0] if context.pages else context.new_page()
    url = f"{VIDS_BASE_URL}/d/{clean_id}/edit"
    page.goto(url, wait_until="domcontentloaded", timeout=45_000)
    if "accounts.google.com" in (page.url or ""):
        context.close()
        pw.stop()
        raise AuthError("Browser profile session expired. Run `gvids auth login` again.")
    page.wait_for_selector('button[aria-label="Generate an AI video clip"]', timeout=30_000)
    return pw, context, page, clean_id


def generate_ai_video(
    *,
    profile: str | None,
    doc_id: str,
    prompt: str,
    mode: str = "create",
    headless: bool = True,
    dry_run: bool = False,
    no_spend: bool = False,
) -> dict[str, Any]:
    """Trigger Google Vids' AI Video panel (`Create` / `Edit` / `Animate` / `Extend`)."""
    valid_modes = {"create": "Create", "edit": "Edit", "animate": "Animate", "extend": "Extend"}
    mode_key = mode.lower().strip()
    if mode_key not in valid_modes:
        raise ValueError(f"Unsupported mode {mode!r}; choose from {', '.join(valid_modes)}.")
    if not prompt.strip():
        raise ValueError("Prompt must not be empty.")

    clean_id = extract_doc_id(doc_id)
    if not dry_run:
        enforce_spend_policy(action="generate_ai_video", no_spend=no_spend)
    else:
        return {
            "status": "dry_run",
            "action": "generate_ai_video",
            "doc_id": clean_id,
            "mode": mode_key,
            "prompt": prompt.strip(),
        }

    pw, context, page, clean_id = _open_vids_editor_page(
        profile=profile, doc_id=clean_id, headless=headless
    )
    genai_responses: list[dict[str, Any]] = []

    def _on_response(resp: Any) -> None:
        if "appsgenaiserver-pa.clients6.google.com/v1/genai/" in resp.url:
            genai_responses.append({"url": resp.url, "status": resp.status})

    page.on("response", _on_response)
    try:
        page.click('button[aria-label="Generate an AI video clip"]')
        page.wait_for_selector(f'button[aria-label="{valid_modes[mode_key]}"]', timeout=15_000)
        page.click(f'button[aria-label="{valid_modes[mode_key]}"]')
        textbox = page.locator('div[role="tabpanel"] textarea, div[role="tabpanel"] [contenteditable="true"]').first
        textbox.click()
        textbox.fill(prompt.strip())
        create_btn = page.locator('div[role="tabpanel"] button:has-text("Create")').first
        create_btn.click()
        time.sleep(4.0)
        return {
            "status": "submitted",
            "action": "generate_ai_video",
            "doc_id": clean_id,
            "mode": mode_key,
            "prompt": prompt.strip(),
            "genai_responses": genai_responses[-5:],
        }
    finally:
        context.close()
        pw.stop()


def generate_avatar(
    *,
    profile: str | None,
    doc_id: str,
    script: str,
    scope: str = "current",
    headless: bool = True,
    dry_run: bool = False,
    no_spend: bool = False,
) -> dict[str, Any]:
    """Trigger Google Vids' AI Avatar panel for current scene or all scenes."""
    scope_key = scope.lower().strip()
    if scope_key not in {"current", "all"}:
        raise ValueError("scope must be 'current' or 'all'.")
    if not script.strip():
        raise ValueError("Script must not be empty.")

    clean_id = extract_doc_id(doc_id)
    if not dry_run:
        enforce_spend_policy(action="generate_avatar", no_spend=no_spend)
    else:
        return {
            "status": "dry_run",
            "action": "generate_avatar",
            "doc_id": clean_id,
            "scope": scope_key,
            "script": script.strip(),
        }

    pw, context, page, clean_id = _open_vids_editor_page(
        profile=profile, doc_id=clean_id, headless=headless
    )
    genai_responses: list[dict[str, Any]] = []
    page.on(
        "response",
        lambda r: genai_responses.append({"url": r.url, "status": r.status})
        if "appsgenaiserver-pa.clients6.google.com/v1/genai/" in r.url
        else None,
    )
    try:
        page.click('button[aria-label="Generate an avatar"]')
        tab_name = "Current scene" if scope_key == "current" else "All scenes"
        page.get_by_role("tab", name=tab_name).click(timeout=15_000)
        script_area = page.locator('aside[aria-label="AI avatar"] [contenteditable="true"], aside[aria-label="AI avatar"] textarea').first
        script_area.click()
        script_area.fill(script.strip())
        submit_btn = page.locator('aside[aria-label="AI avatar"] button:has-text("Generate"), aside[aria-label="AI avatar"] button:has-text("Preview")').first
        submit_btn.click()
        time.sleep(4.0)
        return {
            "status": "submitted",
            "action": "generate_avatar",
            "doc_id": clean_id,
            "scope": scope_key,
            "script": script.strip(),
            "genai_responses": genai_responses[-5:],
        }
    finally:
        context.close()
        pw.stop()


def generate_voiceover(
    *,
    profile: str | None,
    doc_id: str,
    script: str,
    scope: str = "current",
    headless: bool = True,
    dry_run: bool = False,
    no_spend: bool = False,
) -> dict[str, Any]:
    """Trigger Google Vids' AI Voiceover panel and insert generated voiceover."""
    scope_key = scope.lower().strip()
    if scope_key not in {"current", "all"}:
        raise ValueError("scope must be 'current' or 'all'.")
    if not script.strip():
        raise ValueError("Script must not be empty.")

    clean_id = extract_doc_id(doc_id)
    if not dry_run:
        enforce_spend_policy(action="generate_voiceover", no_spend=no_spend)
    else:
        return {
            "status": "dry_run",
            "action": "generate_voiceover",
            "doc_id": clean_id,
            "scope": scope_key,
            "script": script.strip(),
        }

    pw, context, page, clean_id = _open_vids_editor_page(
        profile=profile, doc_id=clean_id, headless=headless
    )
    genai_responses: list[dict[str, Any]] = []
    page.on(
        "response",
        lambda r: genai_responses.append({"url": r.url, "status": r.status})
        if "appsgenaiserver-pa.clients6.google.com/v1/genai/" in r.url
        else None,
    )
    try:
        page.click('button[aria-label="Generate a voiceover"]')
        tab_name = "Current scene" if scope_key == "current" else "All scenes"
        page.get_by_role("tab", name=tab_name).click(timeout=15_000)
        script_area = page.locator('aside[aria-label="AI voiceover"] [contenteditable="true"], aside[aria-label="AI voiceover"] textarea').first
        script_area.click()
        script_area.fill(script.strip())
        page.locator('aside[aria-label="AI voiceover"] button:has-text("Insert voiceover")').first.click()
        time.sleep(4.0)
        return {
            "status": "submitted",
            "action": "generate_voiceover",
            "doc_id": clean_id,
            "scope": scope_key,
            "script": script.strip(),
            "genai_responses": genai_responses[-5:],
        }
    finally:
        context.close()
        pw.stop()


def create_from_source(
    *,
    profile: str | None,
    source_type: str,
    prompt: str = "",
    headless: bool = False,
    dry_run: bool = False,
    no_spend: bool = False,
) -> dict[str, Any]:
    """Open Google Vids homescreen and launch `Docs to video` or `Slides to video`."""
    kind = source_type.lower().strip()
    label_map = {"docs": "Docs to video", "slides": "Slides to video"}
    if kind not in label_map:
        raise ValueError("source_type must be 'docs' or 'slides'.")

    if not dry_run:
        enforce_spend_policy(action=f"create_from_{kind}", no_spend=no_spend)
    else:
        return {
            "status": "dry_run",
            "action": f"create_from_{kind}",
            "source_type": kind,
            "prompt": prompt.strip(),
        }

    from playwright.sync_api import sync_playwright

    _, bdir = _ensure_browser_profile_ready(profile)
    pw = sync_playwright().start()
    try:
        context = pw.chromium.launch_persistent_context(
            user_data_dir=bdir,
            headless=headless,
            args=["--disable-blink-features=AutomationControlled"],
        )
    except Exception as exc:
        pw.stop()
        raise GvidsError(f"Failed to launch browser profile: {exc}") from exc

    try:
        page = context.pages[0] if context.pages else context.new_page()
        page.goto(f"{VIDS_BASE_URL}/u/0/", wait_until="domcontentloaded", timeout=45_000)
        page.locator(f'button:has-text("{label_map[kind]}")').first.click(timeout=20_000)
        time.sleep(3.0)
        return {
            "status": "opened",
            "action": f"create_from_{kind}",
            "url": page.url,
        }
    finally:
        context.close()
        pw.stop()
