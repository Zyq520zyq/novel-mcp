from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path

from novel_mcp import core, prompts
from novel_mcp.continuation import SkillError

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "projects" / "my_novel"
ENV_KEYS = [
    "NOVEL_MCP_PROJECTS_DIR",
    "NOVEL_MCP_STYLE_DATASET",
    "NOVEL_MCP_STYLE_SAMPLES",
    "NOVEL_MCP_PERSONA_DIR",
    "NOVEL_MCP_LLM_API_KEY",
    "OPENAI_API_KEY",
    "NOVEL_MCP_LLM_BASE_URL",
    "OPENAI_BASE_URL",
    "NOVEL_MCP_LLM_MODEL",
    "OPENAI_MODEL",
]


class CoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._old_env = {key: os.environ.get(key) for key in ENV_KEYS}
        self._tmp = tempfile.TemporaryDirectory()
        self.projects_root = Path(self._tmp.name) / "projects"
        self.projects_root.mkdir()
        self.project = self.projects_root / "my_novel"
        shutil.copytree(FIXTURE, self.project)
        os.environ["NOVEL_MCP_PROJECTS_DIR"] = str(self.projects_root)
        for key in [
            "NOVEL_MCP_STYLE_DATASET",
            "NOVEL_MCP_STYLE_SAMPLES",
            "NOVEL_MCP_PERSONA_DIR",
            "NOVEL_MCP_LLM_API_KEY",
            "OPENAI_API_KEY",
            "NOVEL_MCP_LLM_MODEL",
            "OPENAI_MODEL",
        ]:
            os.environ.pop(key, None)

    def tearDown(self) -> None:
        for key, value in self._old_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self._tmp.cleanup()

    def test_bundled_libraries(self) -> None:
        styles = core.load_styles()
        samples = core.load_style_samples()
        personas = core.load_personas()
        self.assertEqual(len(styles), 20)
        self.assertEqual(len(samples), 100)
        self.assertEqual(len(personas), 4)
        style = core.get_style("suspense-cold-reasoning")
        self.assertEqual(style["id"], "suspense-cold-reasoning")
        self.assertEqual(len(style["samples"]), 5)
        self.assertIn("prompt_fragment", style)

    def test_project_discovery_and_chapter_listing(self) -> None:
        result = core.list_projects()
        self.assertEqual(result["projects_dir"], str(self.projects_root.resolve()))
        self.assertTrue(result["projects"])
        project = result["projects"][0]
        self.assertEqual(project["id"], "my_novel")
        self.assertEqual(project["status"], "ok")
        self.assertEqual(project["chapter_count"], 3)

        chapters = core.list_chapters("my_novel")
        self.assertEqual(len(chapters["chapters"]), 3)
        self.assertEqual(chapters["chapters"][0]["active_source"], "empty")
        detail = core.get_project("my_novel")
        self.assertEqual(Path(detail["project"]["path"]), self.project.resolve())
        self.assertEqual(len(detail["chapters"]), 3)

    def test_formal_and_draft_read_precedence(self) -> None:
        formal = self.project / "chapters" / "ch001.md"
        formal.parent.mkdir()
        formal.write_text("这是正式正文。", encoding="utf-8")

        formal_result = core.read_chapter("my_novel", 1, "formal")
        self.assertEqual(formal_result["text"], "这是正式正文。")
        self.assertEqual(formal_result["source"], "formal")
        self.assertTrue(formal_result["exists"])

        auto_result = core.read_chapter("my_novel", 1, "auto")
        self.assertEqual(auto_result["source"], "formal")

        saved = core.save_draft("my_novel", 1, "这是草稿。")
        self.assertTrue(saved["saved"])
        self.assertEqual(saved["path"], "drafts/ch001.md")
        self.assertIn("只保存草稿", saved["note"])

        draft_result = core.read_chapter("my_novel", 1, "auto")
        self.assertEqual(draft_result["source"], "draft")
        self.assertEqual(draft_result["text"], "这是草稿。")
        self.assertEqual(formal.read_text(encoding="utf-8"), "这是正式正文。")

    def test_save_draft_leaves_state_and_formal_untouched(self) -> None:
        formal = self.project / "chapters" / "ch002.md"
        formal.parent.mkdir()
        formal.write_text("正式第二章", encoding="utf-8")
        state_before = (self.project / "state.json").read_bytes()

        core.save_draft("my_novel", 2, "草稿第二章")
        self.assertEqual(formal.read_text(encoding="utf-8"), "正式第二章")
        self.assertEqual((self.project / "state.json").read_bytes(), state_before)
        draft = self.project / "drafts" / "ch002.md"
        self.assertEqual(draft.read_text(encoding="utf-8"), "草稿第二章")

    def test_writing_context_prefers_previous_draft_and_builds_prompt(self) -> None:
        formal = self.project / "chapters" / "ch001.md"
        formal.parent.mkdir()
        formal.write_text("正式第一章结尾。", encoding="utf-8")
        draft = self.project / "drafts" / "ch001.md"
        draft.parent.mkdir()
        draft.write_text("海风里，草稿第一章结尾。", encoding="utf-8")

        bundle = core.build_writing_context(
            project="my_novel",
            chapter_id=2,
            style_id="suspense-cold-reasoning",
            persona_id="kong-yiji",
        )
        self.assertEqual(bundle["chapter_id"], 2)
        self.assertEqual(bundle["style"]["id"], "suspense-cold-reasoning")
        self.assertEqual(bundle["persona"]["id"], "kong-yiji")
        self.assertEqual(len(bundle["style_samples"]), 5)
        self.assertTrue(
            bundle["context"]["previous_chapter_tail"].endswith("草稿第一章结尾。")
        )
        self.assertEqual(bundle["context"]["previous_tail_source"], "draft")

        prompt = prompts.build_context_prompt(bundle)
        self.assertIn("雾港来信", prompt)
        self.assertIn("孔乙己", prompt)
        self.assertIn("F001", prompt)
        self.assertIn("当前章节草稿", prompt)
        self.assertIn("第2章", prompt)

        messages = prompts.build_continuation_messages(bundle, "只写一百字。")
        self.assertEqual(messages[0]["role"], "system")
        self.assertIn("只写一百字。", messages[1]["content"])
        review = prompts.build_review_messages(bundle, "检查伏笔。")
        self.assertIn("检查伏笔。", review[1]["content"])

    def test_auto_style_selection_uses_outline_genre(self) -> None:
        bundle = core.build_writing_context(project="my_novel", chapter_id=1)
        self.assertEqual(bundle["style"]["genre"], "悬疑")
        self.assertIsNone(bundle["persona"])

    def test_unknown_project_does_not_escape_project_root(self) -> None:
        with self.assertRaises(SkillError):
            core.resolve_project("../outside")
        with self.assertRaises(SkillError):
            core.resolve_project("does-not-exist")
        with self.assertRaises(SkillError):
            core.get_style("does-not-exist")
        with self.assertRaises(SkillError):
            core.get_persona("does-not-exist")

    def test_multiple_projects_require_explicit_name(self) -> None:
        second = self.projects_root / "second"
        shutil.copytree(FIXTURE, second)
        with self.assertRaises(SkillError):
            core.resolve_project("")
        self.assertEqual(core.resolve_project("my_novel"), self.project)
        listed = core.list_projects()
        self.assertEqual({item["id"] for item in listed["projects"]}, {"my_novel", "second"})


if __name__ == "__main__":
    unittest.main()
