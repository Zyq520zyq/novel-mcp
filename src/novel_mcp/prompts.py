"""Prompt assembly for the optional model tools.

The data tools never import a model.  When a host explicitly calls
``generate_continuation`` or ``review_chapter``, these helpers turn the
selected style, persona, chapter outline and compressed story state into
model messages.
"""

from __future__ import annotations

from typing import Any, Iterable


def _text(value: Any) -> str:
    return str(value or "").strip()


def _bullets(items: Iterable[Any], *, limit: int | None = None) -> str:
    values = [_text(item) for item in items]
    values = [value for value in values if value]
    if limit is not None and len(values) > limit:
        lines = [f"- {value}" for value in values[:limit]]
        lines.append(f"- ……另有 {len(values) - limit} 项")
        return "\n".join(lines)
    return "\n".join(f"- {value}" for value in values) if values else "-（无）"


def _tail_clip(text: str, limit: int = 6000) -> str:
    text = text or ""
    if len(text) <= limit:
        return text
    return "……（前面部分已省略）……\n" + text[-limit:]


def _render_style(style: dict[str, Any] | None) -> str:
    if not style:
        return "未指定文风。"
    traits = style.get("traits") or {}
    trait_lines = "\n".join(
        f"- {key}：{_text(value)}" for key, value in traits.items()
    )
    parts = [
        f"名称：{_text(style.get('name'))}（id: {_text(style.get('id'))}）",
        f"类型：{_text(style.get('genre'))}",
        f"说明：{_text(style.get('description'))}",
        "写作要求：" + (_text(style.get("prompt_fragment")) or "（未提供）"),
    ]
    if trait_lines:
        parts.append("风格特征：\n" + trait_lines)
    return "\n".join(parts)


def _render_style_samples(samples: list[dict[str, Any]]) -> str:
    if not samples:
        return "（没有加载到示例片段）"
    chunks = []
    for sample in samples[:2]:
        text = _text(sample.get("text"))
        if text:
            chunks.append(f"- {text}")
    return "\n".join(chunks) if chunks else "（没有加载到示例片段）"


def _render_persona(persona: dict[str, Any] | None) -> str:
    if not persona:
        return "未选择人设；只使用文风、章节大纲和前文状态。"
    lines = [
        f"名称：{_text(persona.get('name'))}（id: {_text(persona.get('id'))}）",
        f"身份：{_text(persona.get('role'))}",
        f"简介：{_text(persona.get('summary'))}",
    ]
    if persona.get("voice"):
        lines.append(f"语言与口吻：{_text(persona.get('voice'))}")
    for key, label in (("goals", "目标"), ("fears", "恐惧")):
        value = persona.get(key) or []
        if isinstance(value, list) and value:
            lines.append(f"{label}：{ '；'.join(_text(item) for item in value) }")
    prompt_fragment = _text(persona.get("prompt_fragment"))
    if prompt_fragment:
        lines.append("表演要求：" + prompt_fragment)
    return "\n".join(lines)


def _render_chapter(chapter: dict[str, Any]) -> str:
    lines = [
        f"章节：第{chapter.get('id')}章 · {_text(chapter.get('title'))}",
        f"本章目标：{_text(chapter.get('goal'))}",
        f"目标字数：{chapter.get('word_target', '未设置')}",
    ]
    for key, label in (
        ("beats", "大纲节点"),
        ("must_include", "必须包含"),
        ("must_not", "禁止出现"),
        ("plant", "本章埋设伏笔"),
        ("payoff", "本章回收伏笔"),
        ("characters", "本章涉及人物"),
    ):
        value = chapter.get(key) or []
        if isinstance(value, list) and value:
            lines.append(f"{label}：\n" + _bullets(value))
    return "\n".join(lines)


def _render_recent_summaries(summaries: list[dict[str, Any]]) -> str:
    if not summaries:
        return "（没有前文压缩摘要；以 state.json、人物状态和上一章结尾为准。）"
    chunks: list[str] = []
    for item in summaries:
        chapter = item.get("chapter")
        summary = _text(item.get("summary"))[:800]
        events = item.get("events") or []
        block = [f"第{chapter}章摘要：{summary or '（空）'}"]
        if events:
            block.append("关键事件：\n" + _bullets(events, limit=8))
        updates = item.get("foreshadowing_updates") or []
        if updates:
            block.append(
                "伏笔更新：\n"
                + _bullets(
                    [
                        f"{_text(update.get('id'))} → {_text(update.get('status'))}："
                        f"{_text(update.get('evidence'))}"
                        for update in updates
                        if isinstance(update, dict)
                    ],
                    limit=8,
                )
            )
        chunks.append("\n".join(block))
    return "\n\n".join(chunks)


def _render_characters(characters: dict[str, Any]) -> str:
    if not characters:
        return "（state.json 里还没有人物状态）"
    chunks: list[str] = []
    for index, (name, info) in enumerate(characters.items()):
        if index >= 10:
            chunks.append(f"- ……另有 {len(characters) - 10} 位人物")
            break
        role = _text(info.get("role"))
        state = _text(info.get("state"))
        line = [f"- {name}" + (f"（{role}）" if role else "")]
        if state:
            line.append(f"当前状态：{state}")
        knows = info.get("knows") or []
        does_not_know = info.get("does_not_know") or []
        if knows:
            line.append("知道：" + "；".join(_text(item) for item in knows[:8]))
        if does_not_know:
            line.append("不知道：" + "；".join(_text(item) for item in does_not_know[:8]))
        chunks.append("\n".join(line))
    return "\n".join(chunks)


def _render_foreshadowing(items: list[dict[str, Any]]) -> str:
    if not items:
        return "（当前没有需要处理的未回收伏笔）"
    chunks: list[str] = []
    for item in items:
        tags = []
        if item.get("overdue"):
            tags.append("已过期")
        if item.get("due_soon"):
            tags.append("即将到期")
        suffix = ("（" + "、".join(tags) + "）") if tags else ""
        chunks.append(
            f"- {_text(item.get('id'))}【{_text(item.get('status'))}】{suffix} "
            f"埋设：{_text(item.get('setup'))}；"
            f"预计回收：第{_text(item.get('due_chapter'))}章；"
            f"回收内容：{_text(item.get('payoff'))}"
        )
    return "\n".join(chunks)


def _render_open_threads(threads: list[Any], facts: list[Any]) -> str:
    parts: list[str] = []
    if threads:
        parts.append("未解线索：\n" + _bullets(threads, limit=12))
    if facts:
        parts.append("最近事实：\n" + _bullets(facts, limit=12))
    return "\n".join(parts) if parts else "（没有额外线索或事实）"


def _render_next_chapters(chapters: list[dict[str, Any]]) -> str:
    if not chapters:
        return "（这是最后一章，或没有后续章节信息）"
    return "\n".join(
        f"- 第{_text(item.get('chapter'))}章《{_text(item.get('title'))}》："
        f"{_text(item.get('goal'))}"
        for item in chapters
    )


def render_writing_context(bundle: dict[str, Any]) -> str:
    """Render all context sections that a writer model should see."""
    context = bundle.get("context") or {}
    project = bundle.get("project") or {}
    chapter = bundle.get("chapter") or context.get("chapter") or {}
    current_text = _text(bundle.get("current_text"))
    body = _tail_clip(current_text) if current_text else "（当前草稿为空，请从本章开头写起）"

    sections = [
        "# 长期任务",
        "你在续写一部长篇小说。大纲是只读的长期任务；章节摘要、人物状态、"
        "时间线、未解线索和伏笔表构成当前任务序列。不要擅自改大纲，"
        "不要提前回收未到期的伏笔，不要让人物知道其不该知道的信息。",
        "",
        "# 项目",
        f"书名：《{_text(project.get('title'))}》；类型：{_text(project.get('genre'))}；"
        f"语言：{_text(project.get('language'))}",
        "",
        "# 文风",
        _render_style(bundle.get("style")),
        "",
        "# 文风示例片段",
        _render_style_samples(bundle.get("style_samples") or []),
        "",
        "# 人设",
        _render_persona(bundle.get("persona")),
        "",
        "# 本章任务",
        _render_chapter(chapter),
        "",
        "# 前文压缩摘要",
        _render_recent_summaries(context.get("recent_summaries") or []),
        "",
        "# 人物状态",
        _render_characters(context.get("characters") or {}),
        "",
        "# 伏笔表",
        _render_foreshadowing(context.get("foreshadowing") or []),
        "",
        _render_open_threads(
            context.get("open_threads") or [],
            context.get("facts") or [],
        ),
        "",
        "# 后续章节（不要提前写掉）",
        _render_next_chapters(context.get("next_chapters") or []),
        "",
        "# 上一章结尾",
        _text(context.get("previous_chapter_tail")) or "（没有上一章正文）",
        "",
        "# 当前章节草稿",
        body,
        "",
        "# 任务序列",
        _bullets(context.get("next_actions") or []),
    ]
    return "\n".join(sections).strip()


def build_context_prompt(bundle: dict[str, Any]) -> str:
    """Prompt returned by ``get_writing_context`` for a host model."""
    return (
        "下面是一章小说的写作上下文。请先理解长期任务和本章约束；"
        "在没有得到具体写作指令前，不要直接改写正文。\n\n"
        + render_writing_context(bundle)
    )


CONTINUATION_SYSTEM = (
    "你是中文长篇小说续写助手。必须遵守只读大纲、人物知情边界、伏笔状态和文风/人设设定。"
    "你只输出小说正文，不解释思路，不输出标题、列表或 Markdown 代码块，"
    "不要重复已有正文，也不要在回复中声称自己调用了什么工具。"
)


def build_continuation_messages(
    bundle: dict[str, Any],
    instruction: str = "",
) -> list[dict[str, str]]:
    instruction_text = _text(instruction) or (
        "请从当前章节草稿的末尾自然续写一段正文。"
        "保持视角一致，不提前收束整章，不重复已经写过的句子。"
    )
    user_prompt = (
        render_writing_context(bundle)
        + "\n\n# 本轮续写指令\n"
        + instruction_text
    )
    return [
        {"role": "system", "content": CONTINUATION_SYSTEM},
        {"role": "user", "content": user_prompt},
    ]


REVIEW_SYSTEM = (
    "你是一名严谨的中文小说编辑和连续性审稿人。你要依据只读大纲、"
    "前文压缩摘要、人物状态、伏笔表、文风和当前草稿做审稿。"
    "不要重写整章；不要编造上下文里没有的设定。"
)


def build_review_messages(
    bundle: dict[str, Any],
    focus: str = "",
) -> list[dict[str, str]]:
    focus_text = _text(focus) or (
        "重点检查：大纲吻合度、必须包含/禁止出现、人物知情边界、"
        "伏笔是否被提前回收、文风和人设是否一致。"
    )
    user_prompt = (
        render_writing_context(bundle)
        + "\n\n# 审稿任务\n"
        + "请审查上面的当前章节草稿，并输出：\n"
        + "1. 结论：通过 / 需要修改 / 高风险；\n"
        + "2. 必须修改的问题（列出原文位置或句子）；\n"
        + "3. 建议修改（按优先级排序，最多 8 条）；\n"
        + "4. 大纲、连续性、伏笔、人物、文风五个维度的简短判断。\n"
        + focus_text
    )
    return [
        {"role": "system", "content": REVIEW_SYSTEM},
        {"role": "user", "content": user_prompt},
    ]
