"""Video editor API."""

from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.api.auth import get_current_user
from app.api.workspace import accessible_team_ids, require_team_access
from app.models.auth import User
from app.models.features import (
    CreateSubtitlePresetRequest,
    SaveVideoProjectRequest,
    SubtitlePreset,
    VideoProject,
)
from app.services import queue_service
from app.services import video_editor_service as service
from app.store.store import store

router = APIRouter(prefix="/video-editor", tags=["video-editor"])


class VideoEditRequest(BaseModel):
    """Request to apply video operations."""

    video_url: str = Field(min_length=1)
    operations: list[dict[str, Any]] = Field(default_factory=list, max_length=20)


class VideoConcatRequest(BaseModel):
    """Request to concatenate public or remote videos."""

    video_urls: list[str] = Field(min_length=2, max_length=20)


class VideoSubtitlesRequest(BaseModel):
    """Request to create automatic subtitles for a video."""

    video_url: str = Field(min_length=1)
    language: str | None = Field(default=None, max_length=12)


def _default_workspace_id(user: User) -> str:
    memberships = store.list_user_memberships(user.id)
    if not memberships:
        raise HTTPException(404, "Workspace not found")
    return memberships[0].team_id


def _job_response(job_id: str) -> dict[str, Any]:
    job = queue_service.get_job(job_id) or {"status": "queued"}
    result = job.get("result") if isinstance(job, dict) else None
    payload = {"job_id": job_id, "status": "queued", "result": result}
    if isinstance(result, dict):
        payload.update(result)
    return payload


def _default_tracks() -> list[dict[str, Any]]:
    return [
        {"id": "video", "kind": "video", "clips": []},
        {"id": "audio", "kind": "audio", "clips": []},
        {"id": "text", "kind": "text", "clips": []},
        {"id": "subtitle", "kind": "subtitle", "clips": []},
    ]


@router.get("/capabilities")
async def get_video_editor_capabilities() -> dict[str, Any]:
    """Return available video editing operations."""
    return service.capabilities()


@router.post("/upload")
async def upload_video(file: UploadFile = File(...)) -> dict[str, Any]:
    """Upload a video file for editing."""
    suffix = ""
    if file.filename:
        suffix = Path(file.filename).suffix
    try:
        path = await service.save_upload(await file.read(), suffix or ".mp4")
        return {
            "url": service.public_url(path),
            "filename": path.name,
            "duration": await service.probe_duration(path),
        }
    except service.VideoEditorError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/subtitle-presets")
async def create_subtitle_preset(req: CreateSubtitlePresetRequest) -> dict[str, Any]:
    """Create a subtitle style preset."""
    preset = SubtitlePreset(id=uuid.uuid4().hex[:12], **req.model_dump())
    store.subtitle_presets[preset.id] = preset
    await store.save_async()
    return {**preset.model_dump(mode="json"), "force_style": preset.force_style()}


@router.get("/subtitle-presets")
async def list_subtitle_presets() -> dict[str, Any]:
    """List subtitle style presets."""
    presets = [
        {**preset.model_dump(mode="json"), "force_style": preset.force_style()}
        for preset in store.subtitle_presets.values()
    ]
    presets.sort(key=lambda item: item["created_at"], reverse=True)
    return {"presets": presets}


@router.delete("/subtitle-presets/{preset_id}")
async def delete_subtitle_preset(preset_id: str) -> dict[str, Any]:
    """Delete a subtitle style preset."""
    if store.subtitle_presets.pop(preset_id, None) is None:
        raise HTTPException(404, "Subtitle preset not found")
    await store.save_async()
    return {"ok": True}


@router.post("/projects")
async def create_project(
    req: SaveVideoProjectRequest,
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Create a timeline video project."""
    workspace_id = _default_workspace_id(user)
    project = VideoProject(
        id=uuid.uuid4().hex[:12],
        workspace_id=workspace_id,
        name=req.name or "New video project",
        aspect=req.aspect or "9:16",
        tracks=req.tracks or _default_tracks(),
        subtitle_style=req.subtitle_style or {},
    )
    store.video_projects[project.id] = project
    await store.save_async()
    return project.model_dump(mode="json")


@router.get("/projects")
async def list_projects(user: User = Depends(get_current_user)) -> dict[str, Any]:
    """List timeline video projects accessible to the current user."""
    allowed = accessible_team_ids(user)
    projects = [
        project.model_dump(mode="json")
        for project in store.video_projects.values()
        if project.workspace_id in allowed
    ]
    projects.sort(key=lambda item: item["updated_at"], reverse=True)
    return {"projects": projects}


@router.get("/projects/{project_id}")
async def get_project(project_id: str, user: User = Depends(get_current_user)) -> dict[str, Any]:
    """Return one timeline video project."""
    project = store.video_projects.get(project_id)
    if project is None:
        raise HTTPException(404, "Video project not found")
    require_team_access(user, project.workspace_id)
    return project.model_dump(mode="json")


@router.put("/projects/{project_id}")
async def update_project(
    project_id: str,
    req: SaveVideoProjectRequest,
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Update a timeline video project."""
    project = store.video_projects.get(project_id)
    if project is None:
        raise HTTPException(404, "Video project not found")
    require_team_access(user, project.workspace_id)
    for key, value in req.model_dump(exclude_none=True).items():
        setattr(project, key, value)
    project.updated_at = datetime.now()
    await store.save_async()
    return project.model_dump(mode="json")


@router.get("/stock-music")
async def list_stock_music() -> dict[str, Any]:
    """List built-in stock music tracks."""
    return {"tracks": service.stock_music_tracks()}


@router.get("/stock-music/{filename}")
async def get_stock_music(filename: str) -> FileResponse:
    """Serve a built-in stock music track."""
    try:
        return FileResponse(service.resolve_stock_music_file(filename), media_type="audio/wav")
    except FileNotFoundError as exc:
        raise HTTPException(404, "Stock music file not found") from exc
    except service.VideoEditorError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/edit")
async def edit_video(
    req: VideoEditRequest,
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Queue trim, caption, filter, or gif operations."""
    workspace_id = _default_workspace_id(user)
    job_id = await queue_service.enqueue(
        "video_edit",
        req.model_dump(),
        workspace_id=workspace_id,
        user_id=user.id,
    )
    return _job_response(job_id)


@router.post("/concat")
async def concat_videos(
    req: VideoConcatRequest,
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Queue video concatenation."""
    workspace_id = _default_workspace_id(user)
    job_id = await queue_service.enqueue(
        "video_concat",
        req.model_dump(),
        workspace_id=workspace_id,
        user_id=user.id,
    )
    return _job_response(job_id)


@router.post("/auto-subtitles")
async def auto_subtitles(
    req: VideoSubtitlesRequest,
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Queue speech transcription and subtitle rendering."""
    workspace_id = _default_workspace_id(user)
    job_id = await queue_service.enqueue(
        "video_subtitles",
        req.model_dump(),
        workspace_id=workspace_id,
        user_id=user.id,
    )
    return _job_response(job_id)


@router.post("/transcribe")
async def transcribe_video(
    req: VideoSubtitlesRequest,
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Queue video transcription without subtitle rendering."""
    workspace_id = _default_workspace_id(user)
    job_id = await queue_service.enqueue(
        "video_transcribe",
        req.model_dump(),
        workspace_id=workspace_id,
        user_id=user.id,
    )
    return _job_response(job_id)


@router.get("/files/{filename}")
async def get_video_file(filename: str) -> FileResponse:
    """Serve a generated video file safely."""
    try:
        path = service.resolve_video_file(filename)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Video file not found") from exc
    except service.VideoEditorError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return FileResponse(path)
