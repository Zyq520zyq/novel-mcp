# novel-mcp

大纲驱动的小说续写 MCP Server：让 Claude Desktop、Cursor、Cline、Cherry Studio、Dify 等支持 MCP 的宿主读取小说项目、切换文风/人设、续写和审稿。

**重要设计：**

- 大纲是只读的「长期任务」；章节摘要、人物状态、时间线、未解线索和伏笔表组成「任务序列」。
- 只写 `drafts/` 里的草稿，不修改 `chapters/` 正式正文、`state.json` 或大纲。
- 数据工具不需要任何模型 Key。
- `generate_continuation` / `review_chapter` 是可选的 AI 工具：使用**每个使用者自己的** API Key，通过环境变量传入，不写进代码或仓库。
- 默认使用本地文件，不需要数据库；适合个人在本地运行。

> 这是一个 MCP Server，不是一个网页 UI。左侧看正文/改正文、右侧与 AI 对话的面板需要由宿主提供；本项目只提供可被宿主调用的工具和上下文。

## 1. 它能做什么

| 工具 | 作用 | 是否写文件 |
| --- | --- | --- |
| `list_projects` | 列出 `NOVEL_MCP_PROJECTS_DIR` 下的项目 | 否 |
| `get_project` | 查看项目路径、元数据、世界规则和章节列表 | 否 |
| `list_chapters` | 查看章节，以及草稿/正式正文是否存在 | 否 |
| `read_chapter` | 读取章节，`auto` 优先草稿，也支持 `draft` / `formal` | 否 |
| `save_draft` | 保存草稿到 `drafts/chNNN.md` | 是，只写草稿 |
| `get_writing_context` | 组装大纲、前文压缩、人物状态、伏笔、文风、人设、当前草稿，并返回一段可直接使用的 prompt | 否 |
| `list_styles` / `get_style` | 查看 20 种原创文风及每种 5 个示例片段 | 否 |
| `list_personas` / `get_persona` | 查看人设库 | 否 |
| `llm_status` | 检查是否已配置模型 Key、模型名和 Base URL（不返回 Key） | 否 |
| `generate_continuation` | 可选：调用你自己的模型续写；默认只返回文本 | 可选写草稿 |
| `review_chapter` | 可选：调用你自己的模型审稿 | 否 |

### 写作上下文如何组织

`get_writing_context` 会读取并组合以下内容：

1. **长期任务**：`outline.yaml` 中当前章节的目标、beats、必须包含/禁止出现、涉及人物；
2. **前文压缩**：`state.json` 里最近几章的摘要、关键事件和伏笔更新；
3. **人物状态**：每个人物的当前状态、知道什么、不知道什么；
4. **伏笔与线索**：未回收伏笔、到期/过期标记、未解线索、事实清单；
5. **文风与人设**：内置文风库和可选人设卡；
6. **前文结尾**：上一章的最后一段（优先使用上一章草稿）；
7. **当前草稿**：当前章节正在写的内容；
8. **任务序列**：`state.json` 中的 `next_actions`。

## 2. 项目目录格式

```text
你的小说目录/
  my_novel/
    outline.yaml            # 结构化大纲（只读）
    state.json              # 人物、伏笔、摘要等状态
    chapters/ch001.md       # 正式章节（本服务只读）
    drafts/ch001.md         # 草稿（save_draft 写这里）
    summaries/ch001.json    # 章节摘要
```

`NOVEL_MCP_PROJECTS_DIR` 可以指向：

- 一个包含多个小说项目的目录，例如 `C:/my-novels`，里面直接放 `my_novel/`、`other-novel/`；
- 或者直接指向某个项目目录，例如 `C:/my-novels/my_novel`。

若同时发现多个项目，调用工具时需要传 `project` 参数（项目文件夹名）。

仓库自带一个可直接体验的项目：`examples/my_novel`。

## 3. 安装

要求 Python 3.11 或更高版本。

### Windows PowerShell

```powershell
git clone https://github.com/Zyq520zyq/novel-mcp.git
cd novel-mcp

python -m venv .venv
.\.venv\Scripts\Activate.ps1

python -m pip install -U pip
python -m pip install -e .
```

如果 PowerShell 禁止运行 `Activate.ps1`，不激活也能安装和运行：

```powershell
.\.venv\Scripts\python.exe -m pip install -e .
```

### macOS / Linux

```bash
git clone https://github.com/Zyq520zyq/novel-mcp.git
cd novel-mcp

python3 -m venv .venv
source .venv/bin/activate

python -m pip install -U pip
python -m pip install -e .
```

安装完成后，`python -m novel_mcp` 或 `novel-mcp` 都可以启动 stdio 服务。

## 4. 配置 MCP 客户端

下面的 `mcpServers` 配置块既可以直接放进支持 MCP 的客户端（如 Claude Desktop 的配置文件、Cursor 的 MCP 设置等），也方便魔搭按仓库创建的流程识别。

```json
{
  "mcpServers": {
    "novel-mcp": {
      "command": "python",
      "args": ["-m", "novel_mcp"],
      "env": {
        "NOVEL_MCP_PROJECTS_DIR": "C:/path/to/your/novels",
        "NOVEL_MCP_LLM_API_KEY": "YOUR_API_KEY_HERE",
        "NOVEL_MCP_LLM_BASE_URL": "https://api.deepseek.com",
        "NOVEL_MCP_LLM_MODEL": "deepseek-chat"
      }
    }
  }
}
```

说明：

- `command` 要填**能启动你安装的 Python 的路径**。如果客户端找不到 `python`（尤其是虚拟环境），改成绝对路径，例如：
  `C:/path/to/novel-mcp/.venv/Scripts/python.exe`（Windows）或
  `/path/to/novel-mcp/.venv/bin/python`（macOS/Linux）。
- `NOVEL_MCP_PROJECTS_DIR` 改成你的小说目录，或仓库里的 `examples` 目录做体验。
- 不需要 AI 工具时，把 `NOVEL_MCP_LLM_API_KEY`、`NOVEL_MCP_LLM_BASE_URL`、`NOVEL_MCP_LLM_MODEL` 三行删掉即可；项目、章节、文风、人设、上下文工具仍然可用。
- **不要把真实的 API Key 提交到仓库。** 仓库里的 `.gitignore` 已忽略 `.env` 和本地配置文件；示例配置只包含占位符。

### 模型服务示例

| 服务 | `NOVEL_MCP_LLM_BASE_URL` | `NOVEL_MCP_LLM_MODEL` |
| --- | --- | --- |
| DeepSeek | `https://api.deepseek.com` | `deepseek-chat` |
| OpenAI | `https://api.openai.com/v1` | 例如 `gpt-4o-mini` |
| 其他 OpenAI-compatible 服务 | 服务商提供的 base URL，通常带 `/v1` | 服务商提供的模型名 |

如果没有设置 `NOVEL_MCP_LLM_*`，也会兼容常见的 `OPENAI_API_KEY` / `OPENAI_BASE_URL` / `OPENAI_MODEL`。调用 AI 工具产生的费用由使用者自己的模型账户承担。

## 5. 环境变量

| 变量 | 默认值 | 用途 |
| --- | --- | --- |
| `NOVEL_MCP_PROJECTS_DIR` | 当前工作目录 | 小说项目目录，或项目所在父目录 |
| `NOVEL_MCP_LLM_API_KEY` | 无 | **你自己的**模型 API Key；建议只在 MCP 客户端配置里设置 |
| `NOVEL_MCP_LLM_BASE_URL` | `https://api.openai.com/v1` | OpenAI-compatible API 地址 |
| `NOVEL_MCP_LLM_MODEL` | 无 | 模型名 |
| `NOVEL_MCP_LLM_TIMEOUT` | `120` | 模型请求超时，单位秒 |
| `NOVEL_MCP_TRANSPORT` | `stdio` | `stdio`、`sse` 或 `streamable-http` |
| `NOVEL_MCP_HOST` | `127.0.0.1` | HTTP 传输监听地址 |
| `NOVEL_MCP_PORT` | `8000` | HTTP 传输端口 |
| `NOVEL_MCP_PATH` | `/mcp` | Streamable HTTP 路径 |
| `NOVEL_MCP_STYLE_DATASET` | 内置数据 | 自定义文风目录或 `styles.jsonl` |
| `NOVEL_MCP_STYLE_SAMPLES` | 内置数据 | 自定义示例片段 JSONL |
| `NOVEL_MCP_PERSONA_DIR` | 内置数据 | 自定义人设 YAML 目录 |

## 6. 快速验证

不用接入任何客户端，先用仓库示例验证服务能跑：

```powershell
# Windows PowerShell
$env:NOVEL_MCP_PROJECTS_DIR = "C:\path\to\novel-mcp\examples"
$env:PYTHONPATH = "src"
python -m novel_mcp
```

stdout 是 MCP 协议通道；直接运行看到光标停在那里、没有提示符是正常的，按 `Ctrl+C` 退出。更推荐的做法是让 MCP 客户端用 `command` + `args` 启动它。

在 MCP 客户端中把它连上后，先调用：

```text
list_projects()
```

应该能看到 `my_novel`。然后可以尝试：

```text
get_writing_context(project="my_novel", chapter_id=1, style_id="suspense-cold-reasoning", persona_id="kong-yiji")
```

会返回文风、人设、前文章节摘要、人物状态、伏笔表、当前草稿、`prompt` 等结构。

只想知道模型是否配置好，可以调用：

```text
llm_status()
```

它只返回“是否已配置、缺哪个变量”，不会返回 Key 本身。

## 7. 测试

```powershell
cd novel-mcp
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```

测试覆盖：

- 20 种文风 / 100 个示例片段 / 4 张人设卡的加载；
- 项目发现、章节读取、草稿优先、正式正文不会被覆盖；
- 上下文中的上一章结尾优先使用草稿；
- 没有模型 Key 时的友好错误；
- 使用 `httpx.MockTransport` 的模拟模型调用与 Key 脱敏；
- 通过官方 MCP `Client` 的进程内调用和 stdio 启动调用。

## 8. 安全与限制

- 本服务默认面向本地个人使用，不内置认证；不要把 HTTP 模式直接暴露到公网。
- 只提供草稿写入，不包含正式章节定稿、自动更新 `state.json`、自动压缩摘要等功能。
- `generate_continuation` 默认只返回文本，确认后才用 `save_draft` 保存；传 `append_to_draft=true` 才会追加到草稿。
- 模型输出不保证符合大纲，`review_chapter` 是辅助检查，不替代人工校对。
- 模型调用会把当前上下文发送给你配置的模型提供方；请自行确认隐私和数据使用条款。
- 内置文风数据为 CC-BY-4.0，人设元数据为 CC0，来源与许可见 `src/novel_mcp/data/LICENSE.md`。

## 9. 魔搭（ModelScope）发布

代码仓库准备好后，按 [`MODELSCOPE_UPLOAD.md`](MODELSCOPE_UPLOAD.md) 操作：从 GitHub 仓库快速创建 MCP 服务、填写服务配置、提交审核。仓库里的 `README` 已包含标准的 `mcpServers` 配置块，方便魔搭识别。

## 10. 许可

- 代码：MIT，详见 [`LICENSE`](LICENSE)。
- 内置文风/示例数据：CC-BY-4.0；人设元数据：CC0；详见 [`src/novel_mcp/data/LICENSE.md`](src/novel_mcp/data/LICENSE.md)。
- `continuation.py` 的第三方许可声明见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)。
