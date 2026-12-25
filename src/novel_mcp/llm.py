"""Optional OpenAI-compatible model calls using the user's own API key.

Secret handling rules:
- The key is read from the process environment at call time.
- It is never written to files, logs, prompts, or return values.
- It is not required for the data tools; only the AI tools need it.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Sequence

import httpx

DEFAULT_BASE_URL = "https://api.openai.com/v1"
MISSING_KEY_HINT = (
    "未配置模型 API Key。请设置环境变量 NOVEL_MCP_LLM_API_KEY（或 OPENAI_API_KEY），"
    "并同时设置 NOVEL_MCP_LLM_MODEL（或 OPENAI_MODEL）。"
    "Key 只应放在你自己的 MCP 客户端环境变量里，不要写进仓库。"
)
MISSING_MODEL_HINT = (
    "已检测到 API Key，但未配置模型名。请设置 NOVEL_MCP_LLM_MODEL，"
    "例如 deepseek-chat 或你的 OpenAI-compatible 模型名。"
)


class LLMError(RuntimeError):
    """A model-call error that is safe to show to the user."""


@dataclass(frozen=True)
class LLMConfig:
    api_key: str = ""
    base_url: str = DEFAULT_BASE_URL
    model: str = ""
    timeout_seconds: float = 120.0

    @property
    def configured(self) -> bool:
        return bool(self.api_key and self.model)

    @property
    def missing(self) -> list[str]:
        missing: list[str] = []
        if not self.api_key:
            missing.append("NOVEL_MCP_LLM_API_KEY")
        if not self.model:
            missing.append("NOVEL_MCP_LLM_MODEL")
        return missing

    def status(self) -> dict[str, Any]:
        """Return a non-secret status snapshot for MCP clients."""
        return {
            "configured": self.configured,
            "key_present": bool(self.api_key),
            "model": self.model or None,
            "base_url": self.base_url,
            "missing": self.missing,
            "note": (
                "API Key 只从环境变量读取；不会写入代码、仓库、提示词或日志。"
                "未配置 Key 时，非 AI 工具仍可使用。"
            ),
        }


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def load_llm_config() -> LLMConfig:
    """Read per-user model configuration from the process environment."""
    api_key = _env("NOVEL_MCP_LLM_API_KEY") or _env("OPENAI_API_KEY")
    base_url = (
        _env("NOVEL_MCP_LLM_BASE_URL")
        or _env("OPENAI_BASE_URL")
        or DEFAULT_BASE_URL
    )
    model = _env("NOVEL_MCP_LLM_MODEL") or _env("OPENAI_MODEL")
    timeout_text = _env("NOVEL_MCP_LLM_TIMEOUT", "120") or "120"
    try:
        timeout = float(timeout_text)
    except ValueError:
        timeout = 120.0
    return LLMConfig(
        api_key=api_key,
        base_url=base_url,
        model=model,
        timeout_seconds=max(5.0, timeout),
    )


def llm_status() -> dict[str, Any]:
    return load_llm_config().status()


def build_chat_url(base_url: str) -> str:
    """Convert an OpenAI-compatible base URL into a chat-completions URL."""
    base = (base_url or DEFAULT_BASE_URL).strip().rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    return base + "/chat/completions"


def _redact(text: str, secret: str) -> str:
    if secret:
        text = text.replace(secret, "***")
    return text


def _extract_text(content: Any) -> str:
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict):
                value = part.get("text") or part.get("content")
                if isinstance(value, str):
                    parts.append(value)
        return "".join(parts).strip()
    if isinstance(content, dict):
        value = content.get("text") or content.get("content")
        if isinstance(value, str):
            return value.strip()
    return ""


async def chat_completion(
    messages: Sequence[dict[str, Any]],
    *,
    max_tokens: int = 1600,
    temperature: float = 0.7,
    config: LLMConfig | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Call an OpenAI-compatible ``/chat/completions`` endpoint.

    Raises:
        LLMError: configuration, transport, HTTP or response-shape errors.
            Error messages never include the API key.
    """
    config = config or load_llm_config()
    if not config.api_key:
        raise LLMError(MISSING_KEY_HINT)
    if not config.model:
        raise LLMError(MISSING_MODEL_HINT)
    if max_tokens < 1 or max_tokens > 32000:
        raise LLMError("max_tokens 必须在 1 到 32000 之间")
    if not 0 <= temperature <= 2:
        raise LLMError("temperature 必须在 0 到 2 之间")

    url = build_chat_url(config.base_url)
    payload = {
        "model": config.model,
        "messages": list(messages),
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    headers = {
        "Authorization": f"Bearer {config.api_key}",
        "Content-Type": "application/json",
        "User-Agent": "novel-mcp/0.1.0",
    }

    client_kwargs: dict[str, Any] = {
        "timeout": httpx.Timeout(config.timeout_seconds, connect=10.0)
    }
    if transport is not None:
        client_kwargs["transport"] = transport

    try:
        async with httpx.AsyncClient(**client_kwargs) as client:
            response = await client.post(url, headers=headers, json=payload)
    except httpx.HTTPError as exc:
        raise LLMError(
            f"模型接口连接失败：{type(exc).__name__}: "
            + _redact(str(exc), config.api_key)
        ) from exc

    if response.status_code >= 400:
        detail = _redact(response.text[:800], config.api_key)
        raise LLMError(f"模型接口返回 HTTP {response.status_code}：{detail}")

    try:
        data = response.json()
    except ValueError as exc:
        raise LLMError("模型接口返回的不是 JSON。") from exc
    if not isinstance(data, dict):
        raise LLMError("模型接口返回的 JSON 顶层不是对象。")

    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise LLMError("模型接口没有返回 choices。")
    first = choices[0] if isinstance(choices[0], dict) else {}
    message = first.get("message") if isinstance(first, dict) else {}
    content = message.get("content") if isinstance(message, dict) else message
    text = _extract_text(content)
    if not text:
        raise LLMError("模型接口返回了空内容。")

    return {
        "text": text,
        "model": str(data.get("model") or config.model),
        "finish_reason": first.get("finish_reason") if isinstance(first, dict) else None,
        "usage": data.get("usage") if isinstance(data.get("usage"), dict) else {},
    }
