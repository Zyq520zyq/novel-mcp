"""MCP server registration for novel-mcp.

Run with stdio (the default) from an MCP client:

    python -m novel_mcp

or serve Streamable HTTP:

    NOVEL_MCP_TRANSPORT=streamable-http python -m novel_mcp
"""

from __future__ import annotations

from typing import Any, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import __version__, core, llm, prompts
from .continuation import SkillError

mcp = MCPServer(
    name="novel-mcp",
    title="Novel MCP",
    description="本地优先的大纲驱动小说创作 MCP：项目、文风、人设、草稿和上下文。",
    instructions=(
        "这是一个围绕结构化大纲续写长篇小说的本地 MCP 服务。"
        "先用 list_projects/get_project 找到项目，再按需调用 list_chapters、"
        "read_chapter、get_writing_context。大纲是长期任务；章节摘要、人物状态、"
        "时间线、未解线索和伏笔表是任务序列。"
        "save_draft 只写 drafts/chNNN.md，不修改正式正文或 state.json。"
        "generate_continuation 和 review_chapter 会调用使用者自己在环境变量中配置的模型，"
        "费用由使用者承担；未配置模型 Key 时，请使用数据工具和宿主自己的模型。"
    ),
    website_url="https://github.com/Zyq520zyq/novel-mcp",
    version=__version__,
    log_level="WARNING",
)


def _run(func: Any, *args: Any, **kwargs: Any) -> Any:
    """Run a data-layer function and surface friendly tool errors."""
    try:
        return func(*args, **kwargs)
    except (SkillError, ValueError, OSError) as exc:
        raise ToolError(str(exc)) from exc


async def _run_async(awaitable: Any) -> Any:
    """Await a model call, translating expected errors to ToolError."""
    try:
        return await awaitable
    except (SkillError, llm.LLMError, ValueError, OSError) as exc:
        raise ToolError(str(exc)) from exc


# ---------------------------------------------------------------------------
# Projects and chapters
# ---------------------------------------------------------------------------


@mcp.tool()
def list_projects() -> dict[str, Any]:
    """列出项目目录下的所有小说项目。

    项目必须包含 outline.yaml 和 state.json。返回项目根目录和项目摘要。
    """
    return _run(core.list_projects)


@mcp.tool()
def get_project(project: str = "") -> dict[str, Any]:
    """查看一个小说项目：项目目录、元数据、世界规则和章节列表。

    project 是项目文件夹名。若项目目录下只有一个项目可以省略。
    """
    return _run(core.get_project, project)


@mcp.tool()
def list_chapters(project: str = "") -> dict[str, Any]:
    """列出项目章节，以及每章是否有草稿、正式正文和当前生效来源。"""
    return _run(core.list_chapters, project)


@mcp.tool()
def read_chapter(
    project: str = "",
    chapter_id: int | None = None,
    source: Literal["auto", "draft", "formal"] = "auto",
) -> dict[str, Any]:
    """读取章节正文。

    source='auto' 时优先读取草稿，没有草稿则读取正式正文；
    也可以明确指定 'draft' 或 'formal'。不传 chapter_id 时使用当前章节。
    返回文本、来源、是否存在以及字数统计。
    """
    return _run(core.read_chapter, project, chapter_id, source)


@mcp.tool()
def save_draft(project: str, chapter_id: int, text: str) -> dict[str, Any]:
    """保存章节草稿到 drafts/chNNN.md。

    只写草稿；不修改 chapters/ 下的正式正文、state.json 或大纲。
    """
    return _run(core.save_draft, project, chapter_id, text)


@mcp.tool()
def get_writing_context(
    project: str = "",
    chapter_id: int | None = None,
    style_id: str = "",
    persona_id: str = "",
    include_style_samples: bool = True,
) -> dict[str, Any]:
    """组装续写上下文：大纲、前文压缩、人物状态、伏笔、文风、人设和当前草稿。

    同时返回一段可直接交给宿主模型的 prompt。只读，不会写文件。
    style_id 和 persona_id 为空时：文风按大纲 genre 自动选，且不强制人设。
    """
    bundle = _run(
        core.build_writing_context,
        project,
        chapter_id,
        style_id,
        persona_id,
        include_style_samples,
    )
    bundle["prompt"] = prompts.build_context_prompt(bundle)
    return bundle


# ---------------------------------------------------------------------------
# Style and persona libraries
# ---------------------------------------------------------------------------


@mcp.tool()
def list_styles() -> dict[str, Any]:
    """列出内置文风库（20 种原创文风，5 个原创片段/风格）。"""
    styles = _run(core.list_styles)
    return {
        "count": len(styles),
        "styles": styles,
        "license": "文风数据采用 CC-BY-4.0；原创样本不含公版作品原文。",
    }


@mcp.tool()
def get_style(style_id: str, include_samples: bool = True) -> dict[str, Any]:
    """查看一种文风的完整设定与示例片段。"""
    return _run(core.get_style, style_id, include_samples=include_samples)


@mcp.tool()
def list_personas() -> dict[str, Any]:
    """列出人设库。当前内置 4 张基于公版文学人物原创改写的人设卡。"""
    personas = _run(core.list_personas)
    return {
        "count": len(personas),
        "personas": personas,
        "license": "人设元数据 CC0；来源作品为公版作品。",
    }


@mcp.tool()
def get_persona(persona_id: str) -> dict[str, Any]:
    """查看一张人设卡的完整设定。"""
    return _run(core.get_persona, persona_id)


# ---------------------------------------------------------------------------
# Optional model tools (bring your own key)
# ---------------------------------------------------------------------------


@mcp.tool()
def llm_status() -> dict[str, Any]:
    """检查使用者是否已配置模型 Key、模型名和 Base URL（不返回 Key 本身）。"""
    return llm.llm_status()


@mcp.tool()
async def generate_continuation(
    project: str = "",
    chapter_id: int | None = None,
    style_id: str = "",
    persona_id: str = "",
    instruction: str = "",
    max_tokens: int = 1600,
    temperature: float = 0.7,
    append_to_draft: bool = False,
) -> dict[str, Any]:
    """使用使用者自己的 API Key 续写当前章节草稿。

    这是可选的 AI 工具：需要 NOVEL_MCP_LLM_API_KEY 和 NOVEL_MCP_LLM_MODEL。
    append_to_draft=False 时只返回文本；True 时把续写内容追加到草稿。
    无论哪种模式，都不会修改正式正文或 state.json。
    """
    bundle = _run(
        core.build_writing_context,
        project,
        chapter_id,
        style_id,
        persona_id,
        True,
    )
    messages = prompts.build_continuation_messages(bundle, instruction)
    result = await _run_async(
        llm.chat_completion(
            messages,
            max_tokens=max_tokens,
            temperature=temperature,
        )
    )
    generated = str(result.get("text") or "")

    output: dict[str, Any] = {
        "project_id": bundle["project"]["id"],
        "chapter_id": bundle["chapter_id"],
        "style": {
            "id": bundle["style"].get("id"),
            "name": bundle["style"].get("name"),
        },
        "persona": (
            {
                "id": bundle["persona"].get("id"),
                "name": bundle["persona"].get("name"),
            }
            if bundle.get("persona")
            else None
        ),
        "generated_text": generated,
        "model": result.get("model"),
        "finish_reason": result.get("finish_reason"),
        "usage": result.get("usage") or {},
        "saved": False,
        "current_text_source": bundle.get("current_text_source"),
    }

    if append_to_draft:
        existing = str(bundle.get("current_text") or "")
        addition = generated.strip()
        new_text = (existing.rstrip() + "\n\n" + addition).strip() if existing else addition
        saved = _run(
            core.save_draft,
            bundle["project"]["id"],
            bundle["chapter_id"],
            new_text,
        )
        output.update(
            {
                "saved": True,
                "draft_path": saved["path"],
                "word_stats": saved["word_stats"],
                "note": "续写已追加到草稿；正式正文和 state.json 未被修改。",
            }
        )
    else:
        output["note"] = "只返回续写文本，未保存；确认后可用 save_draft 写入草稿。"
    return output


@mcp.tool()
async def review_chapter(
    project: str = "",
    chapter_id: int | None = None,
    style_id: str = "",
    persona_id: str = "",
    focus: str = "",
    max_tokens: int = 2000,
    temperature: float = 0.2,
) -> dict[str, Any]:
    """使用使用者自己的 API Key 审稿当前章节草稿。

    检查大纲吻合度、必须包含/禁止出现、人物知情边界、伏笔和文风。
    这是可选的 AI 工具，需要使用者自行配置环境变量中的模型 Key。
    """
    bundle = _run(
        core.build_writing_context,
        project,
        chapter_id,
        style_id,
        persona_id,
        True,
    )
    if not str(bundle.get("current_text") or "").strip():
        raise ToolError(
            "当前章节没有草稿或正式正文，无法审稿。"
            "请先调用 read_chapter 确认，或用 save_draft 写入草稿。"
        )
    messages = prompts.build_review_messages(bundle, focus)
    result = await _run_async(
        llm.chat_completion(
            messages,
            max_tokens=max_tokens,
            temperature=temperature,
        )
    )
    return {
        "project_id": bundle["project"]["id"],
        "chapter_id": bundle["chapter_id"],
        "review": result.get("text"),
        "model": result.get("model"),
        "finish_reason": result.get("finish_reason"),
        "usage": result.get("usage") or {},
    }
