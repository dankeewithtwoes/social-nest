"""Tests for resilient AI HTTP requests."""

from __future__ import annotations

import httpx
import pytest

from app.constants.openrouter_models import (
    OPENROUTER_BEST_FREE_MODEL,
    OPENROUTER_VISUAL_FREE_MODEL,
)
from app.exceptions import AIAPIError, AINetworkError, AIRateLimitError
from app.models.ai import AIGenerationRequest, AIHashtagsRequest
from app.models.ai_settings import AIRequestSettings
from app.models.enums import Platform
from app.services import ai_http, ai_service, ai_studio_service
from app.store.store import AppStore


class FakeResponse:
    """Minimal httpx.Response-like object for AI HTTP tests."""

    def __init__(self, status_code: int, payload: dict[str, object] | None = None) -> None:
        self.status_code = status_code
        self._payload = payload or {"ok": True}
        self.text = "response body"
        self.headers: dict[str, str] = {"content-type": "application/json"}
        self.content = b"{}"

    def json(self) -> dict[str, object]:
        """Return fake JSON data."""
        return self._payload


@pytest.mark.asyncio
async def test_ai_request_retries_temporary_5xx(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Temporary provider errors should retry before failing."""
    responses = [FakeResponse(503), FakeResponse(200, {"ok": "yes"})]
    calls: list[str] = []

    class FakeClient:
        async def request(self, method: str, url: str, **_: object) -> FakeResponse:
            calls.append(f"{method} {url}")
            return responses.pop(0)

    async def fake_sleep(_: float) -> None:
        return None

    monkeypatch.setattr(ai_http, "get_http_client", lambda: FakeClient())
    monkeypatch.setattr(ai_http.asyncio, "sleep", fake_sleep)

    response = await ai_http.ai_request(
        provider="test",
        method="POST",
        url="https://ai.example/v1",
        max_attempts=2,
    )

    assert response.status_code == 200
    assert response.json()["ok"] == "yes"
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_ai_request_maps_429_to_rate_limit_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Rate limits should use a dedicated exception code."""

    class FakeClient:
        async def request(self, method: str, url: str, **_: object) -> FakeResponse:
            return FakeResponse(429)

    monkeypatch.setattr(ai_http, "get_http_client", lambda: FakeClient())

    with pytest.raises(AIRateLimitError) as exc_info:
        await ai_http.ai_request(
            provider="test",
            method="POST",
            url="https://ai.example/v1",
            max_attempts=1,
        )

    assert exc_info.value.code == "rate_limit_error"
    assert exc_info.value.status_code == 429


@pytest.mark.asyncio
async def test_ai_request_maps_timeout_to_network_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Timeouts should become network errors with provider context."""

    class FakeClient:
        async def request(self, method: str, url: str, **_: object) -> FakeResponse:
            raise httpx.TimeoutException("timed out")

    monkeypatch.setattr(ai_http, "get_http_client", lambda: FakeClient())

    with pytest.raises(AINetworkError) as exc_info:
        await ai_http.ai_request(
            provider="test",
            method="POST",
            url="https://ai.example/v1",
            max_attempts=1,
        )

    assert exc_info.value.code == "network_error"
    assert "test" in exc_info.value.message


@pytest.mark.asyncio
async def test_ai_request_maps_bad_gateway_to_ai_api_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Non-retryable provider failures should become AI API errors."""

    class FakeClient:
        async def request(self, method: str, url: str, **_: object) -> FakeResponse:
            return FakeResponse(400)

    monkeypatch.setattr(ai_http, "get_http_client", lambda: FakeClient())

    with pytest.raises(AIAPIError) as exc_info:
        await ai_http.ai_request(
            provider="test",
            method="POST",
            url="https://ai.example/v1",
            max_attempts=1,
        )

    assert exc_info.value.code == "ai_api_error"
    assert exc_info.value.status_code == 400


@pytest.mark.asyncio
async def test_ai_service_openrouter_uses_resilient_ai_request(
    monkeypatch: pytest.MonkeyPatch,
    isolated_store: AppStore,
) -> None:
    """OpenRouter calls should go through the resilient AI HTTP layer."""
    captured: dict[str, object] = {}

    async def fake_ai_request(**kwargs: object) -> FakeResponse:
        captured.update(kwargs)
        return FakeResponse(
            200,
            {"choices": [{"message": {"content": '{"hashtags": []}'}}]},
        )

    isolated_store.ai_tokens["openrouter_api_key"] = "sk-or-secret"
    monkeypatch.setattr(ai_service, "ai_request", fake_ai_request, raising=False)

    result = await ai_service._call_openrouter(
        "Generate tags",
        settings=AIRequestSettings(response_format="json"),
    )

    assert result == '{"hashtags": []}'
    assert captured["provider"] == "openrouter"
    assert captured["method"] == "POST"
    assert captured["url"] == "https://openrouter.ai/api/v1/chat/completions"
    json_data = captured["json_data"]
    assert isinstance(json_data, dict)
    assert json_data["model"] == OPENROUTER_BEST_FREE_MODEL
    assert json_data["response_format"] == {"type": "json_object"}


async def test_ai_service_openrouter_retries_without_response_format_on_400(
    monkeypatch: pytest.MonkeyPatch,
    isolated_store: AppStore,
) -> None:
    """AI center should not fall back when a free OpenRouter model rejects JSON mode."""
    payloads: list[dict[str, object]] = []

    async def fake_ai_request(**kwargs: object) -> FakeResponse:
        json_data = kwargs["json_data"]
        assert isinstance(json_data, dict)
        payloads.append(json_data)
        if len(payloads) == 1:
            raise AIAPIError("openrouter", "HTTP 400", status_code=400)
        return FakeResponse(
            200,
            {"choices": [{"message": {"content": '{"variants": ["ok"]}'}}]},
        )

    isolated_store.ai_tokens["openrouter_api_key"] = "sk-or-secret"
    monkeypatch.setattr(ai_service, "ai_request", fake_ai_request, raising=False)

    result = await ai_service._call_openrouter("Generate variants")

    assert result == '{"variants": ["ok"]}'
    assert len(payloads) == 2
    assert payloads[0]["response_format"] == {"type": "json_object"}
    assert "response_format" not in payloads[1]


async def test_ai_service_openrouter_retries_without_response_format_on_429(
    monkeypatch: pytest.MonkeyPatch,
    isolated_store: AppStore,
) -> None:
    """OpenRouter may return 429 for JSON mode while plain chat still works."""
    payloads: list[dict[str, object]] = []

    async def fake_ai_request(**kwargs: object) -> FakeResponse:
        json_data = kwargs["json_data"]
        assert isinstance(json_data, dict)
        payloads.append(json_data)
        if len(payloads) == 1:
            raise AIRateLimitError("openrouter", status_code=429)
        return FakeResponse(
            200,
            {"choices": [{"message": {"content": '{"variants": ["ok after 429"]}'}}]},
        )

    isolated_store.ai_tokens["openrouter_api_key"] = "sk-or-secret"
    monkeypatch.setattr(ai_service, "ai_request", fake_ai_request, raising=False)

    result = await ai_service._call_openrouter("Generate variants")

    assert result == '{"variants": ["ok after 429"]}'
    assert len(payloads) == 2
    assert payloads[0]["response_format"] == {"type": "json_object"}
    assert "response_format" not in payloads[1]


async def test_ai_service_openrouter_falls_back_to_next_free_model(
    monkeypatch: pytest.MonkeyPatch,
    isolated_store: AppStore,
) -> None:
    """AI center should try the next free OpenRouter model when one is busy."""
    models: list[str] = []

    async def fake_ai_request(**kwargs: object) -> FakeResponse:
        json_data = kwargs["json_data"]
        assert isinstance(json_data, dict)
        model = str(json_data["model"])
        models.append(model)
        if model == OPENROUTER_BEST_FREE_MODEL:
            raise AIRateLimitError("openrouter", status_code=429)
        return FakeResponse(
            200,
            {"choices": [{"message": {"content": '{"variants": ["fallback model ok"]}'}}]},
        )

    isolated_store.ai_tokens["openrouter_api_key"] = "sk-or-secret"
    monkeypatch.setattr(ai_service, "ai_request", fake_ai_request, raising=False)

    result = await ai_service._call_openrouter("Generate variants")

    assert result == '{"variants": ["fallback model ok"]}'
    assert models[0] == OPENROUTER_BEST_FREE_MODEL
    assert len(set(models)) >= 2


async def test_ai_center_generate_post_uses_openrouter_retry_instead_of_mock(
    monkeypatch: pytest.MonkeyPatch,
    isolated_store: AppStore,
) -> None:
    """AI center generation should use OpenRouter content after JSON-mode retry."""
    payloads: list[dict[str, object]] = []

    async def fake_ai_request(**kwargs: object) -> FakeResponse:
        json_data = kwargs["json_data"]
        assert isinstance(json_data, dict)
        payloads.append(json_data)
        if len(payloads) == 1:
            raise AIAPIError("openrouter", "HTTP 400", status_code=400)
        return FakeResponse(
            200,
            {"choices": [{"message": {"content": ('{"variants": ["real openrouter post"], "hashtags": ["#openrouter"], "suggested_cta": null}')}}]},
        )

    isolated_store.ai_tokens["openrouter_api_key"] = "sk-or-secret"
    monkeypatch.setattr(ai_service, "AI_MOCK", False)
    monkeypatch.setattr(ai_service, "ai_request", fake_ai_request, raising=False)

    response = await ai_service.generate_post(AIGenerationRequest(topic="OpenRouter AI center", platforms=[Platform.TELEGRAM]))

    assert response.variants == ["real openrouter post"]
    assert response.hashtags == ["#openrouter"]
    assert len(payloads) == 2
    assert "response_format" not in payloads[1]


async def test_ai_center_generate_post_uses_plain_openrouter_text_instead_of_mock(
    monkeypatch: pytest.MonkeyPatch,
    isolated_store: AppStore,
) -> None:
    """AI center should show plain OpenRouter text if the model ignores JSON output."""

    async def fake_ai_request(**_: object) -> FakeResponse:
        return FakeResponse(
            200,
            {"choices": [{"message": {"content": "Вариант 1: реальный текст OpenRouter"}}]},
        )

    isolated_store.ai_tokens["openrouter_api_key"] = "sk-or-secret"
    monkeypatch.setattr(ai_service, "AI_MOCK", False)
    monkeypatch.setattr(ai_service, "ai_request", fake_ai_request, raising=False)

    response = await ai_service.generate_post(AIGenerationRequest(topic="Plain OpenRouter", platforms=[Platform.TELEGRAM]))

    assert response.variants == ["реальный текст OpenRouter"]


@pytest.mark.asyncio
async def test_ai_service_llm_does_not_fallback_to_other_providers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The shared LLM path should stop after OpenRouter and local fallback."""

    async def fake_openrouter(_: str, **__: object) -> None:
        return None

    async def fail_provider(*_: object, **__: object) -> str:
        raise AssertionError("non-OpenRouter provider must not be called")

    monkeypatch.setattr(ai_service, "_call_openrouter", fake_openrouter)
    monkeypatch.setattr(ai_service, "_call_gemini", fail_provider)
    monkeypatch.setattr(ai_service, "_call_qwen", fail_provider)
    monkeypatch.setattr(ai_service, "_call_groq", fail_provider)

    assert await ai_service._call_llm("prompt") is None


@pytest.mark.asyncio
async def test_generate_hashtags_uses_shared_openrouter_llm(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Hashtag generation should use the same OpenRouter-only LLM path."""
    captured: dict[str, str] = {}

    async def fake_call_llm(prompt: str) -> str:
        captured["prompt"] = prompt
        return '{"hashtags": ["#socialnest", "#openrouter"]}'

    async def fail_provider(*_: object, **__: object) -> str:
        raise AssertionError("legacy provider must not be called")

    monkeypatch.setattr(ai_service, "AI_MOCK", False)
    monkeypatch.setattr(ai_service, "_call_llm", fake_call_llm)
    monkeypatch.setattr(ai_service, "_call_gemini", fail_provider)
    monkeypatch.setattr(ai_service, "_call_groq", fail_provider)

    result = await ai_service.generate_hashtags(AIHashtagsRequest(content="OpenRouter migration", platform=Platform.INSTAGRAM))

    assert result == ["#socialnest", "#openrouter"]
    assert "OpenRouter migration" in captured["prompt"]


@pytest.mark.asyncio
async def test_ai_studio_llm_uses_openrouter_only(
    monkeypatch: pytest.MonkeyPatch,
    isolated_store: AppStore,
) -> None:
    """AI Studio text generation should use OpenRouter, not Groq or Gemini."""
    captured: dict[str, object] = {}

    async def fake_ai_request(**kwargs: object) -> FakeResponse:
        captured.update(kwargs)
        return FakeResponse(200, {"choices": [{"message": {"content": "ok"}}]})

    async def fail_provider(*_: object, **__: object) -> str:
        raise AssertionError("legacy provider must not be called")

    isolated_store.ai_tokens["openrouter_api_key"] = "sk-or-secret"
    monkeypatch.setattr(ai_studio_service, "ai_request", fake_ai_request, raising=False)
    monkeypatch.setattr(ai_studio_service, "_call_groq", fail_provider)
    monkeypatch.setattr(ai_studio_service, "_call_gemini", fail_provider)

    assert await ai_studio_service._call_llm("Write a script", "system") == "ok"
    assert captured["provider"] == "openrouter"
    json_data = captured["json_data"]
    assert isinstance(json_data, dict)
    assert json_data["model"] == OPENROUTER_BEST_FREE_MODEL


def test_ai_studio_service_uses_shared_http_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """AI Studio must not allocate a separate AsyncClient."""
    fake_client = object()

    monkeypatch.setattr(
        ai_studio_service,
        "get_http_client",
        lambda: fake_client,
        raising=False,
    )

    assert ai_studio_service._get_client() is fake_client


def test_openrouter_model_candidates_are_pinned_to_best_free_model() -> None:
    """OpenRouter runtime model selection should prefer best free fallback candidates."""
    models = ai_service._openrouter_models()

    assert models[0] == OPENROUTER_BEST_FREE_MODEL
    assert len(models) > 1
    assert all(ai_service.is_free_openrouter_model(model) for model in models)


def test_openrouter_best_model_is_free() -> None:
    """The pinned OpenRouter model must stay fully free."""
    assert ai_service.is_free_openrouter_model(OPENROUTER_BEST_FREE_MODEL)


@pytest.mark.asyncio
async def test_visual_openrouter_uses_dedicated_free_vision_model(
    monkeypatch: pytest.MonkeyPatch,
    isolated_store: AppStore,
) -> None:
    """Image and photo tasks should use the dedicated free vision model."""
    captured: dict[str, object] = {}

    async def fake_ai_request(**kwargs: object) -> FakeResponse:
        captured.update(kwargs)
        return FakeResponse(200, {"choices": [{"message": {"content": "visual brief"}}]})

    isolated_store.ai_tokens["openrouter_api_key"] = "sk-or-secret"
    monkeypatch.setattr(ai_service, "ai_request", fake_ai_request, raising=False)

    result = await ai_service._call_openrouter_visual_text(
        "Describe image",
        image_data_url="data:image/jpeg;base64,abc",
    )

    assert result == "visual brief"
    json_data = captured["json_data"]
    assert isinstance(json_data, dict)
    assert json_data["model"] == OPENROUTER_VISUAL_FREE_MODEL
    user_message = json_data["messages"][1]
    assert isinstance(user_message, dict)
    content = user_message["content"]
    assert isinstance(content, list)
    assert content[0]["type"] == "text"
    assert content[1]["type"] == "image_url"
    assert content[1]["image_url"]["url"] == "data:image/jpeg;base64,abc"
