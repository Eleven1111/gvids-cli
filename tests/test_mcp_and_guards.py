"""Unit tests for spend guards, dry-run behavior, and MCP server tool exposure."""

from __future__ import annotations

import pytest

from gvids_cli.errors import SpendBlockedError
from gvids_cli.mcp_server import SPEND_TOOLS, create_mcp_server
from gvids_cli.ops_genai import generate_ai_video, generate_avatar, generate_voiceover


def test_genai_no_spend_guard_blocks_execution() -> None:
    with pytest.raises(SpendBlockedError):
        generate_ai_video(
            profile="default",
            doc_id="1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-AbCd",
            prompt="cinematic sunset",
            no_spend=True,
        )
    with pytest.raises(SpendBlockedError):
        generate_avatar(
            profile="default",
            doc_id="1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-AbCd",
            script="Hello world",
            no_spend=True,
        )
    with pytest.raises(SpendBlockedError):
        generate_voiceover(
            profile="default",
            doc_id="1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-AbCd",
            script="Hello world",
            no_spend=True,
        )


def test_genai_dry_run_succeeds_without_browser() -> None:
    res = generate_ai_video(
        profile="default",
        doc_id="1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-AbCd",
        prompt="product demo shot",
        mode="create",
        dry_run=True,
    )
    assert res["status"] == "dry_run"
    assert res["doc_id"] == "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-AbCd"


async def test_mcp_server_tool_count_and_no_spend_filter() -> None:
    full_srv = create_mcp_server(no_spend=False)
    full_tools = {t.name for t in await full_srv.list_tools()}
    assert len(full_tools) == 14
    for spend_name in SPEND_TOOLS:
        assert spend_name in full_tools

    safe_srv = create_mcp_server(no_spend=True)
    safe_tools = {t.name for t in await safe_srv.list_tools()}
    assert len(safe_tools) == 14 - len(SPEND_TOOLS)
    for spend_name in SPEND_TOOLS:
        assert spend_name not in safe_tools
