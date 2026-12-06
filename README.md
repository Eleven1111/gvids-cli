# gvids-cli

English | [简体中文](./README.zh-CN.md)

CLI and MCP server for **Google Vids** (`docs.google.com/videos`): list projects, read transcripts, export MP4/GIF, and drive AI Avatar / AI Video / AI Voiceover generation from the terminal or from an AI agent.

> Unofficial. Reverse-engineered from the Google Vids web app; private endpoints may change without notice.

## Features

| Area | Commands |
|---|---|
| Auth | `auth use-ego`, `auth login`, `auth status`, `auth profiles` |
| Projects | `list`, `create`, `info <DOC_ID>` |
| Read | `transcript`, `presets` (53 preset avatars, 30 Gemini voices), `quota` |
| Export | `export <DOC_ID> --format mp4\|gif --out FILE` (cloud render, poll, download) |
| AI generation | `generate avatar`, `generate video`, `generate voiceover`, `generate from-doc`, `generate from-slides` |
| MCP | `mcp run [--no-spend]` — 14 tools (9 read/export + 5 spend-guarded generation tools) |

`<DOC_ID>` accepts either a bare ID or a full `docs.google.com/videos/d/...` URL. Add `--json` before the subcommand for machine-readable output.

## Two Backends

- **`ego`** — reuses a Google account already signed in inside `ego-browser` (executes `page.fetch()` and native downloads in that session; **no cookies are exported to disk**).
- **`http`** — pure `httpx` with `SAPISIDHASH`, using cookies saved by `gvids auth login` (a persistent Chrome profile).

## Installation

### Prerequisites (Recommended)

- **Python 3.12+** and [`uv`](https://docs.astral.sh/uv/)
- **ego browser ([`ego lite`](https://lite.ego.app/)) & `ego-browser` skill** *(Required for the recommended `ego` backend & Agent-assisted workflows — strongly recommended for all users)*:
  - **Install ego browser (`ego lite`)**: Download and install from [https://lite.ego.app/](https://lite.ego.app/), then complete the first-run onboarding (you can import your existing Chrome/Google session during onboarding; onboarding also registers `ego-browser` on your `PATH`).
  - **Install the `ego-browser` skill**: Enable/install the `ego-browser` skill in your AI Agent / IDE (Antigravity, Claude Code, Cursor, etc.).
  - **Why this matters**: `gvids-cli`'s `ego` backend (`gvids auth use-ego`) reuses your signed-in Google session inside `ego lite` for `page.fetch()` and native downloads **without exporting cookies to disk**, and pairing it with the `ego-browser` skill lets AI Agents collaborate smoothly in your logged-in Google Vids browser session.
  - **Verify ego browser is ready**:
    ```bash
    command -v ego-browser
    ego-browser skill
    ```
  > Note: If you prefer not to use `ego-browser`, the `http` backend (`gvids auth login`, which saves cookies via a persistent Chrome profile) also remains supported.

### Install `gvids-cli`

```bash
git clone https://github.com/Eleven1111/gvids-cli.git
cd gvids-cli
uv sync --extra dev
uv tool install -e .      # installs `gvids` and `gvids-mcp`
gvids --version
```

## Quick Start

```bash
# 1. Bind a Google account that is already signed in to ego-browser
gvids auth use-ego --email you@gmail.com      # or set GVIDS_TARGET_EMAIL
gvids auth status

# 2. Browse and export
gvids list
gvids info <DOC_ID>
gvids export <DOC_ID> --format mp4 --out ./out.mp4

# 3. AI avatar narration (takes ~3-4 minutes)
DOC_ID=$(gvids --json create | python3 -c "import sys,json;print(json.load(sys.stdin)['id'])")
gvids generate avatar "$DOC_ID" --script "Your English narration script."
gvids export "$DOC_ID" --format mp4 --out ./avatar.mp4
```

Safe rehearsal flags for every `generate` command: `--dry-run` (validate only, no browser, no quota) and `--no-spend` (block any quota-consuming action, exit code `6`).

## MCP Server (`mcp>=2.0.0`)

```json
{
  "mcpServers": {
    "gvids": { "command": "gvids", "args": ["mcp", "run"], "timeoutSeconds": 600 }
  }
}
```

Use `["mcp", "run", "--no-spend"]` (or `GVIDS_MCP_NO_SPEND=1`) to hide the 5 generation tools so an agent can only read and export.

Exposed MCP tools (14 total):
- Read / project / export tools (9, always available): `gvids_auth_status`, `gvids_list_profiles`, `gvids_list`, `gvids_create`, `gvids_info`, `gvids_quota`, `gvids_transcript`, `gvids_presets`, `gvids_export`
- Quota-spending generation tools (5, removed under `--no-spend`): `gvids_generate_video`, `gvids_generate_avatar`, `gvids_generate_voiceover`, `gvids_docs_to_video`, `gvids_slides_to_video`

## Output Contract & Multi-Profile

- **Multi-profile isolation**: Every command supports `--profile <name>` (or `GVIDS_PROFILE`), storing profile metadata under `~/.config/gvids-cli/profiles/<name>.json` with `0700` private directories (overridable via `GVIDS_CONFIG_DIR`).
- **Typed exit codes & JSON output**: Pass `--json` before a subcommand for structured JSON; MCP responses return `{"ok": true, "profile": ..., ...}` or `{"ok": false, "profile": ..., "error": ..., "error_type": ...}` with `isError: true` on failure. CLI exit codes: `1` general error, `2` auth error, `3` permission denied (403), `4` API/RPC error, `5` export error, `6` blocked by `--no-spend`.

## Design Philosophy

- **Zero-cookie-export by default, pure HTTP when needed**: The `ego` backend reuses an already signed-in `ego-browser` session without exporting cookies to disk; the `http` backend runs pure `httpx` + `SAPISIDHASH` for headless read/export/quota calls.
- **Spend-safe by construction**: Every quota-consuming command supports `--dry-run` and `--no-spend` (exit code `6`), and `mcp run --no-spend` physically removes all 5 generation tools from the MCP tool surface.
- **Agent-friendly contracts**: Uniform `--json` output, typed exit codes, stdout-isolated stdio MCP transport, and automatic `isError=True` flagging on structured failures.

## Directory Tree

```text
gvids-cli/
├── LICENSE
├── README.md
├── README.zh-CN.md
├── pyproject.toml
├── src/gvids_cli/
│   ├── cli.py              # Click CLI entry point (auth, projects, export, generate, mcp)
│   ├── client.py           # Pure-HTTP httpx client + HTML bootstrap & export polling
│   ├── config.py           # Profile paths, endpoints, and env var resolution
│   ├── dispatch_ops.py     # Unified operation router across `ego` and `http` backends
│   ├── ego_transport.py    # `ego-browser` session reuse (page.fetch & native downloads)
│   ├── errors.py           # Typed error hierarchy & exit codes (1-6)
│   ├── mcp_server.py       # MCPServer stdio host (14 tools) + `--no-spend` policy
│   ├── ops_genai.py        # AI Avatar / Video / Voiceover / Docs & Slides workflows
│   ├── ops_read.py         # List, info, transcript, presets, and quota operations
│   ├── sapisidhash.py      # Google SAPISIDHASH request signing
│   └── session.py          # Persistent Chrome login & multi-profile session storage
└── tests/                  # 14 unit, export, and MCP guard tests (pytest)
```

## Known Limits

- **AI Avatar does not support Chinese scripts yet** — Google answers "This language isn't supported yet". Use English, Japanese, etc.
- Avatar generation must keep the editor tab open until it shows **Saved to Drive**; the CLI waits for this automatically.
- You cannot upload an arbitrary photo as an avatar. Use a preset, "Design a custom avatar", or "Personal avatar" in Google Vids.
- With the `ego` backend, `gvids list` returns titles and dates only (`id` is `null`).
- `quota` is only implemented for the `http` backend.

## Development

```bash
uv run pytest -v
```

## Acknowledgements

- Special thanks to [`ffroliva/gflow-cli`](https://github.com/ffroliva/gflow-cli) for inspiring the CLI and MCP engineering discipline of this project — including spend-safety guards (`--dry-run` / `--no-spend`), multi-profile isolation, and agent-friendly structured contracts.

## License

See [LICENSE](./LICENSE) (MIT).
