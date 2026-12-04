# gvids-cli

CLI & MCP server for **Google Vids** (`docs.google.com/videos`).

## Architecture
- **Pure HTTP (`httpx` + `SAPISIDHASH` + HTML Bootstrap)** for zero-browser runtime operations:
  - `gvids auth status`, `gvids list`, `gvids create`, `gvids info`, `gvids quota`, `gvids transcript`, `gvids presets`, `gvids export` (`mp4` / `gif`)
- **Hybrid Persistent Chrome Profile Engine** (with `--dry-run` / `--no-spend` guards) for GenAI workflows:
  - `gvids generate video`, `gvids generate avatar`, `gvids generate voiceover`, `gvids generate from-doc`, `gvids generate from-slides`
- **MCP Server (`mcp>=2.0.0`)** with stdout JSON-RPC isolation and `--no-spend` tool filtering (`14` tools total: `9` read/export/project tools + `5` spend-guarded GenAI tools).

## Quick Start

```bash
uv tool install -e .
gvids auth login --email demo.user@gmail.com
gvids auth status
gvids list
gvids export <DOC_ID> --format mp4 --out ./out.mp4
```

## Disclaimer
Unofficial tool reverse-engineered from `docs.google.com/videos`. Private Google endpoints may change without notice.
