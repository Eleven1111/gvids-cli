"""Click CLI entry point for gvids-cli."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import click
from rich.console import Console
from rich.table import Table

from gvids_cli import __version__
from gvids_cli.config import DEFAULT_TARGET_EMAIL, resolve_profile_name
from gvids_cli.dispatch_ops import (
    op_auth_status,
    op_create_blank,
    op_create_from_source,
    op_export_video,
    op_generate_avatar,
    op_generate_video,
    op_generate_voiceover,
    op_get_info,
    op_get_quota,
    op_get_transcript,
    op_list_presets,
    op_list_videos,
)
from gvids_cli.errors import GvidsError
from gvids_cli.ops_read import QUOTA_FEATURE_BUCKETS
from gvids_cli.session import bind_ego_browser_profile, interactive_browser_login, list_profiles

console = Console(stderr=True)


def _emit(data: Any, *, as_json: bool) -> None:
    if as_json:
        click.echo(json.dumps(data, ensure_ascii=False, indent=2))
        return
    if isinstance(data, dict):
        for k, v in data.items():
            click.echo(f"{k}: {v}")
    else:
        click.echo(str(data))


def _handle_error(exc: GvidsError, *, as_json: bool) -> None:
    detail = getattr(exc, "detail", "")
    if as_json:
        payload: dict[str, Any] = {"ok": False, "error": str(exc), "type": type(exc).__name__}
        if detail:
            payload["detail"] = detail
        click.echo(json.dumps(payload, ensure_ascii=False))
    else:
        console.print(f"[red]Error ({type(exc).__name__}):[/red] {exc}")
        if detail:
            console.print(detail)
    sys.exit(exc.exit_code)


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(__version__, prog_name="gvids")
@click.option("--profile", default=None, help="Profile name (default: GVIDS_PROFILE or 'default').")
@click.option("--json", "as_json", is_flag=True, help="Output machine-readable JSON.")
@click.pass_context
def main(ctx: click.Context, profile: str | None, as_json: bool) -> None:
    """CLI & MCP server for Google Vids (docs.google.com/videos)."""
    ctx.ensure_object(dict)
    ctx.obj["profile"] = resolve_profile_name(profile)
    ctx.obj["as_json"] = as_json


@main.group()
def auth() -> None:
    """Manage Google Vids authentication and stored profiles."""


@auth.command("login")
@click.option("--email", default=DEFAULT_TARGET_EMAIL, show_default=True, help="Hint email for Google Sign-In.")
@click.option("--authuser", default=0, show_default=True, type=int, help="Google multi-login index (u/N).")
@click.option("--timeout", default=300, show_default=True, type=int, help="Login wait timeout in seconds.")
@click.pass_context
def auth_login(ctx: click.Context, email: str, authuser: int, timeout: int) -> None:
    """Open a persistent Chrome window to sign into Google Vids and store cookies."""
    profile = ctx.obj["profile"]
    as_json = ctx.obj["as_json"]
    try:
        console.print(f"Launching Chrome for profile [bold]{profile}[/bold] (target: {email})...")
        sess = interactive_browser_login(
            profile=profile,
            target_email=email,
            authuser=authuser,
            timeout_seconds=timeout,
        )
        _emit(
            {
                "ok": True,
                "profile": sess.profile,
                "backend": sess.backend,
                "email": sess.email,
                "ouid": sess.ouid,
                "cookie_count": len(sess.cookies),
            },
            as_json=as_json,
        )
    except GvidsError as exc:
        _handle_error(exc, as_json=as_json)


@auth.command("use-ego")
@click.option("--email", default=DEFAULT_TARGET_EMAIL, show_default=True, help="Target Google account email in ego-browser.")
@click.option("--max-authuser", default=4, show_default=True, type=int, help="Max Google multi-login index (u/0..u/N) to scan.")
@click.pass_context
def auth_use_ego(ctx: click.Context, email: str, max_authuser: int) -> None:
    """Bind profile to an already logged-in ego browser (`ego lite`) session (recommended with `ego-browser` skill; no cookies exported)."""
    profile = ctx.obj["profile"]
    as_json = ctx.obj["as_json"]
    try:
        sess = bind_ego_browser_profile(
            profile=profile,
            target_email=email or None,
            max_authuser=max_authuser,
        )
        _emit(
            {
                "ok": True,
                "profile": sess.profile,
                "backend": sess.backend,
                "email": sess.email,
                "authuser": sess.authuser,
                "ouid": sess.ouid,
            },
            as_json=as_json,
        )
    except GvidsError as exc:
        _handle_error(exc, as_json=as_json)


@auth.command("status")
@click.pass_context
def auth_status(ctx: click.Context) -> None:
    """Verify the stored profile against live Google Vids."""
    profile = ctx.obj["profile"]
    as_json = ctx.obj["as_json"]
    try:
        res = op_auth_status(profile)
        _emit({"ok": True, **res}, as_json=as_json)
    except GvidsError as exc:
        _handle_error(exc, as_json=as_json)


@auth.command("profiles")
@click.pass_context
def auth_profiles(ctx: click.Context) -> None:
    """List locally stored gvids-cli profiles."""
    as_json = ctx.obj["as_json"]
    rows = list_profiles()
    if as_json:
        _emit({"ok": True, "profiles": rows}, as_json=True)
        return
    if not rows:
        click.echo("No profiles saved yet. Run `gvids auth use-ego` or `gvids auth login`.")
        return
    table = Table(title="gvids-cli Profiles")
    table.add_column("Profile")
    table.add_column("Email")
    table.add_column("AuthUser")
    table.add_column("Cookies")
    for r in rows:
        table.add_row(
            str(r.get("profile", "")),
            str(r.get("email", "")),
            str(r.get("authuser", "")),
            str(r.get("cookie_count", "")),
        )
    Console().print(table)


@main.command("list")
@click.option("--limit", default=25, show_default=True, type=int, help="Max videos to return.")
@click.option("--query", default=None, help="Filter by title substring.")
@click.pass_context
def cmd_list(ctx: click.Context, limit: int, query: str | None) -> None:
    """List Google Vids projects."""
    profile = ctx.obj["profile"]
    as_json = ctx.obj["as_json"]
    try:
        items = op_list_videos(profile, limit=limit, query=query)
        if as_json:
            _emit({"ok": True, "count": len(items), "videos": items}, as_json=True)
            return
        if not items:
            click.echo("No Google Vids projects found.")
            return
        table = Table(title=f"Google Vids ({len(items)})")
        table.add_column("#", justify="right")
        table.add_column("Title")
        table.add_column("ID")
        table.add_column("Modified")
        for idx, item in enumerate(items, start=1):
            table.add_row(str(idx), str(item.get("title") or ""), str(item.get("id") or ""), str(item.get("modified_date") or ""))
        Console().print(table)
    except GvidsError as exc:
        _handle_error(exc, as_json=as_json)


@main.command("create")
@click.pass_context
def cmd_create(ctx: click.Context) -> None:
    """Create a new blank Google Vids project."""
    try:
        res = op_create_blank(ctx.obj["profile"])
        _emit({"ok": True, **res}, as_json=ctx.obj["as_json"])
    except GvidsError as exc:
        _handle_error(exc, as_json=ctx.obj["as_json"])


@main.command("info")
@click.argument("doc_id")
@click.pass_context
def cmd_info(ctx: click.Context, doc_id: str) -> None:
    """Inspect a Google Vids project's metadata, media IDs, and exports."""
    try:
        res = op_get_info(ctx.obj["profile"], doc_id)
        _emit({"ok": True, **res}, as_json=ctx.obj["as_json"])
    except (GvidsError, ValueError) as exc:
        if isinstance(exc, GvidsError):
            _handle_error(exc, as_json=ctx.obj["as_json"])
        raise click.BadParameter(str(exc)) from exc


@main.command("quota")
@click.option("--doc-id", default=None, help="Optional Vids doc ID to bootstrap X-Server-Token from.")
@click.option(
    "--bucket",
    default="overview",
    show_default=True,
    type=click.Choice(sorted(QUOTA_FEATURE_BUCKETS.keys())),
    help="GenAI feature quota bucket.",
)
@click.pass_context
def cmd_quota(ctx: click.Context, doc_id: str | None, bucket: str) -> None:
    """Query Google Vids GenAI quota summary."""
    try:
        res = op_get_quota(ctx.obj["profile"], doc_id=doc_id, bucket=bucket)
        _emit({"ok": True, **res}, as_json=ctx.obj["as_json"])
    except GvidsError as exc:
        _handle_error(exc, as_json=ctx.obj["as_json"])


@main.command("transcript")
@click.argument("doc_id")
@click.option("--media-id", required=True, help="Drive media ID inside the Vids project.")
@click.pass_context
def cmd_transcript(ctx: click.Context, doc_id: str, media_id: str) -> None:
    """Fetch word-level transcript for a media clip in a Google Vids project."""
    try:
        res = op_get_transcript(ctx.obj["profile"], doc_id, media_id=media_id)
        _emit({"ok": True, **res}, as_json=ctx.obj["as_json"])
    except GvidsError as exc:
        _handle_error(exc, as_json=ctx.obj["as_json"])


@main.command("presets")
@click.argument("doc_id")
@click.pass_context
def cmd_presets(ctx: click.Context, doc_id: str) -> None:
    """List preset AI avatar actors and Gemini voices available to Google Vids."""
    try:
        res = op_list_presets(ctx.obj["profile"], doc_id)
        _emit({"ok": True, **res}, as_json=ctx.obj["as_json"])
    except GvidsError as exc:
        _handle_error(exc, as_json=ctx.obj["as_json"])


@main.command("export")
@click.argument("doc_id")
@click.option("--format", "fmt", default="mp4", show_default=True, type=click.Choice(["mp4", "gif"]))
@click.option("--out", "out_path", type=click.Path(path_type=Path), default=None, help="Output file path.")
@click.option("--poll-interval", default=5.0, show_default=True, type=float)
@click.option("--max-polls", default=180, show_default=True, type=int)
@click.option("--no-wait", is_flag=True, help="Return immediately after starting export.")
@click.pass_context
def cmd_export(
    ctx: click.Context,
    doc_id: str,
    fmt: str,
    out_path: Path | None,
    poll_interval: float,
    max_polls: int,
    no_wait: bool,
) -> None:
    """Trigger Google Vids cloud export (MP4 or GIF), poll, and download."""
    try:
        res = op_export_video(
            ctx.obj["profile"],
            doc_id,
            output_format=fmt,
            out_path=out_path,
            poll_interval=poll_interval,
            max_polls=max_polls,
            no_wait=no_wait,
        )
        _emit({"ok": True, **res}, as_json=ctx.obj["as_json"])
    except GvidsError as exc:
        _handle_error(exc, as_json=ctx.obj["as_json"])


@main.group()
def generate() -> None:
    """Run Google Vids AI generation workflows."""


@generate.command("video")
@click.argument("doc_id")
@click.option("--prompt", required=True, help="Video generation prompt.")
@click.option("--mode", default="create", show_default=True, type=click.Choice(["create", "edit", "animate", "extend"]))
@click.option("--headed", is_flag=True, help="Show browser window while executing (http backend).")
@click.option("--dry-run", is_flag=True, help="Validate inputs without launching browser or spending quota.")
@click.option("--no-spend", is_flag=True, help="Block quota-consuming execution.")
@click.pass_context
def gen_video(ctx: click.Context, doc_id: str, prompt: str, mode: str, headed: bool, dry_run: bool, no_spend: bool) -> None:
    """Generate an AI video clip inside a Google Vids project."""
    try:
        res = op_generate_video(
            ctx.obj["profile"],
            doc_id=doc_id,
            prompt=prompt,
            mode=mode,
            headless=not headed,
            dry_run=dry_run,
            no_spend=no_spend,
        )
        _emit({"ok": True, **res}, as_json=ctx.obj["as_json"])
    except GvidsError as exc:
        _handle_error(exc, as_json=ctx.obj["as_json"])


@generate.command("avatar")
@click.argument("doc_id")
@click.option("--script", required=True, help="Spoken script for the AI avatar.")
@click.option("--scope", default="current", show_default=True, type=click.Choice(["current", "all"]))
@click.option("--headed", is_flag=True, help="Show browser window while executing (http backend).")
@click.option("--dry-run", is_flag=True, help="Validate inputs without launching browser or spending quota.")
@click.option("--no-spend", is_flag=True, help="Block quota-consuming execution.")
@click.pass_context
def gen_avatar(ctx: click.Context, doc_id: str, script: str, scope: str, headed: bool, dry_run: bool, no_spend: bool) -> None:
    """Generate an AI avatar narration clip inside a Google Vids project."""
    try:
        res = op_generate_avatar(
            ctx.obj["profile"],
            doc_id=doc_id,
            script=script,
            scope=scope,
            headless=not headed,
            dry_run=dry_run,
            no_spend=no_spend,
        )
        _emit({"ok": True, **res}, as_json=ctx.obj["as_json"])
    except GvidsError as exc:
        _handle_error(exc, as_json=ctx.obj["as_json"])


@generate.command("voiceover")
@click.argument("doc_id")
@click.option("--script", required=True, help="Spoken script for the AI voiceover.")
@click.option("--scope", default="current", show_default=True, type=click.Choice(["current", "all"]))
@click.option("--headed", is_flag=True, help="Show browser window while executing (http backend).")
@click.option("--dry-run", is_flag=True, help="Validate inputs without launching browser or spending quota.")
@click.option("--no-spend", is_flag=True, help="Block quota-consuming execution.")
@click.pass_context
def gen_voiceover(ctx: click.Context, doc_id: str, script: str, scope: str, headed: bool, dry_run: bool, no_spend: bool) -> None:
    """Generate and insert an AI voiceover inside a Google Vids project."""
    try:
        res = op_generate_voiceover(
            ctx.obj["profile"],
            doc_id=doc_id,
            script=script,
            scope=scope,
            headless=not headed,
            dry_run=dry_run,
            no_spend=no_spend,
        )
        _emit({"ok": True, **res}, as_json=ctx.obj["as_json"])
    except GvidsError as exc:
        _handle_error(exc, as_json=ctx.obj["as_json"])


@generate.command("from-doc")
@click.option("--prompt", default="", help="Optional guidance prompt.")
@click.option("--dry-run", is_flag=True, help="Validate inputs without launching browser.")
@click.option("--no-spend", is_flag=True, help="Block quota-consuming execution.")
@click.pass_context
def gen_from_doc(ctx: click.Context, prompt: str, dry_run: bool, no_spend: bool) -> None:
    """Launch Google Vids `Docs to video` workflow."""
    try:
        res = op_create_from_source(
            ctx.obj["profile"],
            source_type="docs",
            prompt=prompt,
            dry_run=dry_run,
            no_spend=no_spend,
        )
        _emit({"ok": True, **res}, as_json=ctx.obj["as_json"])
    except GvidsError as exc:
        _handle_error(exc, as_json=ctx.obj["as_json"])


@generate.command("from-slides")
@click.option("--prompt", default="", help="Optional guidance prompt.")
@click.option("--dry-run", is_flag=True, help="Validate inputs without launching browser.")
@click.option("--no-spend", is_flag=True, help="Block quota-consuming execution.")
@click.pass_context
def gen_from_slides(ctx: click.Context, prompt: str, dry_run: bool, no_spend: bool) -> None:
    """Launch Google Vids `Slides to video` workflow."""
    try:
        res = op_create_from_source(
            ctx.obj["profile"],
            source_type="slides",
            prompt=prompt,
            dry_run=dry_run,
            no_spend=no_spend,
        )
        _emit({"ok": True, **res}, as_json=ctx.obj["as_json"])
    except GvidsError as exc:
        _handle_error(exc, as_json=ctx.obj["as_json"])


@main.group()
def mcp() -> None:
    """Run the Google Vids MCP server."""


@mcp.command("run")
@click.option("--no-spend", is_flag=True, default=False, help="Hide quota-consuming AI generation tools.")
@click.pass_context
def mcp_run(ctx: click.Context, no_spend: bool) -> None:
    """Start the Google Vids MCP server over stdio."""
    from gvids_cli.mcp_server import run_stdio

    asyncio.run(run_stdio(no_spend=no_spend or None, default_profile=ctx.obj["profile"]))
