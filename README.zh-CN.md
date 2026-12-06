# gvids-cli

[English](./README.md) | 简体中文

**Google Vids**（`docs.google.com/videos`）的命令行工具与 MCP 服务：在终端或 AI Agent 中列出项目、读取字幕、导出 MP4/GIF，并驱动 AI 数字人 / AI 视频 / AI 配音生成。

> 非官方项目。基于对 Google Vids 网页端的逆向实现，私有接口可能随时变化。

## 功能概览

| 类别 | 命令 |
|---|---|
| 账号 | `auth use-ego`、`auth login`、`auth status`、`auth profiles` |
| 项目 | `list`、`create`、`info <DOC_ID>` |
| 读取 | `transcript`、`presets`（53 个预设数字人、30 个 Gemini 音色）、`quota` |
| 导出 | `export <DOC_ID> --format mp4\|gif --out 文件`（云端渲染、轮询、下载） |
| AI 生成 | `generate avatar`、`generate video`、`generate voiceover`、`generate from-doc`、`generate from-slides` |
| MCP | `mcp run [--no-spend]`：共 14 个工具（9 个读取/导出 + 5 个带花费保护的生成工具） |

`<DOC_ID>` 支持纯 ID，也支持直接粘贴完整的 `docs.google.com/videos/d/...` 链接。在子命令前加 `--json` 可输出机器可读的 JSON。

## 两种后端

- **`ego`**：复用已在 `ego-browser` 中登录的 Google 账号（在该会话内执行 `page.fetch()` 与原生下载，**不会把 Cookie 导出到磁盘**）。
- **`http`**：纯 `httpx` + `SAPISIDHASH`，使用 `gvids auth login` 保存的 Cookie（持久化 Chrome profile）。

## 安装

### 前置依赖与推荐环境

- **Python 3.12+** 与 [`uv`](https://docs.astral.sh/uv/)
- **ego 浏览器（[`ego lite`](https://lite.ego.app/)）与 `ego-browser` skill** *（推荐的 `ego` 后端与 Agent 协作工作流的依赖项，强烈建议所有用户提前安装）*：
  - **安装 ego 浏览器（`ego lite`）**：前往 [https://lite.ego.app/](https://lite.ego.app/) 下载安装并完成首次引导（引导过程中可一键导入现有 Chrome/Google 登录态，同时会自动将 `ego-browser` 命令注册到 `PATH`）。
  - **安装 `ego-browser` skill**：在你的 AI Agent / IDE（Antigravity、Claude Code、Cursor 等）中安装并启用 `ego-browser` skill。
  - **为什么建议安装**：`gvids-cli` 的 `ego` 后端（`gvids auth use-ego`）直接复用 `ego lite` 中已登录的 Google 会话执行 `page.fetch()` 与原生下载，**无需把 Cookie 导出到磁盘**；配合 `ego-browser` skill，AI Agent 还能在你已登录的 Google Vids 浏览器会话中顺畅协作。
  - **验证 ego 浏览器已就绪**：
    ```bash
    command -v ego-browser
    ego-browser skill
    ```
  > 说明：如果不使用 `ego-browser`，也仍支持 `http` 后端（通过 `gvids auth login` 使用持久化 Chrome profile 保存 Cookie）。

### 安装 `gvids-cli`

```bash
git clone https://github.com/Eleven1111/gvids-cli.git
cd gvids-cli
uv sync --extra dev
uv tool install -e .      # 安装 `gvids` 与 `gvids-mcp`
gvids --version
```

## 快速开始

```bash
# 1. 绑定 ego-browser 中已登录的 Google 账号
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

所有 `generate` 命令均支持安全演练开关：`--dry-run`（仅校验参数，不启动浏览器、不消耗配额）与 `--no-spend`（阻断任何消耗配额的操作，退出码 `6`）。

## MCP 服务（`mcp>=2.0.0`）

```json
{
  "mcpServers": {
    "gvids": { "command": "gvids", "args": ["mcp", "run"], "timeoutSeconds": 600 }
  }
}
```

将参数改为 `["mcp", "run", "--no-spend"]`（或设置 `GVIDS_MCP_NO_SPEND=1`）即可隐藏 5 个生成工具，让 Agent 只能执行读取与导出操作。

共暴露 14 个 MCP 工具：
- 读取 / 项目 / 导出工具（9 个，始终可用）：`gvids_auth_status`、`gvids_list_profiles`、`gvids_list`、`gvids_create`、`gvids_info`、`gvids_quota`、`gvids_transcript`、`gvids_presets`、`gvids_export`
- 消耗配额的生成工具（5 个，开启 `--no-spend` 时隐藏）：`gvids_generate_video`、`gvids_generate_avatar`、`gvids_generate_voiceover`、`gvids_docs_to_video`、`gvids_slides_to_video`

## 输出契约与多 Profile

- **多 Profile 隔离**：所有命令均支持 `--profile <name>`（或环境变量 `GVIDS_PROFILE`），会话配置存储在 `~/.config/gvids-cli/profiles/<name>.json`（目录权限 `0700`，可通过 `GVIDS_CONFIG_DIR` 自定义根目录）。
- **分级退出码与 JSON 输出**：在子命令前加 `--json` 返回结构化结果；MCP 统一返回 `{"ok": true, "profile": ..., ...}` 或 `{"ok": false, "profile": ..., "error": ..., "error_type": ...}`（失败时自动置位 `isError: true`）。CLI 退出码：`1` 通用错误、`2` 认证错误、`3` 权限不足（403）、`4` API/RPC 错误、`5` 导出失败、`6` 被 `--no-spend` 拦截。

## 设计理念

- **默认不导出 Cookie，按需切纯 HTTP**：`ego` 后端直接复用已登录的 `ego-browser` 会话，不向磁盘落盘 Cookie；`http` 后端则以纯 `httpx` + `SAPISIDHASH` 完成无头读取、导出与配额查询。
- **架构级防误耗配额**：所有消耗配额的命令内置 `--dry-run` 与 `--no-spend`（退出码 `6`），`mcp run --no-spend` 会直接从工具列表移除全部 5 个生成工具。
- **面向 Agent 的稳定契约**：统一 `--json` 输出、分级退出码、stdout 隔离的 stdio MCP 传输层，以及结构化失败时自动标记 `isError=True`。

## 目录结构

```text
gvids-cli/
├── LICENSE
├── README.md
├── README.zh-CN.md
├── pyproject.toml
├── src/gvids_cli/
│   ├── cli.py              # Click CLI 入口（auth、项目、导出、生成、mcp）
│   ├── client.py           # 纯 HTTP httpx 客户端、HTML bootstrap 与导出轮询
│   ├── config.py           # Profile 路径、接口地址与环境变量解析
│   ├── dispatch_ops.py     # `ego` 与 `http` 双后端统一操作路由
│   ├── ego_transport.py    # `ego-browser` 会话复用（page.fetch 与原生下载）
│   ├── errors.py           # 分级异常体系与退出码（1–6）
│   ├── mcp_server.py       # MCPServer stdio 宿主（14 个工具）与 `--no-spend` 策略
│   ├── ops_genai.py        # AI 数字人 / 视频 / 配音 / Docs & Slides 转视频工作流
│   ├── ops_read.py         # 项目列表、详情、字幕、预设与配额读取
│   ├── sapisidhash.py      # Google SAPISIDHASH 请求签名
│   └── session.py          # 持久化 Chrome 登录与多 Profile 会话存储
└── tests/                  # 14 个单元测试、导出与 MCP 守卫测试（pytest）
```

## 已知限制

- **AI 数字人暂不支持中文脚本**：Google 会返回 “This language isn't supported yet”，请使用英文、日文等。
- 数字人生成期间必须保持编辑器标签页打开，直到显示 **Saved to Drive**；CLI 会自动等待完成。
- 不支持上传任意照片作为数字人形象，只能使用预设、“Design a custom avatar” 或 “Personal avatar”。
- `ego` 后端下 `gvids list` 仅返回标题与日期（`id` 为 `null`）。
- `quota` 目前仅在 `http` 后端实现。

## 开发

```bash
uv run pytest -v
```

## 致谢

- 特别感谢 [`ffroliva/gflow-cli`](https://github.com/ffroliva/gflow-cli) 项目为本项目提供的 CLI 与 MCP 工程思路——包括防误耗守卫（`--dry-run` / `--no-spend`）、多 Profile 隔离以及面向 Agent 的结构化契约设计。

## 开源协议

详见 [LICENSE](./LICENSE)（MIT）。
