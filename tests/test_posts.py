"""Tests for post CRUD endpoints."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.models.enums import Platform
from app.store.store import AppStore


def _auth_client(client: TestClient, isolated_store: AppStore, email: str) -> None:
    """Helper to register and log in a user via the TestClient session."""
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "secret", "name": "User"},
    )
    assert resp.status_code == 200


def test_create_post(client: TestClient, isolated_store: AppStore) -> None:
    """Creating a post should succeed and return the post data."""
    _auth_client(client, isolated_store, "post@example.com")
    resp = client.post(
        "/api/v1/posts",
        json={
            "content": "Hello world",
            "platforms": ["telegram"],
            "team_id": None,
            "project_id": None,
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["content"] == "Hello world"
    assert "telegram" in data["platforms"]


def test_create_post_persists_media_attachments(
    client: TestClient,
    isolated_store: AppStore,
) -> None:
    """Uploaded media items should be saved with the created post."""
    _auth_client(client, isolated_store, "post-media@example.com")
    resp = client.post(
        "/api/v1/posts",
        json={
            "content": "Post with image",
            "platforms": ["telegram"],
            "media": [
                {
                    "id": "cover",
                    "url": "/api/v1/media/uploads/cover.png",
                    "type": "image",
                }
            ],
        },
    )

    assert resp.status_code == 201
    assert resp.json()["media"][0]["url"] == "/api/v1/media/uploads/cover.png"


def test_get_post(client: TestClient, isolated_store: AppStore) -> None:
    """Fetching a post by ID should return the correct data."""
    _auth_client(client, isolated_store, "get@example.com")
    create = client.post(
        "/api/v1/posts",
        json={"content": "Test", "platforms": ["vk"]},
    )
    post_id = create.json()["id"]
    resp = client.get(f"/api/v1/posts/{post_id}")
    assert resp.status_code == 200
    assert resp.json()["content"] == "Test"


def test_update_post(client: TestClient, isolated_store: AppStore) -> None:
    """Updating a post should persist changes."""
    _auth_client(client, isolated_store, "update@example.com")
    create = client.post(
        "/api/v1/posts",
        json={"content": "Old", "platforms": ["twitter"]},
    )
    post_id = create.json()["id"]
    resp = client.patch(
        f"/api/v1/posts/{post_id}",
        json={"content": "New"},
    )
    assert resp.status_code == 200
    assert resp.json()["content"] == "New"


def test_delete_post(client: TestClient, isolated_store: AppStore) -> None:
    """Deleting a post should remove it."""
    _auth_client(client, isolated_store, "del@example.com")
    create = client.post(
        "/api/v1/posts",
        json={"content": "Delete me", "platforms": ["facebook"]},
    )
    post_id = create.json()["id"]
    resp = client.delete(f"/api/v1/posts/{post_id}")
    assert resp.status_code == 204
    get = client.get(f"/api/v1/posts/{post_id}")
    assert get.status_code == 404


def test_import_history_reports_missing_social_connections(
    client: TestClient,
    isolated_store: AppStore,
) -> None:
    """Historical imports should tell the user exactly what to connect first."""
    _auth_client(client, isolated_store, "history-missing@example.com")

    resp = client.post(
        "/api/v1/posts/import-history",
        json={"platforms": ["telegram", "instagram"], "limit": 5},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["created"] == 0
    assert {item["platform"] for item in data["required_connections"]} == {
        "telegram",
        "instagram",
    }
    assert "Telegram" in data["required_connections"][0]["message"]
    assert data["warnings"]


def test_import_history_creates_published_youtube_posts(
    client: TestClient,
    isolated_store: AppStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Connected YouTube history should be normalized into published posts."""
    _auth_client(client, isolated_store, "history-youtube@example.com")
    isolated_store.yt_access_token = "yt-token"
    isolated_store.yt_channel_id = "channel-1"

    async def fake_list_videos(access_token: str, max_results: int = 10) -> list[dict]:
        assert access_token == "yt-token"
        assert max_results == 2
        return [
            {
                "id": {"videoId": "video-1"},
                "snippet": {
                    "title": "Launch recap",
                    "description": "What shipped this week",
                    "publishedAt": "2026-05-20T10:15:00Z",
                },
            }
        ]

    monkeypatch.setattr(
        "app.services.post_service.youtube_service.list_videos",
        fake_list_videos,
    )

    resp = client.post(
        "/api/v1/posts/import-history",
        json={"platforms": ["youtube"], "limit": 2},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["created"] == 1
    assert data["imported"][0]["status"] == "published"
    assert data["imported"][0]["platform_post_ids"]["youtube"] == "video-1"
    assert "Launch recap" in data["imported"][0]["content"]

    posts = client.get("/api/v1/posts?status=published").json()
    assert len(posts) == 1
    assert posts[0]["platforms"] == [Platform.YOUTUBE.value]


def test_upload_media_returns_attachable_media_item(
    client: TestClient,
    isolated_store: AppStore,
) -> None:
    """The post composer upload button should have a real backend endpoint."""
    _auth_client(client, isolated_store, "media-upload@example.com")

    resp = client.post(
        "/api/v1/media/upload",
        files={"file": ("cover.png", b"\x89PNG\r\n\x1a\nfake", "image/png")},
    )

    assert resp.status_code == 201
    data = resp.json()
    assert data["type"] == "image"
    assert data["url"].startswith("/api/v1/media/uploads/")
