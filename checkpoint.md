# gvids-cli Checkpoint

## State (v0.1.0)
- Dual transport: `backend="ego"` (reuses an already signed-in `ego-browser`, no cookie export) and `backend="http"` (httpx + SAPISIDHASH + HTML bootstrap).
- Commands: `auth use-ego|login|status|profiles`, `list`, `create`, `info`, `quota`, `transcript`, `presets`, `export` (mp4/gif), `generate video|avatar|voiceover|from-doc|from-slides`, `mcp run`.
- MCP: 14 tools (9 read/export + 5 spend-guarded GenAI tools hidden by `--no-spend`).
- Verified live: list, info, presets (53 actors / 30 voices), transcript, MP4 export, AI Avatar generate -> export.

## Known limits
- AI Avatar does not support Chinese scripts yet (Google returns "language isn't supported"); use English/Japanese/etc.
- Avatar generation takes ~3-4 min and the tab must stay open until the editor shows "Saved to Drive".
- `gvids list` under the `ego` backend returns titles/dates only (`id` is null).
- Custom avatars cannot be created from an arbitrary uploaded photo; use presets, "Design a custom avatar", or "Personal avatar".
- Set `GVIDS_TARGET_EMAIL` (or pass `--email`) to pick the Google account.
