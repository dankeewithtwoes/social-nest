"""Tests for integrated growth and media tools."""

from __future__ import annotations

import io
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from app.store.store import AppStore


def _auth_client(client: TestClient, email: str = "growth@example.com") -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "secret", "name": "Growth User"},
    )
    assert response.status_code == 200


def _png_bytes() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (32, 24), "#4f46e5").save(buffer, format="PNG")
    return buffer.getvalue()


def test_growth_routes_are_auth_protected(client: TestClient) -> None:
    """New growth tools should be registered under the protected API router."""
    response = client.get("/api/v1/brand-voice/profile")

    assert response.status_code == 401
    assert response.json()["code"] == "auth_error"


def test_risk_check_detects_local_compliance_signals(
    client: TestClient,
    isolated_store: AppStore,
) -> None:
    """Risk check should work without external AI and report actionable issues."""
    _auth_client(client, "risk@example.com")

    response = client.post(
        "/api/v1/risk-check",
        json={
            "content": "Лучший в мире курс! Скидка по ссылке bit.ly/demo без erid.",
            "platforms": ["telegram"],
        },
    )

    assert response.status_code == 200
    data = response.json()
    categories = {issue["category"] for issue in data["issues"]}
    assert data["score"] < 100
    assert {"ad_marking", "links", "superlatives"} <= categories


def test_brand_voice_analyze_persists_profile(
    client: TestClient,
    isolated_store: AppStore,
) -> None:
    """Brand voice analysis should persist a reusable profile in the JSON store."""
    _auth_client(client, "voice@example.com")

    response = client.post(
        "/api/v1/brand-voice/analyze",
        json={
            "samples": [
                "Мы объясняем сложное простыми словами. Без паники, с примерами.",
                "Каждый запуск разбираем честно: что сработало, что стоит улучшить.",
                "Сохраняйте чеклист и возвращайтесь к нему перед публикацией.",
            ]
        },
    )

    assert response.status_code == 200
    profile = response.json()["profile"]
    assert profile["posts_analyzed"] == 3
    assert isolated_store.brand_voice_profile["posts_analyzed"] == 3


def test_photo_editor_smart_crop_all_returns_generated_files(
    client: TestClient,
    isolated_store: AppStore,
) -> None:
    """Smart crop should create real edited image artifacts for platform presets."""
    _auth_client(client, "crop@example.com")
    upload = client.post(
        "/api/v1/media/upload",
        files={"file": ("cover.png", _png_bytes(), "image/png")},
    )
    assert upload.status_code == 201

    response = client.post(
        "/api/v1/photo-editor/smart-crop-all",
        json={"image_url": upload.json()["url"], "operations": []},
    )

    assert response.status_code == 200
    results = response.json()["results"]
    assert len(results) >= 3
    assert all(item["edited_url"].startswith("/api/v1/media/uploads/") for item in results)


def test_video_editor_capabilities_route_is_registered(
    client: TestClient,
    isolated_store: AppStore,
) -> None:
    """Video editor capabilities should expose available operations and engine state."""
    _auth_client(client, "video@example.com")

    response = client.get("/api/v1/video-editor/capabilities")

    assert response.status_code == 200
    data = response.json()
    assert data["engine"] == "ffmpeg"
    assert isinstance(data["ffmpeg_available"], bool)
    assert {"trim", "subtitles", "to_gif"} <= {item["id"] for item in data["operations"]}


def test_frontend_exposes_integrated_media_tools() -> None:
    """The plain frontend should expose new tools while keeping old result bindings."""
    html = Path("frontend/app.html").read_text(encoding="utf-8")

    for expected in (
        "page==='videoeditor'",
        "runRiskCheck",
        "photoRemoveBg",
        "photoAltText",
        "photoSmartCropAll",
        "photoEdit.lastEditedUrl",
        "photoEdit.resultUrl",
        "/video-editor/edit",
    ):
        assert expected in html
