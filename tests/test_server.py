from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mcp import Client

from novel_mcp.server import mcp

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "projects" / "my_novel"
ENV_KEYS = [
    "NOVEL_MCP_PROJECTS_DIR",
    "NOVEL_MCP_LLM_API_KEY",
    "OPENAI_API_KEY",
    "NOVEL_MCP_LLM_BASE_URL",
    "OPENAI_BASE_URL",
    "NOVEL_MCP_LLM_MODEL",
    "OPENAI_MODEL",
]


class ServerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._old_env = {key: os.environ.get(key) for key in ENV_KEYS}
        self._tmp = tempfile.TemporaryDirectory()
        self.projects_root = Path(self._tmp.name) / "projects"
        self.projects_root.mkdir()
        self.project = self.projects_root / "my_novel"
        shutil.copytree(FIXTURE, self.project)
        os.environ["NOVEL_MCP_PROJECTS_DIR"] = str(self.projects_root)
        for key in [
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

    async def test_tool_catalog_and_data_calls(self) -> None:
        expected = {
            "list_projects",
            "get_project",
            "list_chapters",
            "read_chapter",
            "save_draft",
            "get_writing_context",
            "list_styles",
            "get_style",
            "list_personas",
            "get_persona",
            "llm_status",
            "generate_continuation",
            "review_chapter",
        }
        async with Client(mcp) as client:
            result = await client.list_tools()
            names = {tool.name for tool in result.tools}
            self.assertTrue(expected <= names)

            projects = await client.call_tool("list_projects", {})
            self.assertFalse(projects.is_error)
            self.assertEqual(projects.structured_content["projects"][0]["id"], "my_novel")

            draft = self.project / "drafts" / "ch001.md"
            draft.parent.mkdir()
            draft.write_text("草稿第一章的结尾。", encoding="utf-8")
            context = await client.call_tool(
                "get_writing_context",
                {
                    "project": "my_novel",
                    "chapter_id": 2,
                    "style_id": "suspense-cold-reasoning",
                    "persona_id": "kong-yiji",
                },
            )
            self.assertFalse(context.is_error)
            payload = context.structured_content
            self.assertEqual(payload["style"]["id"], "suspense-cold-reasoning")
            self.assertEqual(payload["persona"]["id"], "kong-yiji")
            self.assertTrue(
                payload["context"]["previous_chapter_tail"].endswith("草稿第一章的结尾。")
            )
            self.assertIn("prompt", payload)

            status = await client.call_tool("llm_status", {})
            self.assertFalse(status.is_error)
            self.assertFalse(status.structured_content["configured"])

    async def test_save_draft_through_mcp(self) -> None:
        async with Client(mcp) as client:
            result = await client.call_tool(
                "save_draft",
                {"project": "my_novel", "chapter_id": 2, "text": "通过 MCP 写入的草稿。"},
            )
            self.assertFalse(result.is_error)
            self.assertTrue(result.structured_content["saved"])
            self.assertEqual(
                (self.project / "drafts" / "ch002.md").read_text(encoding="utf-8"),
                "通过 MCP 写入的草稿。",
            )
            self.assertFalse((self.project / "chapters" / "ch002.md").exists())

    async def test_missing_model_key_returns_actionable_tool_error(self) -> None:
        async with Client(mcp) as client:
            result = await client.call_tool(
                "generate_continuation",
                {"project": "my_novel", "chapter_id": 2},
            )
            self.assertTrue(result.is_error)
            text = " ".join(
                getattr(item, "text", "") for item in result.content
            )
            self.assertIn("未配置模型 API Key", text)

    async def test_generate_continuation_with_mocked_model(self) -> None:
        os.environ["NOVEL_MCP_LLM_API_KEY"] = "test-key"
        os.environ["NOVEL_MCP_LLM_MODEL"] = "fake-model"

        async def fake_chat(messages, **kwargs):
            self.assertTrue(messages)
            return {
                "text": "新的续写。",
                "model": "fake-model",
                "finish_reason": "stop",
                "usage": {},
            }

        draft = self.project / "drafts" / "ch002.md"
        draft.parent.mkdir()
        draft.write_text("原有草稿", encoding="utf-8")
        async with Client(mcp) as client:
            with patch("novel_mcp.server.llm.chat_completion", new=fake_chat):
                first = await client.call_tool(
                    "generate_continuation",
                    {"project": "my_novel", "chapter_id": 2},
                )
                self.assertFalse(first.is_error)
                self.assertEqual(first.structured_content["generated_text"], "新的续写。")
                self.assertFalse(first.structured_content["saved"])
                self.assertEqual(draft.read_text(encoding="utf-8"), "原有草稿")

                second = await client.call_tool(
                    "generate_continuation",
                    {
                        "project": "my_novel",
                        "chapter_id": 2,
                        "append_to_draft": True,
                    },
                )
                self.assertFalse(second.is_error)
                self.assertTrue(second.structured_content["saved"])
                self.assertEqual(
                    draft.read_text(encoding="utf-8"),
                    "原有草稿\n\n新的续写。",
                )
                self.assertFalse((self.project / "chapters" / "ch002.md").exists())


if __name__ == "__main__":
    unittest.main()
