"""Data layer for novel-mcp.

The MCP server reads a small set of predictable files from a local novel
project:

    <project>/outline.yaml
    <project>/state.json
    <project>/chapters/chNNN.md   (formal chapters, read-only here)
    <project>/drafts/chNNN.md     (the only chapter file this server writes)
    <project>/summaries/chNNN.json

Nothing in this module calls a model or performs network I/O.  Model calls
live in :mod:`novel_mcp.llm`.  This separation makes it possible for a host
agent to use the data tools with its own model, or for the optional
bring-your-own-key AI tools to call a model explicitly.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import yaml

from . import continuation as cont
from .continuation import SkillError

PACKAGE_DIR = Path(__file__).resolve().parent
DATA_DIR = PACKAGE_DIR / "data"

SOURCE_AUTO = "auto"
SOURCE_DRAFT = "draft"
SOURCE_FORMAL = "formal"
VALID_SOURCES = {SOURCE_AUTO, SOURCE_DRAFT, SOURCE_FORMAL}


# ---------------------------------------------------------------------------
# Environment and file helpers
# ---------------------------------------------------------------------------


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _first_existing(*paths: Path) -> Path | None:
    for path in paths:
        if path.is_file():
            return path
    return None


def projects_root() -> Path:
    """Directory containing novel projects.

    It may point at a directory of projects (the usual case) or at a single
    project directory.  Defaults to the current working directory.
    """
    raw = _env("NOVEL_MCP_PROJECTS_DIR")
    return Path(raw).expanduser().resolve() if raw else Path.cwd().resolve()


def style_dataset_path() -> Path:
    """Path to ``styles.jsonl``.

    ``NOVEL_MCP_STYLE_DATASET`` can point to a JSONL file, a dataset root with
    ``data/styles.jsonl``, or a directory containing ``styles.jsonl``.
    """
    raw = _env("NOVEL_MCP_STYLE_DATASET")
    if raw:
        candidate = Path(raw).expanduser().resolve()
        if candidate.is_file():
            return candidate
        found = _first_existing(
            candidate / "styles.jsonl",
            candidate / "data" / "styles.jsonl",
        )
        return found or (candidate / "styles.jsonl")
    return DATA_DIR / "styles.jsonl"


def style_samples_path() -> Path:
    """Path to style sample JSONL, following the style dataset directory."""
    raw = _env("NOVEL_MCP_STYLE_SAMPLES")
    if raw:
        return Path(raw).expanduser().resolve()
    dataset_raw = _env("NOVEL_MCP_STYLE_DATASET")
    if dataset_raw:
        candidate = Path(dataset_raw).expanduser().resolve()
        if candidate.is_dir():
            found = _first_existing(
                candidate / "samples.jsonl",
                candidate / "data" / "samples.jsonl",
            )
            if found:
                return found
            return candidate / "samples.jsonl"
        return candidate.parent / "samples.jsonl"
    return DATA_DIR / "samples.jsonl"


def personas_dir() -> Path:
    raw = _env("NOVEL_MCP_PERSONA_DIR")
    if raw:
        return Path(raw).expanduser().resolve()
    return DATA_DIR / "personas"


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise SkillError(f"找不到数据文件：{path}")
    items: list[dict[str, Any]] = []
    try:
        with path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, start=1):
                line = line.strip()
                if not line:
                    continue
                raw = json.loads(line)
                if not isinstance(raw, dict):
                    raise SkillError(f"{path.name} 第 {line_number} 行不是 JSON 对象")
                items.append(raw)
    except json.JSONDecodeError as exc:
        raise SkillError(f"JSONL 解析失败：{path}（{exc}）") from exc
    return items


# ---------------------------------------------------------------------------
# Style and persona libraries
# ---------------------------------------------------------------------------


def load_styles() -> list[dict[str, Any]]:
    styles = _read_jsonl(style_dataset_path())
    if not styles:
        raise SkillError("文风数据为空")
    return styles


def load_style_samples() -> list[dict[str, Any]]:
    path = style_samples_path()
    if not path.is_file():
        return []
    return _read_jsonl(path)


def style_samples_for(style_id: str) -> list[dict[str, Any]]:
    return [
        sample
        for sample in load_style_samples()
        if str(sample.get("style_id") or "") == style_id
    ]


def load_personas() -> list[dict[str, Any]]:
    directory = personas_dir()
    if not directory.is_dir():
        raise SkillError(f"找不到人设数据目录：{directory}")
    personas: list[dict[str, Any]] = []
    for path in sorted(directory.glob("*.yaml")):
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            raise SkillError(f"人设 YAML 解析失败：{path}（{exc}）") from exc
        if isinstance(raw, dict):
            raw = dict(raw)
            raw.setdefault("id", path.stem)
            personas.append(raw)
    if not personas:
        raise SkillError(f"人设目录为空：{directory}")
    return personas


def list_styles() -> list[dict[str, Any]]:
    return [
        {
            "id": str(style.get("id") or ""),
            "name": str(style.get("name") or ""),
            "genre": str(style.get("genre") or ""),
            "description": str(style.get("description") or ""),
            "tags": list(style.get("tags") or []),
            "prompt_fragment": str(style.get("prompt_fragment") or ""),
        }
        for style in load_styles()
    ]


def get_style(style_id: str, *, include_samples: bool = True) -> dict[str, Any]:
    styles = load_styles()
    style = next(
        (item for item in styles if str(item.get("id") or "") == style_id),
        None,
    )
    if style is None:
        raise SkillError(
            f"没有这个文风：{style_id}。可用文风："
            + "、".join(str(item.get("id") or "") for item in styles)
        )
    result = dict(style)
    if include_samples:
        result["samples"] = style_samples_for(str(style.get("id") or ""))
    return result


def list_personas() -> list[dict[str, Any]]:
    return [
        {
            "id": str(persona.get("id") or ""),
            "name": str(persona.get("name") or ""),
            "role": str(persona.get("role") or ""),
            "summary": str(persona.get("summary") or ""),
            "tags": list(persona.get("tags") or []),
            "status": str(persona.get("status") or ""),
        }
        for persona in load_personas()
    ]


def get_persona(persona_id: str) -> dict[str, Any]:
    personas = load_personas()
    persona = next(
        (item for item in personas if str(item.get("id") or "") == persona_id),
        None,
    )
    if persona is None:
        raise SkillError(
            f"没有这个人设：{persona_id}。可用人设："
            + "、".join(str(item.get("id") or "") for item in personas)
        )
    return dict(persona)


def _select_style(style_id: str | None, genre: str) -> dict[str, Any]:
    styles = load_styles()
    if style_id:
        style = next(
            (item for item in styles if str(item.get("id") or "") == style_id),
            None,
        )
        if style is None:
            raise SkillError(
                f"没有这个文风：{style_id}。可先用 list_styles 查看全部文风。"
            )
        return style
    for item in styles:
        if str(item.get("genre") or "") == genre:
            return item
    return styles[0]


def _select_persona(persona_id: str | None) -> dict[str, Any] | None:
    if not persona_id:
        return None
    return get_persona(persona_id)


# ---------------------------------------------------------------------------
# Project discovery and validation
# ---------------------------------------------------------------------------


def _is_project(path: Path) -> bool:
    return (path / "outline.yaml").is_file() and (path / "state.json").is_file()


def discover_projects() -> list[Path]:
    root = projects_root()
    if not root.exists():
        raise SkillError(f"项目根目录不存在：{root}")
    if _is_project(root):
        return [root]
    projects = sorted(
        (child for child in root.iterdir() if child.is_dir() and _is_project(child)),
        key=lambda item: item.name,
    )
    return projects


def resolve_project(project: str = "") -> Path:
    projects = discover_projects()
    if not projects:
        raise SkillError(
            f"在 {projects_root()} 下没有找到小说项目。"
            "项目需要包含 outline.yaml 和 state.json；"
            "请设置 NOVEL_MCP_PROJECTS_DIR 指向项目目录或其父目录。"
        )
    wanted = (project or "").strip()
    if wanted:
        for path in projects:
            if path.name == wanted:
                return path
        raise SkillError(
            f"没有找到项目：{wanted}。可用项目："
            + "、".join(path.name for path in projects)
        )
    if len(projects) == 1:
        return projects[0]
    raise SkillError(
        "检测到多个项目，请用 project 参数指定。可用项目："
        + "、".join(path.name for path in projects)
    )


def _load_project(project: str = "") -> tuple[Path, dict[str, Any], dict[str, Any]]:
    path = resolve_project(project)
    outline, state, _ = cont.load_project(path)
    return path, outline, state


def _project_info(
    path: Path,
    outline: dict[str, Any],
    state: dict[str, Any],
) -> dict[str, Any]:
    meta = outline.get("meta") or {}
    state_foreshadowing = state.get("foreshadowing") or []
    open_count = sum(
        1
        for item in state_foreshadowing
        if item.get("status") in cont.OPEN_FORESHADOWING
    )
    return {
        "id": path.name,
        "title": str(meta.get("title") or path.name),
        "genre": str(meta.get("genre") or ""),
        "language": str(meta.get("language") or ""),
        "chapter_count": len(outline.get("chapters") or []),
        "current_chapter": state.get("current_chapter"),
        "outline_version": meta.get("version"),
        "summaries": len(state.get("summaries") or {}),
        "characters": len(state.get("characters") or {}),
        "open_foreshadowing": open_count,
    }


def list_projects() -> dict[str, Any]:
    root = projects_root()
    projects: list[dict[str, Any]] = []
    for path in discover_projects():
        try:
            outline, state, _ = cont.load_project(path)
            info = _project_info(path, outline, state)
            info["status"] = "ok"
        except Exception as exc:  # a bad project should not hide the others
            info = {
                "id": path.name,
                "status": "error",
                "error": str(exc),
            }
        projects.append(info)
    return {
        "projects_dir": str(root),
        "projects": projects,
    }


def _chapter_rows(path: Path, outline: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for chapter in outline.get("chapters") or []:
        chapter_id = int(chapter["id"])
        draft = path / "drafts" / f"ch{chapter_id:03d}.md"
        formal = path / "chapters" / f"ch{chapter_id:03d}.md"
        active_text = ""
        active_source = "empty"
        if draft.is_file():
            active_text = draft.read_text(encoding="utf-8")
            active_source = "draft"
        elif formal.is_file():
            active_text = formal.read_text(encoding="utf-8")
            active_source = "formal"
        rows.append(
            {
                "id": chapter_id,
                "title": str(chapter.get("title") or ""),
                "goal": str(chapter.get("goal") or ""),
                "word_target": chapter.get("word_target"),
                "plant": list(chapter.get("plant") or []),
                "payoff": list(chapter.get("payoff") or []),
                "must_include": list(chapter.get("must_include") or []),
                "must_not": list(chapter.get("must_not") or []),
                "has_draft": draft.is_file(),
                "has_formal": formal.is_file(),
                "active_source": active_source,
                "active_chars": cont.word_stats(active_text)["non_whitespace_chars"],
            }
        )
    return rows


def get_project(project: str = "") -> dict[str, Any]:
    path, outline, state = _load_project(project)
    info = _project_info(path, outline, state)
    info["path"] = str(path)
    return {
        "project": info,
        "outline": {
            "meta": outline.get("meta") or {},
            "style": outline.get("style") or {},
            "world_rules": outline.get("world_rules") or [],
        },
        "chapters": _chapter_rows(path, outline),
    }


def list_chapters(project: str = "") -> dict[str, Any]:
    path, outline, state = _load_project(project)
    return {
        "project_id": path.name,
        "current_chapter": state.get("current_chapter"),
        "chapters": _chapter_rows(path, outline),
    }


# ---------------------------------------------------------------------------
# Chapter text and draft writes
# ---------------------------------------------------------------------------


def _chapter_file(path: Path, chapter_id: int, kind: str) -> Path:
    folder = "chapters" if kind == "formal" else "drafts"
    return path / folder / f"ch{chapter_id:03d}.md"


def load_chapter_text(
    project_dir: Path,
    chapter_id: int,
    source: str = SOURCE_AUTO,
) -> tuple[str, str, bool, str | None]:
    """Return ``(text, source_label, exists, relative_path)``.

    ``auto`` prefers drafts, matching the novel workbench's behaviour.  The
    formal chapter is never modified by this server.
    """
    if source not in VALID_SOURCES:
        raise SkillError(f"source 只能是 auto、draft 或 formal，当前是：{source}")

    if source in {SOURCE_AUTO, SOURCE_DRAFT}:
        draft = _chapter_file(project_dir, chapter_id, "draft")
        if draft.is_file():
            return (
                draft.read_text(encoding="utf-8"),
                "draft",
                True,
                f"drafts/ch{chapter_id:03d}.md",
            )
        if source == SOURCE_DRAFT:
            return "", "empty", False, None

    formal = _chapter_file(project_dir, chapter_id, "formal")
    if formal.is_file():
        return (
            formal.read_text(encoding="utf-8"),
            "formal",
            True,
            f"chapters/ch{chapter_id:03d}.md",
        )
    return "", "empty", False, None


def _chapter_or_current(
    outline: dict[str, Any],
    state: dict[str, Any],
    chapter_id: int | None,
) -> int:
    actual = chapter_id if chapter_id is not None else state.get("current_chapter", 1)
    try:
        actual_int = int(actual)
    except (TypeError, ValueError) as exc:
        raise SkillError(f"章节号无效：{actual}") from exc
    cont.chapter_by_id(outline, actual_int)  # validates the chapter exists
    return actual_int


def read_chapter(
    project: str = "",
    chapter_id: int | None = None,
    source: str = SOURCE_AUTO,
) -> dict[str, Any]:
    path, outline, state = _load_project(project)
    actual_id = _chapter_or_current(outline, state, chapter_id)
    chapter = cont.chapter_by_id(outline, actual_id)
    text, actual_source, exists, relative_path = load_chapter_text(
        path, actual_id, source
    )
    return {
        "project_id": path.name,
        "chapter_id": actual_id,
        "title": str(chapter.get("title") or ""),
        "requested_source": source,
        "source": actual_source,
        "exists": exists,
        "path": relative_path,
        "text": text,
        "word_stats": cont.word_stats(text),
    }


def save_draft(project: str, chapter_id: int, text: str) -> dict[str, Any]:
    path, outline, _ = _load_project(project)
    actual_id = _chapter_or_current(outline, {}, chapter_id)
    if not isinstance(text, str):
        raise SkillError("text 必须是字符串")
    draft = _chapter_file(path, actual_id, "draft")
    cont.atomic_write_text(draft, text)
    return {
        "project_id": path.name,
        "chapter_id": actual_id,
        "path": f"drafts/ch{actual_id:03d}.md",
        "saved": True,
        "word_stats": cont.word_stats(text),
        "note": "只保存草稿；chapters/ 下的正式正文和 state.json 未被修改。",
    }


def _load_previous_tail(
    project_dir: Path,
    chapter_id: int,
    max_chars: int = 800,
) -> tuple[str, str]:
    if chapter_id <= 1 or max_chars <= 0:
        return "", "empty"
    text, source, exists, _ = load_chapter_text(project_dir, chapter_id - 1)
    if not exists or not text:
        return "", "empty"
    return text[-max_chars:], source


# ---------------------------------------------------------------------------
# Assembled writing context
# ---------------------------------------------------------------------------


def build_writing_context(
    project: str = "",
    chapter_id: int | None = None,
    style_id: str = "",
    persona_id: str = "",
    include_style_samples: bool = True,
) -> dict[str, Any]:
    path, outline, state = _load_project(project)
    context = cont.build_context(path, chapter_id=chapter_id)
    actual_id = int(context["current_chapter"])
    chapter = context["chapter"]
    meta = outline.get("meta") or {}

    style = _select_style(style_id or None, str(meta.get("genre") or ""))
    persona = _select_persona(persona_id or None)
    samples = (
        style_samples_for(str(style.get("id") or ""))
        if include_style_samples
        else []
    )

    previous_tail, previous_source = _load_previous_tail(path, actual_id)
    current_text, current_source, _, _ = load_chapter_text(path, actual_id)
    context = dict(context)
    context["previous_chapter_tail"] = previous_tail
    context["previous_tail_source"] = previous_source
    stats = dict(context.get("context_stats") or {})
    stats["approx_chars"] = len(json.dumps(context, ensure_ascii=False))
    context["context_stats"] = stats

    return {
        "project": {
            "id": path.name,
            "title": str(meta.get("title") or path.name),
            "genre": str(meta.get("genre") or ""),
            "language": str(meta.get("language") or ""),
            "path": str(path),
        },
        "chapter_id": actual_id,
        "chapter": chapter,
        "style": style,
        "persona": persona,
        "style_samples": samples,
        "current_text": current_text,
        "current_text_source": current_source,
        "context": context,
    }
