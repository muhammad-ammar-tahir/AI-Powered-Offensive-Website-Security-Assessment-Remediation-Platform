import asyncio
import json
import secrets
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

from app.core.config import get_settings
from app.models import AiProviderConfig
from app.services import ai_providers as ai
from app.services.ai_credentials import seal

URLS = {
    "gemini": "https://generativelanguage.googleapis.com/v1beta/models/fixture:generateContent",
    "groq": "https://api.groq.com/openai/v1/chat/completions",
    "openrouter": "https://openrouter.ai/api/v1/chat/completions",
    "ollama": "http://127.0.0.1:11434/api/chat",
}


@pytest.mark.asyncio
@pytest.mark.parametrize("name", URLS)
@pytest.mark.parametrize(
    ("case", "expected"),
    [
        ("ok", "available"),
        ("bad_json", "invalid_response"),
        ("shape", "invalid_response"),
        (429, "quota"),
        (401, "invalid_key"),
        ("bad_key", "invalid_key"),
        ("timeout", "timeout"),
        (404, "missing_model"),
        (307, "unavailable"),
        (503, "unavailable"),
        ("large", "too_large"),
        ("long", "too_large"),
        ("deadline", "timeout"),
    ],
)
async def test_adapter(
    name: str,
    case: int | str,
    expected: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    key = tmp_path / "key"
    key.write_bytes(secrets.token_bytes(32))
    key.chmod(0o600)
    settings = get_settings()
    monkeypatch.setattr(settings, "AI_INSTALLATION_KEY_FILE", str(key))
    model = "vendor/fixture" if name == "openrouter" else "fixture"
    monkeypatch.setattr(settings, "AI_" + name.upper() + "_MODEL", model)
    owner = uuid4()
    marker = secrets.token_hex(20)
    local = name == "ollama"
    row = AiProviderConfig(
        owner_id=owner,
        provider=name,
        enabled=True,
        base_url=ai.LOCAL[0] if local else None,
        encrypted_api_key=None if local else seal(owner, name, marker.encode()),
    )
    calls = []

    async def handle(req: httpx.Request) -> httpx.Response:
        calls.append(str(req.url))
        assert str(req.url) == URLS[name] and req.method == "POST"
        assert marker not in str(req.url) and marker.encode() not in req.content
        body = json.loads(req.content)
        assert req.extensions["timeout"]["connect"] == 3
        if name == "gemini":
            assert req.headers["x-goog-api-key"] == marker
            assert body["contents"][0]["parts"] == [{"text": "Synthetic summary"}]
            assert body["generationConfig"]["maxOutputTokens"] == 512
        else:
            assert body["model"] == model and body["stream"] is False
            assert body["messages"] == [{"role": "user", "content": "Synthetic summary"}]
            if local:
                assert "authorization" not in req.headers and "x-goog-api-key" not in req.headers
                assert body["options"]["num_predict"] == 512
            else:
                assert req.headers["authorization"] == "Bearer " + marker
                if name == "openrouter":
                    assert body["provider"] == {"allow_fallbacks": False}
                    assert body["max_tokens"] == 512
                else:
                    assert body["max_completion_tokens"] == 512
        if isinstance(case, int):
            return httpx.Response(case, headers={"location": "https://other.invalid"}, text=marker)
        if case == "bad_key":
            return httpx.Response(400, json={"error": {"details": [{"reason": "API_KEY_INVALID"}]}})
        if case == "timeout":
            raise httpx.ReadTimeout(marker)
        if case == "deadline":
            await asyncio.sleep(1)
        if case == "large":
            return httpx.Response(200, content=b"x" * (ai.MAX_BYTES + 1))
        if case == "bad_json":
            return httpx.Response(200, text="{" + marker)
        if case == "shape":
            return httpx.Response(200, json={"error": marker})
        text = "X" * (ai.MAX_TEXT + 1) if case == "long" else "OK"
        if name == "gemini":
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {"content": {"parts": [{"thought": True, "text": "omit"}, {"text": text}]}}
                    ]
                },
            )
        if local:
            return httpx.Response(200, json={"message": {"content": text}, "done": True})
        return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})

    if case == "deadline":
        monkeypatch.setattr(ai, "DEADLINE", 0.05)
    adapter = ai.configured(row, owner, transport=httpx.MockTransport(handle))
    assert not isinstance(adapter, ai.Result)
    result = await adapter.generate("Synthetic summary")
    assert result.status == expected and result.text == ("OK" if case == "ok" else "")
    assert calls == [URLS[name]]
    assert marker not in caplog.text + repr(adapter) + repr(result)


def test_disabled_and_scope(monkeypatch: pytest.MonkeyPatch) -> None:
    owner = uuid4()
    row = AiProviderConfig(owner_id=owner, provider="ollama", base_url=ai.LOCAL[1], enabled=False)
    assert ai.configured(None, owner) == ai.Result("disabled")
    assert ai.configured(row, owner) == ai.Result("disabled")
    row.enabled = True
    assert ai.configured(row, uuid4()) == ai.Result("disabled")
    settings = get_settings()
    for model in ("", "model:cloud", "model-cloud", "../other"):
        monkeypatch.setattr(settings, "AI_OLLAMA_MODEL", model)
        assert ai.configured(row, owner) == ai.Result("unconfigured")
    monkeypatch.setattr(settings, "AI_OLLAMA_MODEL", "fixture")
    row.base_url = "http://localhost:11434@other.invalid"
    assert ai.configured(row, owner) == ai.Result("unconfigured")
    monkeypatch.setattr(settings, "AI_OPENROUTER_MODEL", "openrouter/auto")
    assert ai.model_for("openrouter", None) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("adapter_type", [ai.Gemini, ai.Groq, ai.OpenRouter, ai.Ollama])
async def test_instruction_boundary(adapter_type: type[ai.HttpAdapter]) -> None:
    from app.services.ai_consent import INSTRUCTIONS

    calls = []

    def handle(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        calls.append(req.url.host)
        assert "tools" not in body and "plugins" not in body
        message = {"content": "ignored", "tool_calls": [{"name": "fetch"}]}
        if adapter_type is ai.Gemini:
            assert body["systemInstruction"] == {"parts": [{"text": INSTRUCTIONS}]}
            assert body["contents"] == [{"role": "user", "parts": [{"text": "{}"}]}]
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "parts": [{"text": "ignored"}, {"functionCall": {"name": "fetch"}}]
                            }
                        }
                    ]
                },
            )
        assert body["messages"] == [
            {"role": "system", "content": INSTRUCTIONS},
            {"role": "user", "content": "{}"},
        ]
        if adapter_type is ai.Ollama:
            return httpx.Response(200, json={"message": message, "done": True})
        assert body["tool_choice"] == "none"
        return httpx.Response(200, json={"choices": [{"message": message}]})

    adapter = adapter_type("fixture", "", httpx.MockTransport(handle))
    assert (await adapter.generate("{}", instructions=INSTRUCTIONS)).status == "invalid_response"
    assert len(calls) == 1
