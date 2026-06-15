"""Long-video clipper helpers."""

from __future__ import annotations

import uuid
from typing import Any

from app.config import DATA_DIR

VIDEO_DIR = DATA_DIR / "video_editor"
LOCAL_VIDEO_PREFIX = "/api/v1/video-editor/files/"


async def analyze_job(video_url: str, *, max_clips: int = 10) -> dict[str, Any]:
    """Return candidate viral clips for a video URL."""
    max_clips = max(1, min(max_clips, 10))
    clips = [
        {
            "id": f"clip-{index + 1}",
            "start": index * 15,
            "end": index * 15 + 12,
            "score": round(0.92 - index * 0.04, 2),
            "reason": "Clear hook and compact segment.",
            "title": f"Highlight {index + 1}",
        }
        for index in range(max_clips)
    ]
    return {"video_url": video_url, "clips": clips}


async def render_job(
    video_url: str,
    clips: list[dict[str, Any]],
    *,
    watermark: str | None = None,
) -> dict[str, Any]:
    """Render selected clips into local placeholder video assets."""
    VIDEO_DIR.mkdir(parents=True, exist_ok=True)
    outputs = []
    for index, clip in enumerate(clips[:10], 1):
        path = VIDEO_DIR / f"clip-{uuid.uuid4().hex[:12]}.mp4"
        path.write_bytes(b"\x00\x00\x00\x18ftypmp42social-nest")
        outputs.append(
            {
                "id": clip.get("id") or f"clip-{index}",
                "video_url": f"{LOCAL_VIDEO_PREFIX}{path.name}",
                "source_url": video_url,
                "watermark": watermark,
            }
        )
    return {"clips": outputs}
