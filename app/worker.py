"""Inline background job runner for Social Nest."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from app.services import queue_service
from app.store.store import store

logger = logging.getLogger(__name__)

JobHandler = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]


async def _progress(job_id: str, percent: int, label: str) -> None:
    queue_service.update_job(job_id, progress=percent, progress_label=label)


async def _job_video_edit(job_id: str, params: dict[str, Any]) -> dict[str, Any]:
    from app.services import video_editor_service

    await _progress(job_id, 20, "Preparing video")
    result = await video_editor_service.edit_video(
        params["video_url"],
        params.get("operations", []),
    )
    await _progress(job_id, 95, "Finalizing")
    return result


async def _job_video_concat(job_id: str, params: dict[str, Any]) -> dict[str, Any]:
    from app.services import video_editor_service

    await _progress(job_id, 20, "Joining clips")
    return await video_editor_service.concat_videos(params["video_urls"])


async def _job_video_subtitles(job_id: str, params: dict[str, Any]) -> dict[str, Any]:
    from app.services import video_editor_service

    await _progress(job_id, 20, "Creating subtitles")
    return await video_editor_service.auto_subtitles(
        params["video_url"],
        params.get("language"),
    )


async def _job_video_transcribe(job_id: str, params: dict[str, Any]) -> dict[str, Any]:
    from app.services import video_editor_service

    await _progress(job_id, 20, "Transcribing")
    return await video_editor_service.transcribe_video(
        params["video_url"],
        params.get("language"),
    )


async def _job_reels_from_post(job_id: str, params: dict[str, Any]) -> dict[str, Any]:
    from app.services import reels_service

    await _progress(job_id, 20, "Building reel")
    return await reels_service.create_reel(
        params["post_id"],
        background_url=params.get("background_url"),
        watermark=params.get("watermark"),
    )


async def _job_clipper_analyze(job_id: str, params: dict[str, Any]) -> dict[str, Any]:
    from app.services import clipper_service

    await _progress(job_id, 20, "Finding moments")
    return await clipper_service.analyze_job(
        params["video_url"],
        max_clips=int(params.get("max_clips") or 10),
    )


async def _job_clipper_render(job_id: str, params: dict[str, Any]) -> dict[str, Any]:
    from app.services import clipper_service

    await _progress(job_id, 20, "Rendering clips")
    return await clipper_service.render_job(
        params["video_url"],
        params.get("clips", []),
        watermark=params.get("watermark"),
    )


JOB_HANDLERS: dict[str, JobHandler] = {
    "video_edit": _job_video_edit,
    "video_concat": _job_video_concat,
    "video_subtitles": _job_video_subtitles,
    "video_transcribe": _job_video_transcribe,
    "reels_from_post": _job_reels_from_post,
    "text_to_reels": _job_reels_from_post,
    "clipper_analyze": _job_clipper_analyze,
    "clipper_render": _job_clipper_render,
}


async def execute_job(
    job_id: str,
    kind: str,
    params: dict[str, Any],
    workspace_id: str | None,
) -> None:
    """Execute one queued job and persist status transitions."""
    del workspace_id
    queue_service.update_job(job_id, status="running", progress=5, progress_label="Started")
    try:
        handler = JOB_HANDLERS.get(kind)
        if handler is None:
            raise RuntimeError(f"Unknown job kind: {kind}")
        result = await handler(job_id, params)
        queue_service.update_job(
            job_id,
            status="done",
            progress=100,
            progress_label="Done",
            result=result,
        )
        await store.save_async()
    except Exception as exc:
        logger.exception("Job %s (%s) failed", job_id, kind)
        queue_service.update_job(job_id, status="failed", error=str(exc))
        await store.save_async()
