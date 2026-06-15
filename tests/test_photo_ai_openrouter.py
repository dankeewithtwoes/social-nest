"""Tests for OpenRouter-backed photo AI helpers."""

from __future__ import annotations

import pytest
from PIL import Image

from app.services import photo_ai_service
from app.store.store import AppStore


@pytest.mark.asyncio
async def test_photo_alt_text_sends_image_to_openrouter_visual_model(
    monkeypatch: pytest.MonkeyPatch,
    isolated_store: AppStore,
) -> None:
    """Photo alt text should send image input to the dedicated vision model."""
    captured: dict[str, str | None] = {}

    async def fake_visual_call(
        prompt: str,
        *,
        image_data_url: str | None = None,
        request_type: str = "profile_analysis",
    ) -> str:
        captured["prompt"] = prompt
        captured["image_data_url"] = image_data_url
        captured["request_type"] = request_type
        return "Alt text from image"

    isolated_store.ai_tokens["openrouter_api_key"] = "sk-or-secret"
    monkeypatch.setattr(photo_ai_service, "_call_openrouter_visual_text", fake_visual_call)

    image = Image.new("RGB", (32, 24), (220, 40, 90))
    result = await photo_ai_service.ai_alt_text(image, language="en")

    assert result == "Alt text from image"
    assert captured["image_data_url"] is not None
    assert captured["image_data_url"].startswith("data:image/jpeg;base64,")
    assert captured["request_type"] == "profile_analysis"
