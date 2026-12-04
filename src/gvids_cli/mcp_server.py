"""MCP server for Google Vids (mcp>=2.0.0 MCPServer with stdout isolation & --no-spend guard)."""

from __future__ import annotations

import asyncio
import io
import os
import sys
from typing import Any

import anyio
from mcp.server import MCPServer
from mcp.server.mcpserver.context import Context
from mcp.types import CallToolResult, InputRequiredResult

from gvids_cli import __version__
from gvids_cli.config import resolve_profile_name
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
from gvids_cli.session import list_profiles

SPEND_TOOLS: tuple[str, ...] = (
    "gvids_generate_video",
    "gvids_generate_avatar",
    "gvids_generate_voiceover",
    "gvids_docs_to_video",
    "gvids_slides_to_video",
)

_FALSY = ("", "0", "false", "off", "no", "n", "f")


def no_spend_active() -> bool:
    raw = os.environ.get("GVIDS_MCP_NO_SPEND", "").strip().lower()
    return raw not in _FALSY


class GvidsMCPServer(MCPServer):
    """MCPServer subclass that sets `is_error=True` whenever `ok` is `False`."""

    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any],
        context: Context[Any, Any] | None = None,
    ) -> CallToolResult | InputRequiredResult:
        result = await super().call_tool(name, arguments, context)
        if (
            isinstance(result, CallToolResult)
            and not result.is_error
            and isinstance(result.structured_content, dict)
            and result.structured_content.get("ok") is False
        ):
            return result.model_copy(update={"is_error": True})
        return result


def _redirect_stdout_to_stderr() -> None:
    if sys.stdout is not sys.stderr:
        if hasattr(sys.stderr, "buffer") and sys.stderr.buffer is not None:
            sys.stdout = io.TextIOWrapper(
                sys.stderr.buffer,
                encoding="utf-8",
                errors="replace",
                line_buffering=True,
            )
        else:
            sys.stdout = sys.stderr


def apply_no_spend_policy(srv: MCPServer) -> list[str]:
    removed: list[str] = []
    for tool_name in SPEND_TOOLS:
        try:
            srv.remove_tool(tool_name)
            removed.append(tool_name)
        except Exception:
            pass
    return removed


def create_mcp_server(
    *,
    no_spend: bool | None = None,
    default_profile: str | None = None,
) -> GvidsMCPServer:
    resolved_default = resolve_profile_name(default_profile)
    srv = GvidsMCPServer(
        name="gvids-cli",
        instructions=(
            f"Google Vids CLI MCP server v{__version__}. "
            "Use gvids_auth_status and gvids_list to inspect projects, gvids_export to render/download MP4/GIF, "
            "and gvids_generate_* tools for AI Video, Avatar, and Voiceover workflows."
        ),
    )

    def _run_guarded(profile: str | None, fn: Any) -> dict[str, Any]:
        prof = resolve_profile_name(profile or resolved_default)
        try:
            res = fn(prof)
            if isinstance(res, dict):
                return {"ok": True, "profile": prof, **res}
            return {"ok": True, "profile": prof, "result": res}
        except (GvidsError, ValueError) as exc:
            return {"ok": False, "profile": prof, "error": str(exc), "error_type": type(exc).__name__}

    @srv.tool()
    async def gvids_auth_status(profile: str | None = None) -> dict[str, Any]:
        """Verify stored Google Vids session and return account email and ouid."""
        return await asyncio.to_thread(_run_guarded, profile, op_auth_status)

    @srv.tool()
    async def gvids_list_profiles() -> dict[str, Any]:
        """List locally stored gvids-cli profiles."""
        return {"ok": True, "profiles": list_profiles()}

    @srv.tool()
    async def gvids_list(
        limit: int = 25,
        query: str | None = None,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """List Google Vids projects."""
        return await asyncio.to_thread(
            _run_guarded,
            profile,
            lambda prof: {"videos": (items := op_list_videos(prof, limit=limit, query=query)), "count": len(items)},
        )

    @srv.tool()
    async def gvids_create(profile: str | None = None) -> dict[str, Any]:
        """Create a new blank Google Vids project."""
        return await asyncio.to_thread(_run_guarded, profile, op_create_blank)

    @srv.tool()
    async def gvids_info(doc_id: str, profile: str | None = None) -> dict[str, Any]:
        """Inspect a Google Vids project's title, media IDs, and active exports."""
        return await asyncio.to_thread(_run_guarded, profile, lambda prof: op_get_info(prof, doc_id))

    @srv.tool()
    async def gvids_quota(
        doc_id: str | None = None,
        bucket: str = "overview",
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Query Google Vids GenAI quota summary."""
        return await asyncio.to_thread(
            _run_guarded, profile, lambda prof: op_get_quota(prof, doc_id=doc_id, bucket=bucket)
        )

    @srv.tool()
    async def gvids_transcript(
        doc_id: str,
        media_id: str,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Fetch word-level transcript for a media clip inside a Google Vids project."""
        return await asyncio.to_thread(
            _run_guarded, profile, lambda prof: op_get_transcript(prof, doc_id, media_id=media_id)
        )

    @srv.tool()
    async def gvids_presets(doc_id: str, profile: str | None = None) -> dict[str, Any]:
        """List preset AI avatar actors and Gemini voices."""
        return await asyncio.to_thread(_run_guarded, profile, lambda prof: op_list_presets(prof, doc_id))

    @srv.tool()
    async def gvids_export(
        doc_id: str,
        output_format: str = "mp4",
        out_path: str | None = None,
        no_wait: bool = False,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Start cloud export (mp4 or gif), poll until ready, and optionally download."""
        return await asyncio.to_thread(
            _run_guarded,
            profile,
            lambda prof: op_export_video(prof, doc_id, output_format=output_format, out_path=out_path, no_wait=no_wait),
        )

    @srv.tool()
    async def gvids_generate_video(
        doc_id: str,
        prompt: str,
        mode: str = "create",
        dry_run: bool = False,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Generate an AI video clip inside a Google Vids project."""
        return await asyncio.to_thread(
            _run_guarded,
            profile,
            lambda prof: op_generate_video(prof, doc_id=doc_id, prompt=prompt, mode=mode, dry_run=dry_run),
        )

    @srv.tool()
    async def gvids_generate_avatar(
        doc_id: str,
        script: str,
        scope: str = "current",
        dry_run: bool = False,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Generate an AI avatar clip inside a Google Vids project."""
        return await asyncio.to_thread(
            _run_guarded,
            profile,
            lambda prof: op_generate_avatar(prof, doc_id=doc_id, script=script, scope=scope, dry_run=dry_run),
        )

    @srv.tool()
    async def gvids_generate_voiceover(
        doc_id: str,
        script: str,
        scope: str = "current",
        dry_run: bool = False,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Generate and insert an AI voiceover inside a Google Vids project."""
        return await asyncio.to_thread(
            _run_guarded,
            profile,
            lambda prof: op_generate_voiceover(prof, doc_id=doc_id, script=script, scope=scope, dry_run=dry_run),
        )

    @srv.tool()
    async def gvids_docs_to_video(
        prompt: str = "",
        dry_run: bool = False,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Launch Google Vids Docs-to-Video workflow."""
        return await asyncio.to_thread(
            _run_guarded,
            profile,
            lambda prof: op_create_from_source(prof, source_type="docs", prompt=prompt, dry_run=dry_run),
        )

    @srv.tool()
    async def gvids_slides_to_video(
        prompt: str = "",
        dry_run: bool = False,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Launch Google Vids Slides-to-Video workflow."""
        return await asyncio.to_thread(
            _run_guarded,
            profile,
            lambda prof: op_create_from_source(prof, source_type="slides", prompt=prompt, dry_run=dry_run),
        )

    should_no_spend = no_spend_active() if no_spend is None else no_spend
    if should_no_spend:
        apply_no_spend_policy(srv)

    return srv


async def run_stdio(*, no_spend: bool | None = None, default_profile: str | None = None) -> None:
    """Run the Google Vids MCP server over stdio transport."""
    from mcp.server.stdio import stdio_server

    protocol_stdout = anyio.wrap_file(io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8"))
    _redirect_stdout_to_stderr()

    srv = create_mcp_server(no_spend=no_spend, default_profile=default_profile)
    lowlevel = srv._lowlevel_server  # type: ignore[attr-defined]
    async with stdio_server(stdout=protocol_stdout) as (read_stream, write_stream):
        await lowlevel.run(
            read_stream,
            write_stream,
            lowlevel.create_initialization_options(),
        )


def main_stdio() -> None:
    asyncio.run(run_stdio())
