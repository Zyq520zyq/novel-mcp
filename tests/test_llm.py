from __future__ import annotations

import os
import unittest

import httpx

from novel_mcp import llm

ENV_KEYS = [
    "NOVEL_MCP_LLM_API_KEY",
    "OPENAI_API_KEY",
    "NOVEL_MCP_LLM_BASE_URL",
    "OPENAI_BASE_URL",
    "NOVEL_MCP_LLM_MODEL",
    "OPENAI_MODEL",
    "NOVEL_MCP_LLM_TIMEOUT",
]


class LlmConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        self._old_env = {key: os.environ.get(key) for key in ENV_KEYS}
        for key in ENV_KEYS:
            os.environ.pop(key, None)

    def tearDown(self) -> None:
        for key, value in self._old_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_status_without_key(self) -> None:
        status = llm.llm_status()
        self.assertFalse(status["configured"])
        self.assertFalse(status["key_present"])
        self.assertIsNone(status["model"])
        self.assertIn("NOVEL_MCP_LLM_API_KEY", status["missing"])
        self.assertIn("不会写入", status["note"])

    def test_openai_fallback_environment(self) -> None:
        os.environ["OPENAI_API_KEY"] = "test-key"
        os.environ["OPENAI_MODEL"] = "test-model"
        os.environ["OPENAI_BASE_URL"] = "https://example.test/v1/"
        status = llm.llm_status()
        self.assertTrue(status["configured"])
        self.assertTrue(status["key_present"])
        self.assertEqual(status["model"], "test-model")
        self.assertEqual(status["base_url"], "https://example.test/v1/")

    def test_primary_environment_wins(self) -> None:
        os.environ["OPENAI_API_KEY"] = "fallback-key"
        os.environ["NOVEL_MCP_LLM_API_KEY"] = "primary-key"
        os.environ["OPENAI_MODEL"] = "fallback-model"
        os.environ["NOVEL_MCP_LLM_MODEL"] = "primary-model"
        config = llm.load_llm_config()
        self.assertEqual(config.api_key, "primary-key")
        self.assertEqual(config.model, "primary-model")

    def test_chat_url_building(self) -> None:
        self.assertEqual(
            llm.build_chat_url("https://api.deepseek.com"),
            "https://api.deepseek.com/chat/completions",
        )
        self.assertEqual(
            llm.build_chat_url("https://example.test/v1/"),
            "https://example.test/v1/chat/completions",
        )
        self.assertEqual(
            llm.build_chat_url("https://example.test/v1/chat/completions"),
            "https://example.test/v1/chat/completions",
        )

    def test_missing_key_raises_safe_error(self) -> None:
        async def run() -> None:
            with self.assertRaises(llm.LLMError) as caught:
                await llm.chat_completion([{"role": "user", "content": "hello"}])
            self.assertIn("未配置模型 API Key", str(caught.exception))

        import asyncio

        asyncio.run(run())


class LlmCallTests(unittest.IsolatedAsyncioTestCase):
    async def test_mock_success(self) -> None:
        seen: dict[str, str] = {}

        async def handler(request: httpx.Request) -> httpx.Response:
            seen["url"] = str(request.url)
            seen["authorization"] = request.headers.get("authorization", "")
            return httpx.Response(
                200,
                json={
                    "model": "fake-model",
                    "choices": [
                        {
                            "message": {"content": "这是模型续写的内容。"},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 5},
                },
            )

        config = llm.LLMConfig(
            api_key="test-key",
            base_url="https://example.test/v1",
            model="fake-model",
        )
        result = await llm.chat_completion(
            [{"role": "user", "content": "hello"}],
            config=config,
            transport=httpx.MockTransport(handler),
        )
        self.assertEqual(result["text"], "这是模型续写的内容。")
        self.assertEqual(result["model"], "fake-model")
        self.assertEqual(result["finish_reason"], "stop")
        self.assertEqual(seen["url"], "https://example.test/v1/chat/completions")
        self.assertEqual(seen["authorization"], "Bearer test-key")

    async def test_http_error_redacts_key(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(401, text="invalid key: sk-test-secret")

        config = llm.LLMConfig(
            api_key="sk-test-secret",
            base_url="https://example.test/v1",
            model="fake-model",
        )
        with self.assertRaises(llm.LLMError) as caught:
            await llm.chat_completion(
                [{"role": "user", "content": "hello"}],
                config=config,
                transport=httpx.MockTransport(handler),
            )
        message = str(caught.exception)
        self.assertIn("HTTP 401", message)
        self.assertNotIn("sk-test-secret", message)
        self.assertIn("***", message)

    async def test_empty_response_raises(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": ""}}]},
            )

        config = llm.LLMConfig(
            api_key="test-key",
            base_url="https://example.test/v1",
            model="fake-model",
        )
        with self.assertRaises(llm.LLMError):
            await llm.chat_completion(
                [{"role": "user", "content": "hello"}],
                config=config,
                transport=httpx.MockTransport(handler),
            )


if __name__ == "__main__":
    unittest.main()
