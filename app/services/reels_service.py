"""Text-to-reels helper service."""

from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Any

from app.config import DATA_DIR
from app.store.store import store

VIDEO_DIR = DATA_DIR / "video_editor"
LOCAL_VIDEO_PREFIX = "/api/v1/video-editor/files/"


async def create_reel(
    post_id: str,
    *,
    background_url: str | None = None,
    watermark: str | None = None,
) -> dict[str, Any]:
    """Create a lightweight reel artifact from a stored post."""
    post = store.posts.get(post_id)
    if post is None:
        raise RuntimeError("Post not found")
    VIDEO_DIR.mkdir(parents=True, exist_ok=True)
    video_path = _fake_video_path()
    cover_path = _fake_cover_path()
    scenario = _heuristic_scenario(post.content)
    return {
        "post_id": post_id,
        "video_url": f"{LOCAL_VIDEO_PREFIX}{video_path.name}",
        "cover_url": f"{LOCAL_VIDEO_PREFIX}{cover_path.name}",
        "background_url": background_url,
        "watermark": watermark,
        "scenario": scenario,
        "duration": max(6, len(scenario) * 3),
    }


def _heuristic_scenario(content: str) -> list[dict[str, Any]]:
    sentences = [
        part.strip()
        for part in re.split(r"(?<=[.!?])\s+|\n+", content)
        if part.strip()
    ]
    if not sentences:
        sentences = [content.strip() or "Social Nest"]
    return [
        {
            "scene": index + 1,
            "text": sentence[:140],
            "duration": 3,
        }
        for index, sentence in enumerate(sentences[:6])
    ]


def _fake_video_path() -> Path:
    path = VIDEO_DIR / f"reel-{uuid.uuid4().hex[:12]}.mp4"
    path.write_bytes(b"\x00\x00\x00\x18ftypmp42social-nest")
    return path


def _fake_cover_path() -> Path:
    path = VIDEO_DIR / f"reel-cover-{uuid.uuid4().hex[:12]}.png"
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
        b"\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
        b"\x00\x00\x00\nIDATx\x9cc\xf8\x0f\x00\x01\x01\x01\x00"
        b"\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    return path
