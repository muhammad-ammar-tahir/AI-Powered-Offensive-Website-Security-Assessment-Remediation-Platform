"""Owner-scoped text adapters. No provider tools or retrieval are registered."""

import asyncio
import json
import re
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol
from uuid import UUID

import httpx

from app.core.config import get_settings
from app.models import AiProviderConfig
from app.services.ai_credentials import KeyUnavailable, unseal

Provider = Literal["gemini", "groq", "openrouter", "ollama"]
Status = Literal[
    "available",
    "disabled",
    "locked",
    "unconfigured",
    "invalid_key",
    "quota",
    "timeout",
    "missing_model",
    "invalid_response",
    "too_large",
    "unavailable",
]
MAX_BYTES = 65536
MAX_TEXT = 4096
DEADLINE = 10.0
LOCAL = ("http://localhost:11434", "http://127.0.0.1:11434")


@dataclass(frozen=True)
class Result:
    status: Status
    text: str = field(default="", repr=False)


class Adapter(Protocol):
    async def generate(self, summary: str, *, instructions: str | None = None) -> Result: ...


def model_for(provider: str, base_url: str | None) -> str | None:
    settings = get_settings()
    if settings.local_only and not (settings.LOCAL_AI_FIXTURE and provider == "ollama"):
        return None
    model = {
        "gemini": settings.AI_GEMINI_MODEL,
        "groq": settings.AI_GROQ_MODEL,
        "openrouter": settings.AI_OPENROUTER_MODEL,
        "ollama": settings.AI_OLLAMA_MODEL,
    }.get(provider, "")
    name = r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}"
    if provider == "ollama":
        if base_url not in LOCAL or "cloud" in model.lower():
            return None
        pattern = rf"{name}(?::{name})?"
    elif provider == "openrouter":
        pattern = rf"{name}/{name}"
        if model.lower().startswith("openrouter/"):
            return None
    else:
        pattern = name if provider == "gemini" else rf"(?:{name}/)?{name}"
    return model if re.fullmatch(pattern, model) else None


@dataclass(frozen=True)
class HttpAdapter:
    model: str
    key: str = field(repr=False)
    transport: httpx.AsyncBaseTransport | None = field(repr=False)

    def request(self, summary: str) -> tuple[str, dict[str, str], dict[str, object]]:
        raise NotImplementedError

    def extract(self, data: dict[str, Any]) -> object:
        message = data["choices"][0]["message"]
        return None if "tool_calls" in message or "function_call" in message else message["content"]

    async def generate(self, summary: str, *, instructions: str | None = None) -> Result:
        if not summary.strip() or len(summary) > MAX_TEXT:
            return Result("invalid_response")
        url, headers, body = self.request(summary)
        if instructions:
            if isinstance(self, Gemini):
                body["systemInstruction"] = {"parts": [{"text": instructions}]}
            else:
                body["messages"] = [
                    {"role": "system", "content": instructions},
                    {"role": "user", "content": summary},
                ]
                if not isinstance(self, Ollama):
                    body["tool_choice"] = "none"
        headers["Accept-Encoding"] = "identity"
        try:
            async with (
                asyncio.timeout(DEADLINE),
                httpx.AsyncClient(
                    transport=self.transport,
                    follow_redirects=False,
                    trust_env=False,
                    timeout=httpx.Timeout(6, connect=3),
                ) as client,
                client.stream("POST", url, json=body, headers=headers) as response,
            ):
                code = response.status_code
                if code in (401, 403):
                    return Result("invalid_key")
                if code in (402, 429):
                    return Result("quota")
                if code in (408, 504):
                    return Result("timeout")
                if code == 404:
                    return Result("missing_model")
                if code not in (200, 400):
                    return Result("unavailable")
                if response.headers.get("content-encoding", "identity") != "identity":
                    return Result("invalid_response")
                buf = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(buf) + len(chunk) > MAX_BYTES:
                        return Result("too_large")
                    buf.extend(chunk)
            data = json.loads(buf.decode("utf-8"))
            if code == 400 and isinstance(data, dict):
                error = data.get("error")
                details = error.get("details") if isinstance(error, dict) else None
                if isinstance(details, list) and any(
                    isinstance(d, dict) and d.get("reason") == "API_KEY_INVALID" for d in details
                ):
                    return Result("invalid_key")
            if code != 200 or not isinstance(data, dict) or "error" in data:
                return Result("invalid_response")
            value = self.extract(data)
            if not isinstance(value, str) or not value.strip():
                return Result("invalid_response")
            if len(value.encode()) > MAX_TEXT:
                return Result("too_large")
            return Result("available", value)
        except TimeoutError, httpx.TimeoutException:
            return Result("timeout")
        except httpx.HTTPError, httpx.InvalidURL:
            return Result("unavailable")
        except ValueError, TypeError, KeyError, IndexError, RecursionError:
            return Result("invalid_response")


class Gemini(HttpAdapter):
    def request(self, summary: str) -> tuple[str, dict[str, str], dict[str, object]]:
        return (
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
            {"x-goog-api-key": self.key},
            {
                "contents": [{"role": "user", "parts": [{"text": summary}]}],
                "generationConfig": {"maxOutputTokens": 512},
            },
        )

    def extract(self, data: dict[str, Any]) -> object:
        parts = data["candidates"][0]["content"]["parts"]
        if not isinstance(parts, list) or any(
            not isinstance(p, dict) or "functionCall" in p for p in parts
        ):
            return None
        return "".join(p["text"] for p in parts if isinstance(p, dict) and not p.get("thought"))


class Groq(HttpAdapter):
    def request(self, summary: str) -> tuple[str, dict[str, str], dict[str, object]]:
        return (
            "https://api.groq.com/openai/v1/chat/completions",
            {"Authorization": f"Bearer {self.key}"},
            {
                "model": self.model,
                "messages": [{"role": "user", "content": summary}],
                "stream": False,
                "max_completion_tokens": 512,
            },
        )


class OpenRouter(HttpAdapter):
    def request(self, summary: str) -> tuple[str, dict[str, str], dict[str, object]]:
        return (
            "https://openrouter.ai/api/v1/chat/completions",
            {"Authorization": f"Bearer {self.key}"},
            {
                "model": self.model,
                "messages": [{"role": "user", "content": summary}],
                "stream": False,
                "max_tokens": 512,
                "provider": {"allow_fallbacks": False},
            },
        )


class Ollama(HttpAdapter):
    def request(self, summary: str) -> tuple[str, dict[str, str], dict[str, object]]:
        return (
            "http://127.0.0.1:11434/api/chat",
            {},
            {
                "model": self.model,
                "messages": [{"role": "user", "content": summary}],
                "stream": False,
                "options": {"num_predict": 512},
            },
        )

    def extract(self, data: dict[str, Any]) -> object:
        message = data["message"]
        return (
            message["content"] if data.get("done") is True and "tool_calls" not in message else None
        )


def configured(
    row: AiProviderConfig | None, owner: UUID, *, transport: httpx.AsyncBaseTransport | None = None
) -> Adapter | Result:
    if row is None or row.owner_id != owner or not row.enabled:
        return Result("disabled")
    model = model_for(row.provider, row.base_url)
    if not model:
        return Result("unconfigured")
    if row.provider == "ollama":
        return Ollama(model, "", transport)
    if not row.encrypted_api_key:
        return Result("locked")
    try:
        key = unseal(owner, row.provider, row.encrypted_api_key).decode("ascii")
    except KeyUnavailable, UnicodeError:
        return Result("locked")
    adapter = {"gemini": Gemini, "groq": Groq, "openrouter": OpenRouter}[row.provider]
    return adapter(model, key, transport)
