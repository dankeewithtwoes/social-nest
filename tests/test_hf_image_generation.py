"""Tests for Hugging Face image generation paths."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from app.api import ai_images
from app.constants.huggingface_models import HF_IMAGE_GENERATION_MODEL, HF_IMAGE_PROVIDER
from app.models.ai_studio import (
    AvatarStyle,
    GeneratedAsset,
    StudioAvatarRequest,
    StudioImageRequest,
)
from app.models.features import ImageStyle
from app.services import ai_studio_service
from app.store.store import AppStore


class FakeImageResponse:
    """Minimal image response for mocked HF calls."""

    status_code = 200
    headers = {"content-type": "image/png"}
    content = b"fake-png"

    def json(self) -> dict[str, Any]:
        """Return an empty JSON body for compatibility."""
        return {}


async def test_ai_image_endpoint_generator_uses_hf_flux_when_token_is_set(
    isolated_store: AppStore,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The standalone image generator should call HF FLUX with a stored token."""
    captured: dict[str, Any] = {}
    isolated_store.ai_tokens["hf_api_token"] = "hf_secret"

    async def fake_ai_request(**kwargs: Any) -> FakeImageResponse:
        captured.update(kwargs)
        return FakeImageResponse()

    monkeypatch.setattr(ai_images, "_IMAGES_DIR", tmp_path)
    monkeypatch.setattr(ai_images, "ai_request", fake_ai_request)

    url = await ai_images._generate_with_hf_flux(
        "product dashboard hero",
        ImageStyle.MINIMALIST,
        1080,
        1080,
    )

    assert url is not None
    assert captured["provider"] == HF_IMAGE_PROVIDER
    assert captured["url"].endswith(f"/{HF_IMAGE_GENERATION_MODEL}")
    assert captured["headers"]["Authorization"] == "Bearer hf_secret"
    assert captured["json_data"]["parameters"]["width"] == 1024
    assert captured["json_data"]["parameters"]["height"] == 1024

    filename = url.rsplit("/", 1)[-1]
    assert (tmp_path / filename).read_bytes() == b"fake-png"


async def test_ai_studio_image_uses_hf_flux_when_token_is_set(
    isolated_store: AppStore,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """AI Studio image assets should use HF FLUX before placeholder fallback."""
    captured: dict[str, Any] = {}
    isolated_store.ai_tokens["hf_api_token"] = "hf_secret"

    async def fake_ai_request(**kwargs: Any) -> FakeImageResponse:
        captured.update(kwargs)
        return FakeImageResponse()

    monkeypatch.setattr(ai_studio_service, "STUDIO_DIR", tmp_path)
    (tmp_path / "images").mkdir()
    (tmp_path / "avatars").mkdir()
    monkeypatch.setattr(ai_studio_service, "ai_request", fake_ai_request)
    monkeypatch.setattr(ai_studio_service, "AI_MOCK", False)

    asset = await ai_studio_service.generate_image(StudioImageRequest(prompt="city launch", style="cinematic", width=1080, height=1080))

    assert isinstance(asset, GeneratedAsset)
    assert asset.url is not None
    assert asset.content == "Generated with black-forest-labs/FLUX.1-schnell via Hugging Face."
    assert captured["provider"] == HF_IMAGE_PROVIDER
    assert captured["json_data"]["inputs"].startswith("city launch")

    filename = asset.url.rsplit("/", 1)[-1]
    assert (tmp_path / "images" / filename).read_bytes() == b"fake-png"


async def test_ai_studio_avatar_uses_hf_flux_when_token_is_set(
    isolated_store: AppStore,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """AI Studio avatar assets should use the same HF image provider."""
    captured: dict[str, Any] = {}
    isolated_store.ai_tokens["hf_api_token"] = "hf_secret"

    async def fake_ai_request(**kwargs: Any) -> FakeImageResponse:
        captured.update(kwargs)
        return FakeImageResponse()

    monkeypatch.setattr(ai_studio_service, "STUDIO_DIR", tmp_path)
    (tmp_path / "avatars").mkdir()
    monkeypatch.setattr(ai_studio_service, "ai_request", fake_ai_request)
    monkeypatch.setattr(ai_studio_service, "AI_MOCK", False)

    asset = await ai_studio_service.generate_avatar(StudioAvatarRequest(description="friendly presenter", style=AvatarStyle.BUSINESS))

    assert asset.url is not None
    assert asset.content == "Generated with black-forest-labs/FLUX.1-schnell via Hugging Face."
    assert captured["provider"] == HF_IMAGE_PROVIDER
    assert "friendly presenter" in captured["json_data"]["inputs"]

    filename = asset.url.rsplit("/", 1)[-1]
    assert (tmp_path / "avatars" / filename).read_bytes() == b"fake-png"
