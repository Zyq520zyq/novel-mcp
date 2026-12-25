"""Vendored from the MIT-licensed novel-continuation Skill (scripts/common.py).

It supplies outline loading, state validation, context assembly, and text statistics.
Keep upstream changes in sync when updating the context format.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

import yaml


SCHEMA_VERSION = 1
DEFAULT_WORD_TARGET = 2500
OPEN_FORESHADOWING = {"planned", "planted", "hinted"}
TERMINAL_FORESHADOWING = {"resolved", "dropped"}
ALLOWED_TRANSITIONS = {
    "planned": {"planted", "hinted", "dropped"},
    "planted": {"hinted", "resolved", "dropped"},
    "hinted": {"resolved", "dropped"},
    "resolved": set(),
    "dropped": set(),
}


class SkillError(Exception):
    """A user-facing validation or workflow error."""


def utc_now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def read_yaml(path: Path) -> Any:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise SkillError(f"找不到文件：{path}") from exc
    except yaml.YAMLError as exc:
        raise SkillError(f"YAML 解析失败：{path}\n{exc}") from exc


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise SkillError(f"找不到文件：{path}") from exc
    except json.JSONDecodeError as exc:
        raise SkillError(f"JSON 解析失败：{path}\n{exc}") from exc


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # A plain same-directory temp file inherits the directory ACL. tempfile's
    # mkstemp can create owner-only files, which is awkward in sandboxes.
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.{os.urandom(4).hex()}.tmp")
    try:
        with tmp_path.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise


def atomic_write_json(path: Path, data: Any) -> None:
    atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def as_str_list(value: Any, field: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise SkillError(f"{field} 必须是列表")
    out: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise SkillError(f"{field} 的元素必须是字符串")
        item = item.strip()
        if item:
            out.append(item)
    return out


def as_int(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise SkillError(f"{field} 必须是整数")
    return value


def load_outline(path: Path) -> dict[str, Any]:
    """Load and validate outline.yaml, returning a normalized structure."""
    raw = read_yaml(path)
    if not isinstance(raw, dict):
        raise SkillError("outline 顶层必须是映射（YAML object）")

    meta_raw = raw.get("meta") or {}
    if not isinstance(meta_raw, dict):
        raise SkillError("outline.meta 必须是映射")
    meta_title = str(meta_raw.get("title") or "").strip()
    if not meta_title:
        raise SkillError("outline.meta.title 不能为空")
    target_words = as_int(meta_raw.get("target_words_per_chapter", DEFAULT_WORD_TARGET), "meta.target_words_per_chapter")
    if target_words <= 0:
        raise SkillError("meta.target_words_per_chapter 必须大于 0")
    version = as_int(meta_raw.get("version", 1), "meta.version")
    if version <= 0:
        raise SkillError("meta.version 必须大于 0")

    raw_chars = raw.get("characters") or []
    if isinstance(raw_chars, dict):
        converted = []
        for name, info in raw_chars.items():
            if info is None:
                info = {}
            if not isinstance(info, dict):
                raise SkillError(f"characters[{name}] 必须是映射")
            converted.append({"name": name, **info})
        raw_chars = converted
    if not isinstance(raw_chars, list):
        raise SkillError("outline.characters 必须是列表或映射")
    characters: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    for idx, item in enumerate(raw_chars):
        if not isinstance(item, dict):
            raise SkillError(f"characters[{idx}] 必须是映射")
        name = str(item.get("name") or "").strip()
        if not name:
            raise SkillError(f"characters[{idx}].name 不能为空")
        if name in seen_names:
            raise SkillError(f"人物名称重复：{name}")
        seen_names.add(name)
        characters.append(
            {
                "name": name,
                "role": str(item.get("role") or "").strip(),
                "description": str(item.get("description") or "").strip(),
                "initial_state": str(item.get("initial_state") or "").strip(),
                "knows": as_str_list(item.get("knows"), f"characters[{name}].knows"),
                "does_not_know": as_str_list(item.get("does_not_know"), f"characters[{name}].does_not_know"),
                "first_appeared_chapter": as_int(item.get("first_appeared_chapter", 1), f"characters[{name}].first_appeared_chapter"),
            }
        )

    raw_fs = raw.get("foreshadowing") or []
    if not isinstance(raw_fs, list):
        raise SkillError("outline.foreshadowing 必须是列表")
    foreshadowing: list[dict[str, Any]] = []
    seen_fs: set[str] = set()
    for idx, item in enumerate(raw_fs):
        if not isinstance(item, dict):
            raise SkillError(f"foreshadowing[{idx}] 必须是映射")
        fid = str(item.get("id") or "").strip()
        if not fid:
            raise SkillError(f"foreshadowing[{idx}].id 不能为空")
        if fid in seen_fs:
            raise SkillError(f"伏笔 id 重复：{fid}")
        seen_fs.add(fid)
        setup = str(item.get("setup") or "").strip()
        if not setup:
            raise SkillError(f"foreshadowing[{fid}].setup 不能为空")
        plant_chapter = as_int(item.get("plant_chapter"), f"foreshadowing[{fid}].plant_chapter")
        due_chapter = as_int(item.get("due_chapter"), f"foreshadowing[{fid}].due_chapter")
        if plant_chapter <= 0 or due_chapter <= 0:
            raise SkillError(f"伏笔 {fid} 的章节号必须大于 0")
        if plant_chapter > due_chapter:
            raise SkillError(f"伏笔 {fid}：plant_chapter 不能晚于 due_chapter")
        related = as_str_list(item.get("related_characters"), f"foreshadowing[{fid}].related_characters")
        for name in related:
            if name not in seen_names:
                raise SkillError(f"伏笔 {fid} 引用了不存在的人物：{name}")
        foreshadowing.append(
            {
                "id": fid,
                "setup": setup,
                "payoff": str(item.get("payoff") or "").strip(),
                "plant_chapter": plant_chapter,
                "due_chapter": due_chapter,
                "importance": str(item.get("importance") or "normal").strip(),
                "related_characters": related,
            }
        )

    raw_volumes = raw.get("volumes") or []
    if not isinstance(raw_volumes, list) or not raw_volumes:
        raise SkillError("outline.volumes 不能为空")
    chapters: list[dict[str, Any]] = []
    for v_idx, volume in enumerate(raw_volumes):
        if not isinstance(volume, dict):
            raise SkillError(f"volumes[{v_idx}] 必须是映射")
        volume_id = str(volume.get("id") or f"V{v_idx + 1}").strip()
        volume_goal = str(volume.get("goal") or "").strip()
        raw_chapters = volume.get("chapters") or []
        if not isinstance(raw_chapters, list) or not raw_chapters:
            raise SkillError(f"volumes[{volume_id}] 的 chapters 不能为空")
        for c_idx, chapter in enumerate(raw_chapters):
            if not isinstance(chapter, dict):
                raise SkillError(f"volumes[{volume_id}].chapters[{c_idx}] 必须是映射")
            cid = as_int(chapter.get("id"), f"volumes[{volume_id}].chapters[{c_idx}].id")
            chapter_title = str(chapter.get("title") or f"第{cid}章").strip()
            goal = str(chapter.get("goal") or "").strip()
            if not goal:
                raise SkillError(f"第 {cid} 章缺少 goal")
            chapter_target = as_int(chapter.get("word_target", target_words), f"第 {cid} 章 word_target")
            if chapter_target <= 0:
                raise SkillError(f"第 {cid} 章 word_target 必须大于 0")
            chapters.append(
                {
                    "id": cid,
                    "title": chapter_title,
                    "goal": goal,
                    "beats": as_str_list(chapter.get("beats"), f"第 {cid} 章 beats"),
                    "must_include": as_str_list(chapter.get("must_include"), f"第 {cid} 章 must_include"),
                    "must_not": as_str_list(chapter.get("must_not"), f"第 {cid} 章 must_not"),
                    "plant": as_str_list(chapter.get("plant"), f"第 {cid} 章 plant"),
                    "payoff": as_str_list(chapter.get("payoff"), f"第 {cid} 章 payoff"),
                    "characters": as_str_list(chapter.get("characters"), f"第 {cid} 章 characters"),
                    "word_target": chapter_target,
                    "volume_id": volume_id,
                    "volume_goal": volume_goal,
                }
            )

    chapters.sort(key=lambda c: c["id"])
    ids = [c["id"] for c in chapters]
    if ids != list(range(1, len(ids) + 1)):
        raise SkillError("章节 id 必须从 1 开始连续递增，且不能重复")

    chapter_ids = set(ids)
    for character in characters:
        if not 1 <= character["first_appeared_chapter"] <= len(chapters):
            raise SkillError(
                f"人物 {character['name']} 的 first_appeared_chapter 必须在 1..{len(chapters)} 之间"
            )
    for chapter in chapters:
        for name in chapter["characters"]:
            if name not in seen_names:
                raise SkillError(f"第 {chapter['id']} 章引用了不存在的人物：{name}")
        for fid in chapter["plant"] + chapter["payoff"]:
            if fid not in seen_fs:
                raise SkillError(f"第 {chapter['id']} 章引用了未定义的伏笔：{fid}")
    for item in foreshadowing:
        if item["plant_chapter"] not in chapter_ids or item["due_chapter"] not in chapter_ids:
            raise SkillError(f"伏笔 {item['id']} 的 plant_chapter/due_chapter 超出章节范围")
        if item["plant_chapter"] > len(chapters) or item["due_chapter"] > len(chapters):
            raise SkillError(f"伏笔 {item['id']} 的章节号超出总章数")

    return {
        "meta": {
            "title": meta_title,
            "genre": str(meta_raw.get("genre") or "").strip(),
            "language": str(meta_raw.get("language") or "zh-CN").strip(),
            "pov": str(meta_raw.get("pov") or "").strip(),
            "tense": str(meta_raw.get("tense") or "").strip(),
            "target_words_per_chapter": target_words,
            "version": version,
        },
        "style": raw.get("style") or {},
        "world_rules": as_str_list(raw.get("world_rules"), "world_rules"),
        "characters": characters,
        "chapters": chapters,
        "foreshadowing": foreshadowing,
        "version": version,
    }


def make_initial_state(outline: dict[str, Any], outline_hash: str) -> dict[str, Any]:
    meta = outline["meta"]
    characters = {
        c["name"]: {
            "role": c["role"],
            "description": c["description"],
            "state": c["initial_state"],
            "knows": list(c["knows"]),
            "does_not_know": list(c["does_not_know"]),
            "first_appeared_chapter": c["first_appeared_chapter"],
        }
        for c in outline["characters"]
    }
    foreshadowing = [
        {
            "id": f["id"],
            "setup": f["setup"],
            "payoff": f["payoff"],
            "plant_chapter": f["plant_chapter"],
            "due_chapter": f["due_chapter"],
            "importance": f["importance"],
            "related_characters": list(f["related_characters"]),
            "status": "planned",
            "evidence": "",
            "updated_chapter": None,
            "resolved_chapter": None,
        }
        for f in outline["foreshadowing"]
    ]
    now = utc_now()
    return {
        "schema_version": SCHEMA_VERSION,
        "project": {
            "title": meta["title"],
            "genre": meta["genre"],
            "language": meta["language"],
            "pov": meta["pov"],
            "tense": meta["tense"],
            "target_words_per_chapter": meta["target_words_per_chapter"],
            "style": outline.get("style") or {},
            "world_rules": list(outline.get("world_rules") or []),
            "created_at": now,
            "updated_at": now,
        },
        "outline": {
            "path": "outline.yaml",
            "version": outline["version"],
            "sha256": outline_hash,
        },
        "current_chapter": 1,
        "chapters": {},
        "summaries": {},
        "arc_summary": "",
        "characters": characters,
        "timeline": [],
        "facts": [],
        "open_threads": [],
        "foreshadowing": foreshadowing,
    }


def chapter_by_id(outline: dict[str, Any], chapter_id: int) -> dict[str, Any]:
    for chapter in outline["chapters"]:
        if chapter["id"] == chapter_id:
            return chapter
    raise SkillError(f"大纲中没有第 {chapter_id} 章")


def verify_outline_matches(state: dict[str, Any], outline_path: Path) -> None:
    expected = (state.get("outline") or {}).get("sha256")
    actual = sha256_file(outline_path)
    if expected and expected != actual:
        raise SkillError(
            "outline.yaml 与项目初始化时的内容不一致。"
            "本版本不会自动迁移旧状态；请先确认大纲是否被修改。"
            "如果确实要改大纲，请先备份项目并和我确认迁移方案。"
        )


def load_project(project_dir: Path) -> tuple[dict[str, Any], dict[str, Any], Path]:
    outline_path = project_dir / "outline.yaml"
    state_path = project_dir / "state.json"
    outline = load_outline(outline_path)
    state = read_json(state_path)
    if not isinstance(state, dict):
        raise SkillError("state.json 顶层必须是对象")
    verify_outline_matches(state, outline_path)
    return outline, state, outline_path


def word_stats(text: str) -> dict[str, int]:
    chinese = len(re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff]", text))
    non_ws = len(re.sub(r"\s", "", text))
    paragraphs = len([p for p in re.split(r"\n\s*\n", text) if p.strip()])
    return {
        "chinese_chars": chinese,
        "non_whitespace_chars": non_ws,
        "total_chars": len(text),
        "paragraphs": paragraphs,
    }


def chapter_path(project_dir: Path, chapter_id: int) -> Path:
    return project_dir / "chapters" / f"ch{chapter_id:03d}.md"


def summary_path(project_dir: Path, chapter_id: int) -> Path:
    return project_dir / "summaries" / f"ch{chapter_id:03d}.json"


def previous_tail(project_dir: Path, chapter_id: int, max_chars: int = 800) -> str:
    if chapter_id <= 1:
        return ""
    path = chapter_path(project_dir, chapter_id - 1)
    if not path.exists():
        return ""
    text = path.read_text(encoding="utf-8")
    if max_chars <= 0:
        return ""
    return text[-max_chars:]


def select_foreshadowing(state: dict[str, Any], chapter: dict[str, Any], lookahead: int = 2) -> list[dict[str, Any]]:
    chapter_id = chapter["id"]
    refs = set(chapter.get("plant", [])) | set(chapter.get("payoff", []))
    selected: list[dict[str, Any]] = []
    for item in state.get("foreshadowing", []):
        if item.get("status") not in OPEN_FORESHADOWING:
            continue
        due = item.get("due_chapter", 0)
        if (
            item.get("id") in refs
            or item.get("plant_chapter") == chapter_id
            or due <= chapter_id + lookahead
            or item.get("importance") == "major"
        ):
            enriched = dict(item)
            enriched["overdue"] = due < chapter_id
            enriched["due_soon"] = chapter_id <= due <= chapter_id + lookahead
            selected.append(enriched)
    selected.sort(key=lambda x: (x.get("due_chapter", 0), x.get("id", "")))
    return selected


def build_context(
    project_dir: Path,
    chapter_id: int | None = None,
    recent: int = 3,
    tail_chars: int = 800,
    lookahead: int = 2,
) -> dict[str, Any]:
    outline, state, _ = load_project(project_dir)
    total = len(outline["chapters"])
    if chapter_id is None:
        chapter_id = state.get("current_chapter", 1)
    if chapter_id == total + 1:
        raise SkillError("全部章节已经写完；没有下一章上下文。")
    if chapter_id < 1 or chapter_id > total:
        raise SkillError(f"章节号超出范围：{chapter_id}（共 {total} 章）")
    chapter = chapter_by_id(outline, chapter_id)
    state_path = project_dir / "state.json"
    if not state_path.exists():
        raise SkillError(f"找不到项目状态：{state_path}")

    recent_summaries: list[dict[str, Any]] = []
    start = max(1, chapter_id - recent)
    for cid in range(start, chapter_id):
        raw = state.get("summaries", {}).get(str(cid))
        if not raw:
            continue
        recent_summaries.append(
            {
                "chapter": cid,
                "summary": raw.get("summary", ""),
                "events": raw.get("events", []),
                "foreshadowing_updates": raw.get("foreshadowing_updates", []),
                "threads_add": raw.get("threads_add", []),
                "threads_resolve": raw.get("threads_resolve", []),
            }
        )

    next_chapters = []
    for cid in range(chapter_id + 1, min(total, chapter_id + lookahead) + 1):
        nxt = chapter_by_id(outline, cid)
        next_chapters.append(
            {
                "chapter": cid,
                "title": nxt["title"],
                "goal": nxt["goal"],
                "plant": nxt["plant"],
                "payoff": nxt["payoff"],
            }
        )

    characters = {
        name: {
            "role": info.get("role", ""),
            "state": info.get("state", ""),
            "knows": info.get("knows", []),
            "does_not_know": info.get("does_not_know", []),
        }
        for name, info in state.get("characters", {}).items()
    }

    context = {
        "project": state.get("project", {}),
        "outline_version": (state.get("outline") or {}).get("version"),
        "current_chapter": chapter_id,
        "chapter": chapter,
        "next_chapters": next_chapters,
        "recent_summaries": recent_summaries,
        "arc_summary": state.get("arc_summary", ""),
        "characters": characters,
        "foreshadowing": select_foreshadowing(state, chapter, lookahead=lookahead),
        "open_threads": state.get("open_threads", []),
        "facts": state.get("facts", [])[-20:],
        "previous_chapter_tail": previous_tail(project_dir, chapter_id, tail_chars),
        "next_actions": [
            "根据 chapter.beats 和本章约束生成章节计划",
            "写正文；不得违反 must_not，重大新增设定需先改大纲",
            "审稿：大纲吻合、连续性、伏笔、文风",
            "生成 chapter_summary JSON 并运行 save_chapter.py",
        ],
    }
    context["context_stats"] = {
        "recent_summaries": len(recent_summaries),
        "characters": len(characters),
        "foreshadowing": len(context["foreshadowing"]),
        "facts": len(context["facts"]),
        "approx_chars": len(json.dumps(context, ensure_ascii=False)),
    }
    return context


def validate_summary(summary: Any, chapter_id: int, outline: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(summary, dict):
        raise SkillError("章节摘要 JSON 顶层必须是对象")
    if summary.get("chapter") != chapter_id:
        raise SkillError(f"摘要中的 chapter={summary.get('chapter')!r}，但保存的是第 {chapter_id} 章")
    text = summary.get("summary")
    if not isinstance(text, str) or not text.strip():
        raise SkillError("summary 不能为空")
    if "events" not in summary:
        raise SkillError("摘要缺少 events 字段")
    if "foreshadowing_updates" not in summary:
        raise SkillError("摘要缺少 foreshadowing_updates 字段（没有更新也要写 []）")
    events = as_str_list(summary.get("events"), "events")

    fs_by_id = {item["id"]: item for item in state.get("foreshadowing", [])}
    raw_updates = summary.get("foreshadowing_updates")
    if not isinstance(raw_updates, list):
        raise SkillError("foreshadowing_updates 必须是列表")
    updates: list[dict[str, Any]] = []
    for idx, raw in enumerate(raw_updates):
        if not isinstance(raw, dict):
            raise SkillError(f"foreshadowing_updates[{idx}] 必须是对象")
        fid = str(raw.get("id") or "").strip()
        if fid not in fs_by_id:
            raise SkillError(f"未知伏笔 id：{fid}")
        status = str(raw.get("status") or "").strip()
        if status not in {"planted", "hinted", "resolved", "dropped"}:
            raise SkillError(f"伏笔 {fid} 的 status 必须是 planted/hinted/resolved/dropped")
        current = fs_by_id[fid].get("status", "planned")
        if status != current and status not in ALLOWED_TRANSITIONS.get(current, set()):
            allowed = sorted(ALLOWED_TRANSITIONS.get(current, set()))
            raise SkillError(f"伏笔 {fid} 不能从 {current} 变成 {status}；允许：{allowed}")
        evidence = str(raw.get("evidence") or "").strip()
        if status in {"planted", "hinted", "resolved"} and not evidence:
            raise SkillError(f"伏笔 {fid} 更新为 {status} 时必须提供 evidence（原文摘录）")
        updates.append(
            {
                "id": fid,
                "status": status,
                "evidence": evidence[:1000],
                "note": str(raw.get("note") or "").strip()[:500],
            }
        )
    update_by_id = {item["id"]: item for item in updates}
    chapter = chapter_by_id(outline, chapter_id)
    for fid in chapter.get("plant", []):
        item = update_by_id.get(fid)
        if not item or item["status"] not in {"planted", "hinted", "resolved"}:
            raise SkillError(f"本章大纲要求埋设伏笔 {fid}，摘要必须包含 planted/hinted/resolved 更新")
    for fid in chapter.get("payoff", []):
        item = update_by_id.get(fid)
        if not item or item["status"] != "resolved":
            raise SkillError(f"本章大纲要求回收伏笔 {fid}，摘要必须包含 resolved 更新")

    raw_character_updates = summary.get("character_updates") or []
    if not isinstance(raw_character_updates, list):
        raise SkillError("character_updates 必须是列表")
    character_updates: list[dict[str, Any]] = []
    for idx, raw in enumerate(raw_character_updates):
        if not isinstance(raw, dict):
            raise SkillError(f"character_updates[{idx}] 必须是对象")
        name = str(raw.get("name") or "").strip()
        if not name:
            raise SkillError(f"character_updates[{idx}].name 不能为空")
        item: dict[str, Any] = {"name": name}
        if "state" in raw:
            item["state"] = str(raw.get("state") or "").strip()
        for key in ("knows_add", "knows_remove", "does_not_know_add", "does_not_know_remove"):
            if key in raw:
                item[key] = as_str_list(raw.get(key), f"character_updates[{name}].{key}")
        character_updates.append(item)

    raw_new_characters = summary.get("new_characters") or []
    if not isinstance(raw_new_characters, list):
        raise SkillError("new_characters 必须是列表")
    new_characters: list[dict[str, Any]] = []
    existing_names = set(state.get("characters", {}))
    seen_new_names: set[str] = set()
    for idx, raw in enumerate(raw_new_characters):
        if not isinstance(raw, dict):
            raise SkillError(f"new_characters[{idx}] 必须是对象")
        name = str(raw.get("name") or "").strip()
        if not name:
            raise SkillError(f"new_characters[{idx}].name 不能为空")
        if name in existing_names:
            raise SkillError(f"新人物 {name} 已存在，请用 character_updates 更新")
        if name in seen_new_names:
            raise SkillError(f"new_characters 中人物重复：{name}")
        seen_new_names.add(name)
        new_characters.append(
            {
                "name": name,
                "role": str(raw.get("role") or "").strip(),
                "description": str(raw.get("description") or "").strip(),
                "state": str(raw.get("state") or "").strip(),
                "knows": as_str_list(raw.get("knows"), f"new_characters[{name}].knows"),
                "does_not_know": as_str_list(raw.get("does_not_know"), f"new_characters[{name}].does_not_know"),
            }
        )
    known_names = existing_names | {item["name"] for item in new_characters}
    for item in character_updates:
        if item["name"] not in known_names:
            raise SkillError(f"character_updates 引用了未定义人物：{item['name']}（先加入 outline 或 new_characters）")

    raw_facts = summary.get("new_facts") or []
    if not isinstance(raw_facts, list):
        raise SkillError("new_facts 必须是列表")
    new_facts: list[dict[str, Any]] = []
    for idx, raw in enumerate(raw_facts):
        if not isinstance(raw, dict):
            raise SkillError(f"new_facts[{idx}] 必须是对象")
        fact = str(raw.get("fact") or "").strip()
        evidence = str(raw.get("evidence") or "").strip()
        if not fact or not evidence:
            raise SkillError(f"new_facts[{idx}] 必须同时提供 fact 和 evidence")
        new_facts.append({"fact": fact, "evidence": evidence[:1000]})

    raw_timeline = summary.get("timeline_events") or []
    if not isinstance(raw_timeline, list):
        raise SkillError("timeline_events 必须是列表")
    timeline_events: list[dict[str, Any]] = []
    for idx, raw in enumerate(raw_timeline):
        if not isinstance(raw, dict):
            raise SkillError(f"timeline_events[{idx}] 必须是对象")
        event = str(raw.get("event") or "").strip()
        if not event:
            raise SkillError(f"timeline_events[{idx}].event 不能为空")
        timeline_events.append(
            {
                "time": str(raw.get("time") or "").strip(),
                "event": event,
                "evidence": str(raw.get("evidence") or "").strip()[:1000],
            }
        )

    threads_add = as_str_list(summary.get("threads_add"), "threads_add")
    threads_resolve = as_str_list(summary.get("threads_resolve"), "threads_resolve")
    available_threads = set(state.get("open_threads", [])) | set(threads_add)
    for thread in threads_resolve:
        if thread not in available_threads:
            raise SkillError(f"threads_resolve 引用了不存在的未解线索：{thread}")
    overlap = set(threads_add) & set(threads_resolve)
    if overlap:
        raise SkillError(f"同一线索不能同时 add 和 resolve：{sorted(overlap)}")

    arc_summary = str(summary.get("arc_summary") or "").strip()
    return {
        "chapter": chapter_id,
        "summary": text.strip()[:2000],
        "events": events,
        "character_updates": character_updates,
        "new_characters": new_characters,
        "new_facts": new_facts,
        "timeline_events": timeline_events,
        "foreshadowing_updates": updates,
        "threads_add": threads_add,
        "threads_resolve": threads_resolve,
        "arc_summary": arc_summary,
    }


def apply_summary(
    state: dict[str, Any],
    outline: dict[str, Any],
    summary: dict[str, Any],
    chapter_id: int,
    stats: dict[str, int],
) -> list[str]:
    chapter = chapter_by_id(outline, chapter_id)
    state["chapters"][str(chapter_id)] = {
        "title": chapter["title"],
        "chinese_chars": stats["chinese_chars"],
        "non_whitespace_chars": stats["non_whitespace_chars"],
        "total_chars": stats["total_chars"],
        "saved_at": utc_now(),
    }
    state["summaries"][str(chapter_id)] = summary

    for new_character in summary.get("new_characters", []):
        state.setdefault("characters", {})[new_character["name"]] = {
            "role": new_character.get("role", ""),
            "description": new_character.get("description", ""),
            "state": new_character.get("state", ""),
            "knows": list(new_character.get("knows", [])),
            "does_not_know": list(new_character.get("does_not_know", [])),
            "first_appeared_chapter": chapter_id,
        }
    for update in summary.get("character_updates", []):
        character = state.setdefault("characters", {}).setdefault(update["name"], {})
        if "state" in update:
            character["state"] = update["state"]
        for key, target in (
            ("knows_add", "knows"),
            ("knows_remove", "knows"),
            ("does_not_know_add", "does_not_know"),
            ("does_not_know_remove", "does_not_know"),
        ):
            for value in update.get(key, []):
                if key.endswith("_add"):
                    if value not in character.setdefault(target, []):
                        character[target].append(value)
                else:
                    if value in character.setdefault(target, []):
                        character[target].remove(value)
    for fact in summary.get("new_facts", []):
        state.setdefault("facts", []).append({"chapter": chapter_id, **fact})
    for event in summary.get("timeline_events", []):
        state.setdefault("timeline", []).append({"chapter": chapter_id, **event})
    for thread in summary.get("threads_add", []):
        if thread not in state.setdefault("open_threads", []):
            state["open_threads"].append(thread)
    for thread in summary.get("threads_resolve", []):
        if thread in state.get("open_threads", []):
            state["open_threads"].remove(thread)

    fs_by_id = {item["id"]: item for item in state.get("foreshadowing", [])}
    for update in summary.get("foreshadowing_updates", []):
        item = fs_by_id[update["id"]]
        item["status"] = update["status"]
        if update.get("evidence"):
            item["evidence"] = update["evidence"]
        item["updated_chapter"] = chapter_id
        if update["status"] == "resolved":
            item["resolved_chapter"] = chapter_id

    if summary.get("arc_summary"):
        state["arc_summary"] = summary["arc_summary"]
    state["current_chapter"] = chapter_id + 1
    state["updated_at"] = utc_now()

    warnings: list[str] = []
    for item in state.get("foreshadowing", []):
        if item.get("status") not in OPEN_FORESHADOWING:
            continue
        if item.get("due_chapter", 0) <= chapter_id:
            warnings.append(f"伏笔 {item['id']} 已到期但尚未回收（due_chapter={item['due_chapter']}，status={item['status']}）")
    return warnings