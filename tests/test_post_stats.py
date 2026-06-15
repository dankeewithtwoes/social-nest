"""Tests for real post statistics aggregation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.models.enums import Platform, PostStatus
from app.models.post import PostAnalytics
from app.store.store import AppStore


def _register(client: TestClient, email: str) -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "secret123", "name": "User"},
    )
    assert response.status_code == 200
    return response.json()


def test_analytics_post_stats_uses_real_store_posts(
    client: TestClient,
    isolated_store: AppStore,
) -> None:
    """Workspace post stats should include drafts, scheduled posts, and engagement."""
    _register(client, "stats@example.com")
    now = datetime.now(UTC).replace(tzinfo=None)

    draft_response = client.post(
        "/api/v1/posts",
        json={"content": "Draft post", "platforms": [Platform.TELEGRAM.value]},
    )
    assert draft_response.status_code == 201
    draft = isolated_store.posts[draft_response.json()["id"]]
    draft.created_at = now - timedelta(days=2)
    scheduled_response = client.post(
        "/api/v1/posts",
        json={
            "content": "Scheduled post",
            "platforms": [Platform.TELEGRAM.value, Platform.VK.value],
            "schedule_at": (now + timedelta(hours=3)).isoformat(),
        },
    )
    assert scheduled_response.status_code == 201
    published_response = client.post(
        "/api/v1/posts",
        json={"content": "Published post", "platforms": [Platform.VK.value]},
    )
    assert published_response.status_code == 201
    published = isolated_store.posts[published_response.json()["id"]]
    published.status = PostStatus.PUBLISHED
    published.published_at = now - timedelta(hours=5)
    published.analytics = [
        PostAnalytics(
            platform=Platform.VK,
            likes=10,
            comments=4,
            shares=1,
            views=150,
            engagement_rate=10.0,
        )
    ]

    response = client.get("/api/v1/analytics/post-stats?period=30d")

    assert response.status_code == 200
    data = response.json()
    assert data["totals"]["posts"] == 3
    assert data["totals"]["drafts"] == 1
    assert data["totals"]["scheduled"] == 1
    assert data["totals"]["published"] == 1
    assert data["by_status"]["draft"] == 1
    assert data["by_platform"]["telegram"]["posts"] == 2
    assert data["by_platform"]["vk"]["published"] == 1
    assert data["engagement"]["likes"] == 10
    assert data["top_posts"][0]["post_id"] == published.id
