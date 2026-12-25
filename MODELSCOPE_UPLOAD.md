# 把 novel-mcp 上传到魔搭（ModelScope）MCP 广场

这份指引按魔搭 MCP 创建页面的字段编写。页面可能会更新；如果按钮文字有变化，按同一页面上的对应功能操作即可。

## 前提

- GitHub 仓库已公开，且根目录有 `README.md`：
  `https://github.com/Zyq520zyq/novel-mcp`
- 仓库的 `README.md` 里已经有标准 `mcpServers` 配置块（顶层字段必须是 `mcpServers`）。
- 你已登录魔搭账号。建议使用项目所有者账号（`zyq997` / `Zyq520zyq` 对应的账号）来创建，后续可以认领/管理该服务。

## 步骤

### 1. 打开创建页

打开：

```text
https://modelscope.cn/mcp/servers/create
```

也可以从 MCP 广场进入：`https://modelscope.cn/mcp` → 创建入口。

### 2. 选择创建方式

选择 **从Github仓库快速创建** 卡片。

填写 GitHub 地址：

```text
https://github.com/Zyq520zyq/novel-mcp
```

如果根目录 README 解析不到，可以填指定 README 的完整地址：

```text
https://github.com/Zyq520zyq/novel-mcp/blob/main/README.md
```

### 3. 等页面解析 README

解析成功后，页面会自动创建对应 MCP 服务页面，应能看到仓库信息、服务名称和配置。

如果出现下面这句：

```text
基础信息解析完成，未识别到服务配置。请在README文件中补充完善后再试或前往自定义创建补充。
```

说明 README 的配置块没被识别，按“常见问题”处理，或点“进入自定义创建”手动粘贴。

> 如果提示“基础信息解析失败，请确认Github仓库根目录下README.md文件存在且包含正确的服务配置信息”，先确认仓库是公开的、README 在根目录，然后点“进入自定义创建”。

### 4. 填写基础信息

| 字段 | 建议值 | 说明 |
| --- | --- | --- |
| 英文名称 | `novel-mcp` | 创建后不可更改；只能使用数字、字母、下划线、短横线、点，且以数字/字母开头 |
| 中文名称 | `小说续写 MCP` | 可改成“小说续写助手” |
| 托管类型 | **仅本地可用** | 本项目要读取你电脑上的小说目录，并使用你本地配置的模型 Key；不能放在魔搭的远程机器上直接访问你的本地文件 |
| 服务类型 | 选择最接近“写作 / 内容创作 / 文本工具”的选项；没有就选“其他” | 按页面实际选项选择 |
| GitHub 地址 | `https://github.com/Zyq520zyq/novel-mcp` | 如果上一步已自动填好则不用改 |

**不要把托管类型选成“可托管部署”**。那意味着魔搭要在它自己的机器上运行服务，而本服务要访问本地的 `NOVEL_MCP_PROJECTS_DIR`，并使用每个使用者自己的 API Key；本地运行才是这个版本的设计。

### 5. 检查服务配置

如果 README 已正确解析，服务配置里应出现类似内容（字段名以页面显示为准）：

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

注意：

- 保留 `mcpServers` 作为顶层字段；
- 如果是手动粘贴，不要加 JSON 注释，不要留尾逗号；
- 不要把你自己的真实 API Key 填进公开仓库或公开服务配置。示例里的 `YOUR_API_KEY_HERE` 必须保持为占位符，让每个使用者在自己的 MCP 客户端环境里填写；
- `NOVEL_MCP_PROJECTS_DIR` 也是使用者本地的路径，公开配置里保留占位示例即可。

如果页面没有识别到环境变量，可以在“环境变量配置”区域手动添加：

| 变量 | 示例值 |
| --- | --- |
| `NOVEL_MCP_PROJECTS_DIR` | `C:/path/to/your/novels` |
| `NOVEL_MCP_LLM_API_KEY` | `YOUR_API_KEY_HERE` |
| `NOVEL_MCP_LLM_BASE_URL` | `https://api.deepseek.com` |
| `NOVEL_MCP_LLM_MODEL` | `deepseek-chat` |

如果只想提供数据工具而不提供模型调用，也可以只保留 `NOVEL_MCP_PROJECTS_DIR`，不填 `NOVEL_MCP_LLM_*`。

### 6. 编辑服务介绍

点 **编辑服务介绍**，确认介绍里包含：

- 大纲驱动的小说续写 MCP；
- 可读取本地项目、章节、草稿，可保存草稿；
- 内置 20 种文风和 4 张人设卡；
- `generate_continuation` / `review_chapter` 使用使用者自己的 API Key；
- 不修改正式正文和 `state.json`；
- 本地优先，不会把本地项目自动上传到远端。

仓库里的 `README.md` 可以直接作为介绍内容。

### 7. 提交

点击 **继续提交**（页面若有“提交审核”，继续点它），然后等待魔搭审核/收录。

## 发布后验证

1. 在 MCP 广场搜索 `novel-mcp`（或你的中文名）。
2. 打开详情页，检查：
   - GitHub 地址正确；
   - 可见工具列表包含 `list_projects`、`read_chapter`、`save_draft`、`get_writing_context` 等；
   - 托管类型显示“仅本地可用”；
   - 没有出现真实 API Key。
3. 本地接入时，复制 README 中的 `mcpServers` 配置到自己的客户端，填入本机 Python 路径、项目目录和自己的 Key。
4. 只调用 `list_projects` 验证数据工具，再调用 `llm_status` 验证模型 Key 是否生效。

## 常见问题

**页面提示“基础信息解析失败”**

- GitHub 仓库必须是公开的；
- `README.md` 必须在仓库根目录；
- `README.md` 的 JSON 代码块中必须有一个顶层 `mcpServers` 对象；
- 确认没有把真实 Key 误提交到仓库。

**页面提示“基础信息解析完成，未识别到服务配置”**

这是 README 解析器没有识别到配置。先用 **进入自定义创建**，把上面的 `mcpServers` JSON 粘贴到“服务配置”区域。之后检查 README 是否保留了完整的 `json` 代码块。

**页面提示“该名称已被注册使用”**

换一个英文名，例如 `novel-mcp-zyq`，其他配置不变。

**在魔搭 Playground 里测试时报找不到小说项目**

这是正常的：本项目是本地优先的。魔搭远程机器上没有你的 `NOVEL_MCP_PROJECTS_DIR`。应当在自己的电脑上通过 MCP 客户端运行；魔搭上的条目用于发现、介绍和配置参考。

**担心 Key 泄露**

- 公开仓库中只有占位符；
- 真实 Key 只放在使用者本机的 MCP 客户端配置或环境变量里；
- 不要把 Key 填进公开的魔搭服务介绍、公开配置或截图；
- 如果误提交过 Key，立刻到模型服务商后台撤销并重新生成。
