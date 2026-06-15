"""Regression tests for product controls that must not be inert."""

from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from PIL import Image

from app.models.enums import Platform
from app.models.features import InboxMessage, WebhookEvent
from app.store.store import AppStore


def _auth_client(client: TestClient, email: str) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "secret", "name": "Owner"},
    )
    assert response.status_code == 200


def _png_bytes(color: tuple[int, int, int] = (25, 90, 150)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (160, 90), color).save(buffer, format="PNG")
    return buffer.getvalue()


def test_rss_check_fetches_and_parses_real_feed(
    client: TestClient,
    isolated_store: AppStore,
    monkeypatch,
) -> None:
    """The RSS check button should fetch the configured feed URL."""
    _auth_client(client, "rss-real@example.com")

    class FakeResponse:
        text = """<?xml version="1.0"?>
        <rss version="2.0"><channel>
          <title>Social Nest Lab</title>
          <item>
            <title>Real launch note</title>
            <link>https://example.com/launch</link>
            <description>Release-ready RSS item</description>
            <pubDate>Sat, 30 May 2026 10:00:00 GMT</pubDate>
          </item>
        </channel></rss>"""

        def raise_for_status(self) -> None:
            return None

    class FakeClient:
        async def get(self, url: str, **_: Any) -> FakeResponse:
            assert url == "https://example.com/feed.xml"
            return FakeResponse()

    monkeypatch.setattr("app.api.rss.get_http_client", lambda: FakeClient())
    feed = client.post(
        "/api/v1/rss/feeds",
        json={"url": "https://example.com/feed.xml", "platforms": ["telegram"]},
    )
    assert feed.status_code == 200

    response = client.post(f"/api/v1/rss/feeds/{feed.json()['id']}/check")

    assert response.status_code == 200
    data = response.json()
    assert data["feed_title"] == "Social Nest Lab"
    assert data["entries"][0]["title"] == "Real launch note"
    assert data["entries"][0]["link"] == "https://example.com/launch"
    assert "note" not in data


def test_webhook_test_sends_real_http_delivery(
    client: TestClient,
    isolated_store: AppStore,
    monkeypatch,
) -> None:
    """The webhook Test button should POST a signed test payload."""
    _auth_client(client, "webhook-real@example.com")
    deliveries: list[dict[str, Any]] = []

    class FakeResponse:
        status_code = 202
        text = "accepted"

    class FakeClient:
        async def post(
            self,
            url: str,
            *,
            json: dict[str, Any],
            headers: dict[str, str],
        ) -> FakeResponse:
            deliveries.append({"url": url, "json": json, "headers": headers})
            return FakeResponse()

    monkeypatch.setattr("app.api.integrations.get_http_client", lambda: FakeClient())
    hook = client.post(
        "/api/v1/integrations/webhooks",
        json={
            "name": "Release hook",
            "url": "https://hooks.example.com/socialnest",
            "events": [WebhookEvent.POST_CREATED.value],
        },
    )
    assert hook.status_code == 200

    response = client.post(f"/api/v1/integrations/webhooks/{hook.json()['id']}/test")

    assert response.status_code == 200
    data = response.json()
    assert data["ok"] is True
    assert data["delivery"]["status_code"] == 202
    assert deliveries[0]["url"] == "https://hooks.example.com/socialnest"
    assert deliveries[0]["json"]["event"] == "test"
    assert "X-Social-Nest-Signature" in deliveries[0]["headers"]
    assert isolated_store.webhooks[hook.json()["id"]].trigger_count == 1


def test_watermark_apply_generates_downloadable_image(
    client: TestClient,
    isolated_store: AppStore,
    monkeypatch,
    tmp_path: Path,
) -> None:
    """Watermark controls should produce a new served image file."""
    _auth_client(client, "watermark-real@example.com")
    upload_dir = tmp_path / "uploads"
    monkeypatch.setattr("app.api.media.UPLOAD_DIR", upload_dir)

    upload = client.post(
        "/api/v1/media/upload",
        files={"file": ("cover.png", _png_bytes(), "image/png")},
    )
    assert upload.status_code == 201
    original_url = upload.json()["url"]
    preset = client.post(
        "/api/v1/watermark/presets",
        json={"name": "Owner mark", "type": "text", "text": "Social Nest"},
    )
    assert preset.status_code == 200

    response = client.post(
        "/api/v1/watermark/apply",
        json={"image_url": original_url, "preset_id": preset.json()["id"]},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["watermarked_url"] != original_url
    file_response = client.get(data["watermarked_url"])
    assert file_response.status_code == 200
    assert file_response.content.startswith(b"\x89PNG")


def test_photo_editor_generates_edited_image(
    client: TestClient,
    isolated_store: AppStore,
    monkeypatch,
    tmp_path: Path,
) -> None:
    """The photo editor Apply button should create a new image artifact."""
    _auth_client(client, "photo-real@example.com")
    upload_dir = tmp_path / "uploads"
    monkeypatch.setattr("app.api.media.UPLOAD_DIR", upload_dir)

    upload = client.post(
        "/api/v1/media/upload",
        files={"file": ("cover.png", _png_bytes(), "image/png")},
    )
    assert upload.status_code == 201
    original_url = upload.json()["url"]

    response = client.post(
        "/api/v1/photo-editor/edit",
        json={
            "image_url": original_url,
            "operations": [{"type": "filter", "params": {"name": "sepia"}}],
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["edited_url"] != original_url
    assert data["operations_applied"] == ["filter:sepia"]
    file_response = client.get(data["edited_url"])
    assert file_response.status_code == 200
    assert file_response.content.startswith(b"\x89PNG")


def test_report_generation_creates_downloadable_pdf(
    client: TestClient,
    isolated_store: AppStore,
) -> None:
    """Generated analytics reports should have a real PDF download."""
    _auth_client(client, "report-real@example.com")
    config = client.post(
        "/api/v1/reports/configs",
        json={
            "name": "Owner monthly",
            "company_name": "Social Nest",
            "platforms": ["telegram"],
            "period_days": 30,
        },
    )
    assert config.status_code == 200

    generated = client.post(f"/api/v1/reports/generate/{config.json()['id']}")

    assert generated.status_code == 200
    file_url = generated.json()["report"]["file_url"]
    assert file_url.startswith("/api/v1/reports/download/")
    download = client.get(file_url)
    assert download.status_code == 200
    assert download.headers["content-type"].startswith("application/pdf")
    assert download.content.startswith(b"%PDF")


def test_inbox_reply_is_saved_without_faking_platform_delivery(
    client: TestClient,
    isolated_store: AppStore,
) -> None:
    """Inbox replies should be honest when a platform send API is not connected."""
    _auth_client(client, "inbox-real@example.com")
    message = InboxMessage(
        id="msg-1",
        platform=Platform.INSTAGRAM,
        type="comment",
        author="@reader",
        text="Can I get details?",
    )
    isolated_store.inbox_messages[message.id] = message

    response = client.post(
        "/api/v1/inbox/reply",
        json={"message_id": message.id, "text": "Yes, details are coming."},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["ok"] is True
    assert data["delivered"] is False
    assert data["requires_connection"]["platform"] == "instagram"
    assert "Meta Graph API" in data["requires_connection"]["message"]
    assert "note" not in data
    assert isolated_store.inbox_messages[message.id].replied is True


def test_mentions_check_reports_demo_mode_requirements(
    client: TestClient,
    isolated_store: AppStore,
) -> None:
    """Mention checks should not pretend demo mentions came from real APIs."""
    _auth_client(client, "mentions-real@example.com")
    keyword = client.post(
        "/api/v1/mentions/keywords",
        json={"keyword": "Social Nest", "platforms": ["twitter"]},
    )
    assert keyword.status_code == 200

    response = client.post("/api/v1/mentions/check")

    assert response.status_code == 200
    data = response.json()
    assert data["demo_seeded"] is True
    assert data["new_mentions"] > 0
    assert data["requires_connection"][0]["platform"] == "twitter"
    assert "official search/listening APIs" in data["requires_connection"][0]["message"]
    assert "note" not in data


def test_calendar_week_uses_current_user_workspace_scope(
    client: TestClient,
    isolated_store: AppStore,
) -> None:
    """Calendar week should not crash when no explicit team is selected."""
    _auth_client(client, "calendar-real@example.com")
    created = client.post(
        "/api/v1/posts",
        json={
            "content": "Calendar post",
            "platforms": ["telegram"],
            "schedule_at": datetime.now().isoformat(),
        },
    )
    assert created.status_code == 201

    response = client.get("/api/v1/calendar/week")

    assert response.status_code == 200
    assert "week" in response.json()
