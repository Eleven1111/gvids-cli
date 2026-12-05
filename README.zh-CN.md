# gvids-cli

[English](README.md) | **简体中文**

**Google Vids**（`docs.google.com/videos`）的命令行工具和 MCP 服务：在终端或 AI Agent 里列出项目、读取字幕、导出 MP4/GIF，并驱动 AI 数字人 / AI 视频 / AI 配音生成。

> 非官方项目。基于对 Google Vids 网页端的逆向，私有接口可能随时变化。

## 功能

| 类别 | 命令 |
|---|---|
| 账号 | `auth use-ego`、`auth login`、`auth status`、`auth profiles` |
| 项目 | `list`、`create`、`info <DOC_ID>` |
| 读取 | `transcript`、`presets`（53 个预设数字人、30 个 Gemini 音色）、`quota` |
| 导出 | `export <DOC_ID> --format mp4\|gif --out 文件`（云端渲染、轮询、下载） |
| AI 生成 | `generate avatar`、`generate video`、`generate voiceover`、`generate from-doc`、`generate from-slides` |
| MCP | `mcp run [--no-spend]`：共 14 个工具（9 个读取/导出 + 5 个带花费保护的生成工具） |

`<DOC_ID>` 可以传纯 ID，也可以直接粘贴完整的 `docs.google.com/videos/d/...` 链接。在子命令前加 `--json` 可输出机器可读的 JSON。

## 两种后端

- **`ego`**：复用已在 `ego-browser` 里登录的 Google 账号（在该会话内执行 `page.fetch()` 和原生下载，**不会把 Cookie 导出到磁盘**）。
- **`http`**：纯 `httpx` + `SAPISIDHASH`，使用 `gvids auth login` 保存的 Cookie（持久化 Chrome profile）。

## 安装

```bash
git clone https://github.com/Eleven1111/gvids-cli.git
cd gvids-cli
uv sync --extra dev
uv tool install -e .      # 安装 `gvids` 和 `gvids-mcp`
gvids --version
```

需要 Python ≥ 3.12。

## 快速开始

```bash
# 1. 绑定 ego-browser 里已登录的 Google 账号
gvids auth use-ego --email you@gmail.com      # 也可设置环境变量 GVIDS_TARGET_EMAIL
gvids auth status

# 2. 浏览与导出
gvids list
gvids info <DOC_ID>
gvids export <DOC_ID> --format mp4 --out ./out.mp4

# 3. AI 数字人口播（约 3–4 分钟）
DOC_ID=$(gvids --json create | python3 -c "import sys,json;print(json.load(sys.stdin)['id'])")
gvids generate avatar "$DOC_ID" --script "Your English narration script."
gvids export "$DOC_ID" --format mp4 --out ./avatar.mp4
```

所有 `generate` 命令都带安全演练开关：`--dry-run`（只校验参数，不开浏览器、不耗配额）和 `--no-spend`（阻断任何消耗配额的动作，退出码 6）。

## MCP 服务

```json
{
  "mcpServers": {
    "gvids": { "command": "gvids", "args": ["mcp", "run"], "timeoutSeconds": 600 }
  }
}
```

把参数改成 `["mcp", "run", "--no-spend"]`（或设置 `GVIDS_MCP_NO_SPEND=1`）即可隐藏 5 个生成工具，让 Agent 只能读取和导出。

## 已知限制

- **AI 数字人暂不支持中文脚本**：Google 会提示 “This language isn't supported yet”，请使用英文、日文等。
- 数字人生成期间必须保持编辑器标签页打开，直到显示 **Saved to Drive**；CLI 会自动等待。
- 不能上传任意照片当数字人形象，只能用预设、“Design a custom avatar” 或 “Personal avatar”。
- `ego` 后端下 `gvids list` 只返回标题和日期（`id` 为 `null`）。
- `quota` 目前只在 `http` 后端实现。

## 开发

```bash
uv run pytest -v
```

## 许可证

[MIT](LICENSE)
