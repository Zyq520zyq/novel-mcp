# 示例项目

这里的 `my_novel` 是一个可直接读写的示例项目：

```text
my_novel/
  outline.yaml        # 结构化大纲
  state.json          # 人物状态、伏笔表、压缩摘要等
  drafts/ch001.md     # 示例草稿
```

把 `NOVEL_MCP_PROJECTS_DIR` 指向本目录（`examples`）或直接指向 `my_novel`：

```powershell
$env:NOVEL_MCP_PROJECTS_DIR = "C:\path\to\novel-mcp\examples"
```

然后就可以调用 `list_projects`，看到项目 `my_novel`。

要接入自己的小说，复制这个项目的结构，替换 `outline.yaml` 和 `state.json` 即可。
`state.json` 里的 `outline.sha256` 必须与 `outline.yaml` 的内容一致；可以使用
`novel-continuation` Skill 的初始化脚本重新生成，或直接把示例的 `state.json`
作为起点修改后重新计算哈希。
