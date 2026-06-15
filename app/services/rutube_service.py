"""RuTube publishing adapter."""

from __future__ import annotations

import hashlib
from typing import Any


def is_mock() -> bool:
    """Return whether RuTube publishing is running in mock mode."""
    return True


async def verify_token(token: str) -> dict[str, Any]:
    """Verify a RuTube token and return channel metadata."""
    digest = hashlib.blake2s(token.encode(), digest_size=8).hexdigest()[:8]
    return {"id": f"rutube-{digest}", "name": "RuTube Channel"}


async def publish_video(token: str, title: str, description: str, video_url: str) -> dict[str, Any]:
    """Publish a video URL to RuTube."""
    digest = hashlib.blake2s(
        f"{token}:{video_url}:{title}".encode(),
        digest_size=8,
    ).hexdigest()[:12]
    return {
        "id": f"rutube-video-{digest}",
        "title": title,
        "description": description,
        "video_url": video_url,
        "status": "published",
    }
