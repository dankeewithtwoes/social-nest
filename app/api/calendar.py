"""Content Calendar — visual drag-and-drop calendar for content planning."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.auth import get_current_user
from app.api.workspace import ensure_post_write, require_project_access, require_team_access
from app.models.auth import User
from app.models.enums import Platform, PostStatus
from app.models.features import CalendarEvent, CalendarMoveRequest
from app.store.store import store

router = APIRouter(prefix="/calendar", tags=["calendar"])

PLATFORM_COLORS = {
    "twitter": "#1DA1F2",
    "instagram": "#E4405F",
    "linkedin": "#0A66C2",
    "telegram": "#26A5E4",
    "facebook": "#1877F2",
    "vk": "#0077FF",
    "max": "#FF8C00",
    "youtube": "#FF0000",
}


@router.get("/events")
async def get_calendar_events(
    start: str | None = Query(None, description="YYYY-MM-DD"),
    end: str | None = Query(None, description="YYYY-MM-DD"),
    platform: Platform | None = None,
    team_id: str | None = None,
    project_id: str | None = None,
    user: User = Depends(get_current_user),
) -> Any:
    """Get posts as calendar events for a date range."""
    if project_id:
        project = require_project_access(user, project_id)
        team_id = project.team_id
    if team_id:
        require_team_access(user, team_id)
    allowed_teams = {m.team_id for m in store.list_user_memberships(user.id)}
    events: list[dict[str, Any]] = []
    for post in store.posts.values():
        if team_id and post.team_id != team_id:
            continue
        if project_id and post.project_id != project_id:
            continue
        if not team_id and post.team_id not in allowed_teams:
            continue
        dt = post.scheduled_at or post.created_at
        date_str = dt.strftime("%Y-%m-%d")
        if start and date_str < start:
            continue
        if end and date_str > end:
            continue
        if platform and platform not in post.platforms:
            continue
        color = (
            PLATFORM_COLORS.get(post.platforms[0].value, "#6366F1")
            if post.platforms
            else "#6366F1"
        )
        events.append(
            CalendarEvent(
                post_id=post.id,
                title=post.content[:50] + ("..." if len(post.content) > 50 else ""),
                date=date_str,
                time=dt.strftime("%H:%M") if post.scheduled_at else None,
                platforms=post.platforms,
                status=post.status.value,
                color=color,
            ).model_dump()
        )
    events.sort(key=lambda e: (e["date"], e["time"] or "00:00"))
    return {"events": events}


@router.get("/week")
async def get_week_view(
    start_date: str | None = Query(None, description="YYYY-MM-DD, defaults to current Monday"),
    team_id: str | None = None,
    project_id: str | None = None,
    user: User = Depends(get_current_user),
) -> Any:
    """Get a week view with posts grouped by day."""
    if project_id:
        project = require_project_access(user, project_id)
        team_id = project.team_id
    if team_id:
        require_team_access(user, team_id)
    allowed_teams = {m.team_id for m in store.list_user_memberships(user.id)}
    if start_date:
        monday = datetime.strptime(start_date, "%Y-%m-%d")
    else:
        today = datetime.now()
        monday = today - timedelta(days=today.weekday())

    days = []
    for i in range(7):
        day = monday + timedelta(days=i)
        day_str = day.strftime("%Y-%m-%d")
        day_posts = store.get_posts_for_date(day_str, team_id=team_id, project_id=project_id)
        if not team_id:
            day_posts = [p for p in day_posts if p.team_id in allowed_teams]
        days.append({
            "date": day_str,
            "day_name": day.strftime("%A"),
            "posts": [
                {
                    "id": p.id,
                    "content": p.content[:80],
                    "platforms": [pl.value for pl in p.platforms],
                    "time": p.scheduled_at.strftime("%H:%M") if p.scheduled_at else None,
                    "status": p.status.value,
                }
                for p in sorted(day_posts, key=lambda x: x.scheduled_at or x.created_at)
            ],
        })
    return {"week": days, "start_date": monday.strftime("%Y-%m-%d")}


@router.get("/month")
async def get_month_view(
    year: int | None = None,
    month: int | None = None,
    team_id: str | None = None,
    project_id: str | None = None,
    user: User = Depends(get_current_user),
) -> Any:
    """Get a month view with post counts per day."""
    if project_id:
        project = require_project_access(user, project_id)
        team_id = project.team_id
    if team_id:
        require_team_access(user, team_id)
    allowed_teams = {m.team_id for m in store.list_user_memberships(user.id)}
    now = datetime.now()
    y = year or now.year
    m = month or now.month
    prefix = f"{y:04d}-{m:02d}"

    day_counts: dict[str, list[Any]] = {}
    for post in store.posts.values():
        if team_id and post.team_id != team_id:
            continue
        if project_id and post.project_id != project_id:
            continue
        if not team_id and post.team_id not in allowed_teams:
            continue
        dt = post.scheduled_at or post.created_at
        ds = dt.strftime("%Y-%m-%d")
        if not ds.startswith(prefix):
            continue
        if ds not in day_counts:
            day_counts[ds] = []
        day_counts[ds].append({
            "id": post.id,
            "platforms": [p.value for p in post.platforms],
            "status": post.status.value,
            "time": dt.strftime("%H:%M"),
        })
    return {"year": y, "month": m, "days": day_counts}


@router.post("/move")
async def move_post(req: CalendarMoveRequest, user: User = Depends(get_current_user)) -> Any:
    """Drag-and-drop: move a post to a new date/time."""
    post = ensure_post_write(user, req.post_id)
    if post.status == PostStatus.PUBLISHED:
        raise HTTPException(400, "Cannot move a published post")

    time_str = req.new_time or "12:00"
    new_dt = datetime.strptime(f"{req.new_date} {time_str}", "%Y-%m-%d %H:%M")
    store.update_post(req.post_id, scheduled_at=new_dt, status=PostStatus.SCHEDULED)
    return {"ok": True, "new_scheduled_at": new_dt.isoformat()}


@router.get("/export")
async def export_calendar(
    start: str = Query(..., description="YYYY-MM-DD"),
    end: str = Query(..., description="YYYY-MM-DD"),
    format: str = Query("csv", description="csv or json"),
    team_id: str | None = None,
    project_id: str | None = None,
    user: User = Depends(get_current_user),
) -> Any:
    """Export calendar data as CSV or JSON."""
    if project_id:
        project = require_project_access(user, project_id)
        team_id = project.team_id
    if team_id:
        require_team_access(user, team_id)
    allowed_teams = {m.team_id for m in store.list_user_memberships(user.id)}
    events = []
    for post in store.posts.values():
        if team_id and post.team_id != team_id:
            continue
        if project_id and post.project_id != project_id:
            continue
        if not team_id and post.team_id not in allowed_teams:
            continue
        dt = post.scheduled_at or post.created_at
        ds = dt.strftime("%Y-%m-%d")
        if ds < start or ds > end:
            continue
        events.append({
            "date": ds,
            "time": dt.strftime("%H:%M"),
            "content": post.content,
            "platforms": ",".join(p.value for p in post.platforms),
            "status": post.status.value,
        })
    if format == "csv":
        lines = ["date,time,content,platforms,status"]
        for e in events:
            content_escaped = e["content"].replace('"', '""')
            lines.append(f'{e["date"]},{e["time"]},"{content_escaped}",{e["platforms"]},{e["status"]}')
        return {"csv": "\n".join(lines)}
    return {"events": events}
