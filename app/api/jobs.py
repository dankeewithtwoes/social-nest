"""Background job status API."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from app.api.auth import get_current_user
from app.api.workspace import accessible_team_ids
from app.models.auth import User
from app.services import queue_service

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("/{job_id}")
async def get_job(job_id: str, user: User = Depends(get_current_user)) -> dict[str, Any]:
    """Return status and result for a queued job."""
    job = queue_service.get_job(job_id)
    if job is None:
        raise HTTPException(404, "Job not found")
    workspace_id = job.get("workspace_id")
    if workspace_id and workspace_id not in accessible_team_ids(user):
        raise HTTPException(403, "No access to this job")
    return job
