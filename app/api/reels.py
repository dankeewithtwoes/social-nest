"""Reels and clipper API."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.auth import get_current_user
from app.api.workspace import ensure_post_access
from app.models.auth import User
from app.services import queue_service
from app.services.quota_service import charge_usage, require_quota
from app.store.store import store

router = APIRouter(tags=["reels"])


class ReelFromPostRequest(BaseModel):
    """Request to create a reel from a post."""

    post_id: str
    background_url: str | None = None


class ClipperAnalyzeRequest(BaseModel):
    """Request to analyze a long video for short clips."""

    video_url: str = Field(min_length=1)
    max_clips: int = Field(default=10, ge=1, le=10)


class ClipperRenderRequest(BaseModel):
    """Request to render selected clip ranges."""

    video_url: str = Field(min_length=1)
    clips: list[dict[str, Any]] = Field(default_factory=list)


@router.post("/reels/from-post")
async def create_reel_from_post(
    req: ReelFromPostRequest,
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Queue a reel generation job from a post."""
    post = ensure_post_access(user, req.post_id)
    workspace_id = post.team_id or _default_workspace_id(user)
    await require_quota(workspace_id, "video_minutes", 1)
    team = store.teams.get(workspace_id)
    watermark = "Сделано в Social Nest" if not team or team.plan == "free" else None
    job_id = await queue_service.enqueue(
        "reels_from_post",
        {"post_id": req.post_id, "background_url": req.background_url, "watermark": watermark},
        workspace_id=workspace_id,
        user_id=user.id,
    )
    await charge_usage(workspace_id, "video_minutes", 1)
    return _job_response(job_id)


@router.post("/clipper/analyze")
async def analyze_clips(
    req: ClipperAnalyzeRequest,
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Queue clip candidate analysis."""
    workspace_id = _default_workspace_id(user)
    job_id = await queue_service.enqueue(
        "clipper_analyze",
        req.model_dump(),
        workspace_id=workspace_id,
        user_id=user.id,
    )
    return _job_response(job_id)


@router.post("/clipper/render")
async def render_clips(
    req: ClipperRenderRequest,
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Queue selected clip rendering."""
    workspace_id = _default_workspace_id(user)
    await require_quota(workspace_id, "video_minutes", max(1, len(req.clips)))
    job_id = await queue_service.enqueue(
        "clipper_render",
        req.model_dump(),
        workspace_id=workspace_id,
        user_id=user.id,
    )
    await charge_usage(workspace_id, "video_minutes", max(1, len(req.clips)))
    return _job_response(job_id)


def _default_workspace_id(user: User) -> str:
    memberships = store.list_user_memberships(user.id)
    if not memberships:
        return ""
    return memberships[0].team_id


def _job_response(job_id: str) -> dict[str, Any]:
    job = queue_service.get_job(job_id) or {"status": "queued"}
    result = job.get("result") if isinstance(job, dict) else None
    payload = {"job_id": job_id, "status": job.get("status", "queued"), "result": result}
    if isinstance(result, dict):
        payload.update(result)
    return payload
