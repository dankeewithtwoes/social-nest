"""Security-specific tests for Social Nest."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.store.store import AppStore


def test_ai_images_path_traversal_blocked(client: TestClient, isolated_store: AppStore) -> None:
    """Path traversal attempts in ai-images file serving should return 400."""
    resp = client.get("/api/v1/ai-images/file/../../../etc/passwd")
    assert resp.status_code in (400, 404)


def test_ai_studio_path_traversal_blocked(client: TestClient, isolated_store: AppStore) -> None:
    """Path traversal attempts in ai-studio file serving should return 400."""
    resp = client.get("/api/v1/ai-studio/files/images/../../../etc/passwd")
    assert resp.status_code in (400, 404)


def test_n8n_file_serving_rejects_path_traversal(client: TestClient, isolated_store: AppStore) -> None:
    """n8n public file endpoints should reject path traversal attempts."""
    resp = client.get("/api/v1/n8n/files/video/../../../etc/passwd")
    assert resp.status_code in (400, 404)


def test_biolink_preview_escapes_xss(isolated_store: AppStore) -> None:
    """Bio page preview must escape user content to prevent XSS."""
    import asyncio

    from app.api.biolink import preview_page
    from app.models.features import BioPage

    isolated_store.bio_pages["123"] = BioPage(
        id="123",
        username="testuser",
        title="<script>alert(1)</script>",
        bio="<img src=x onerror=alert(1)>",
    )
    result = asyncio.run(preview_page("123"))
    html = result["html"]
    assert "<script>" not in html
    assert "<img" not in html
    assert "&lt;script&gt;" in html
    assert "&lt;img" in html
