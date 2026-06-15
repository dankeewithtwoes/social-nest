from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from app.api.auth import get_current_user
from app.api.workspace import require_project_access, require_team_access
from app.models.auth import User
from app.services import scheduler_service
from app.store.store import store

router = APIRouter(prefix="/scheduler", tags=["Scheduler"])


@router.get("/calendar")
async def get_calendar(
    year: int = Query(...),
    month: int = Query(..., ge=1, le=12),
    team_id: str | None = None,
    project_id: str | None = None,
    user: User = Depends(get_current_user),
) -> Any:
    """Get calendar view with scheduled posts for a given month.

    Returns dict with date keys and lists of post summaries.
    """
    if project_id:
        project = require_project_access(user, project_id)
        team_id = project.team_id
    if team_id:
        require_team_access(user, team_id)
    else:
        memberships = store.list_user_memberships(user.id)
        team_id = memberships[0].team_id if memberships else "__no_team__"
    return scheduler_service.get_calendar_data(year, month, team_id=team_id, project_id=project_id)


@router.get("/week")
async def get_week_view(
    start_date: str = Query(..., description="YYYY-MM-DD"),
    team_id: str | None = None,
    project_id: str | None = None,
    user: User = Depends(get_current_user),
) -> Any:
    """Get week view starting from a specific date.

    Returns 7 days with scheduled post summaries.
    """
    if project_id:
        project = require_project_access(user, project_id)
        team_id = project.team_id
    if team_id:
        require_team_access(user, team_id)
    else:
        memberships = store.list_user_memberships(user.id)
        team_id = memberships[0].team_id if memberships else "__no_team__"
    return scheduler_service.get_week_view(start_date, team_id=team_id, project_id=project_id)


@router.post("/check")
async def check_and_publish() -> Any:
    """Manually trigger check for scheduled posts to publish.

    The scheduler runs automatically every 30 seconds,
    but this endpoint allows manual triggering.
    """
    published = await scheduler_service.check_scheduled_posts()
    return {
        "published_count": len(published),
        "published_ids": published,
    }
