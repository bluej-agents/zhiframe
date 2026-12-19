"""OpenAI-compatible LLM provider presets, URL validation, and request helpers."""
from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

from .errors import ProductError

LLM_PROVIDERS: dict[str, dict[str, Any]] = {
    "deepseek": {
        "id": "deepseek",
        "label": "DeepSeek",
        "base_url": "https://api.deepseek.com",
        "default_model": "deepseek-flash",
        "requires_key": True,
        "supports_thinking_disable": True,
        "key_url": "https://platform.deepseek.com/api_keys",
        "key_hint": "在 DeepSeek 开放平台创建 API Key。",
    },
    "qwen": {
        "id": "qwen",
        "label": "通义千问 (Qwen)",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "default_model": "qwen-plus",
        "requires_key": True,
        "supports_thinking_disable": False,
        "key_url": "https://bailian.console.aliyun.com/",
        "key_hint": "在阿里云百炼控制台创建 API Key（OpenAI 兼容模式，支持 qwen-plus / qwen-max / qwen3 等）。",
    },
    "glm": {
        "id": "glm",
        "label": "智谱 GLM",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "default_model": "glm-4-flash",
        "requires_key": True,
        "supports_thinking_disable": False,
        "key_url": "https://open.bigmodel.cn/",
        "key_hint": "在智谱 AI 开放平台（BigModel）创建 API Key（支持 glm-4-flash / glm-4.5-air / glm-4-plus 等）。",
    },
    "kimi": {
        "id": "kimi",
        "label": "Kimi（月之暗面）",
        "base_url": "https://api.moonshot.cn/v1",
        "default_model": "kimi-k3",
        "requires_key": True,
        "supports_thinking_disable": False,
        "key_url": "https://platform.moonshot.cn/",
        "key_hint": "在 Moonshot 开放平台创建 API Key（支持 kimi-k3 / kimi-k3.1-pro 等当前可用模型）。",
    },
    "openai": {
        "id": "openai",
        "label": "OpenAI (GPT)",
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4o-mini",
        "requires_key": True,
        "supports_thinking_disable": False,
        "key_url": "https://platform.openai.com/api-keys",
        "key_hint": "在 OpenAI Platform 创建 API Key。",
    },
    "gemini": {
        "id": "gemini",
        "label": "Google Gemini",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "default_model": "gemini-2.5-flash",
        "requires_key": True,
        "supports_thinking_disable": False,
        "key_url": "https://aistudio.google.com/apikey",
        "key_hint": "在 Google AI Studio 创建 API Key（通过 OpenAI 兼容接口调用）。",
    },
    "ollama": {
        "id": "ollama",
        "label": "Ollama（本机模型）",
        "base_url": "http://127.0.0.1:11434/v1",
        "default_model": "qwen2.5:7b",
        "requires_key": False,
        "supports_thinking_disable": False,
        "key_url": "",
        "key_hint": "本机 Ollama 默认无需 API Key；请先在本机启动 Ollama 并拉取对应模型。",
    },
    "custom": {
        "id": "custom",
        "label": "自定义 OpenAI 兼容",
        "base_url": "",
        "default_model": "",
        "requires_key": False,
        "supports_thinking_disable": False,
        "key_url": "",
        "key_hint": "填写兼容 OpenAI Chat Completions 的接口地址；远程地址须使用 https://，本机地址可用 http://。",
    },
}

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def normalize_provider(value: str | None) -> str:
    candidate = (value or "deepseek").strip().lower()
    return candidate if candidate in LLM_PROVIDERS else "deepseek"


def provider_info(provider: str | None) -> dict[str, Any]:
    return LLM_PROVIDERS[normalize_provider(provider)]


def provider_label(provider: str | None) -> str:
    return provider_info(provider)["label"]


def is_loopback_url(url: str) -> bool:
    try:
        parsed = urlparse(url.strip())
    except ValueError:
        return False
    return (parsed.hostname or "").lower() in LOOPBACK_HOSTS


def provider_requires_key(provider: str | None, base_url: str = "") -> bool:
    key = normalize_provider(provider)
    if key == "ollama":
        return False
    if key == "custom":
        return bool(base_url.strip()) and not is_loopback_url(base_url)
    return bool(LLM_PROVIDERS[key]["requires_key"])


def validate_llm_base_url(url: str, provider: str = "custom") -> str:
    cleaned = url.strip().rstrip("/")
    if not cleaned or len(cleaned) > 300 or any(ord(c) < 33 or ord(c) > 126 for c in cleaned):
        raise ValueError("Invalid LLM base URL")
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc or not parsed.hostname:
        raise ValueError("Invalid LLM base URL")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Invalid LLM base URL")
    host = parsed.hostname.lower()
    if parsed.scheme == "http" and host not in LOOPBACK_HOSTS:
        raise ValueError("Remote LLM base URL must use HTTPS")
    if normalize_provider(provider) == "ollama" and host not in LOOPBACK_HOSTS:
        raise ValueError("Ollama base URL must point to loopback")
    return cleaned


def chat_headers(api_key: str) -> dict[str, str]:
    token = api_key.strip()
    return {"Authorization": f"Bearer {token}"} if token else {}


def supports_thinking_disable(base_url: str, provider: str = "") -> bool:
    if provider and normalize_provider(provider) == "deepseek":
        return True
    try:
        host = (urlparse(base_url.strip()).hostname or "").lower()
    except ValueError:
        return False
    return host == "api.deepseek.com" or host.endswith(".deepseek.com")


def supports_qwen_enable_thinking_false(base_url: str, provider: str = "") -> bool:
    if provider and normalize_provider(provider) == "qwen":
        return True
    try:
        host = (urlparse(base_url.strip()).hostname or "").lower()
    except ValueError:
        return False
    return host == "dashscope.aliyuncs.com" or host == "dashscope-intl.aliyuncs.com"


def chat_payload(
    *,
    model: str,
    messages: list[dict[str, Any]],
    base_url: str,
    max_tokens: int,
    provider: str = "",
    json_mode: bool = True,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        "stream": False,
    }
    if supports_thinking_disable(base_url, provider):
        payload["thinking"] = {"type": "disabled"}
    elif supports_qwen_enable_thinking_false(base_url, provider):
        payload["enable_thinking"] = False
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    return payload


def require_model_credentials(api_key: str, base_url: str, message: str) -> None:
    if not api_key.strip() and not is_loopback_url(base_url):
        raise ProductError(message, code="model_not_configured", status=503)
