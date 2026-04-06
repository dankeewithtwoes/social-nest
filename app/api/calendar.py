"""Content Calendar — visual drag-and-drop calendar for content planning."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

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
    start: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end: Optional[str] = Query(None, description="YYYY-MM-DD"),
    platform: Optional[Platform] = None,
):
    """Get posts as calendar events for a date range."""
    events: list[dict] = []
    for post in store.posts.values():
        dt = post.scheduled_at or post.created_at
        date_str = dt.strftime("%Y-%m-%d")
        if start and date_str < start:
            continue
        if end and date_str > end:
            continue
        if platform and platform not in post.platforms:
            continue
        color = PLATFORM_COLORS.get(post.platforms[0].value, "#6366F1") if post.platforms else "#6366F1"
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
    start_date: Optional[str] = Query(None, description="YYYY-MM-DD, defaults to current Monday"),
):
    """Get a week view with posts grouped by day."""
    if start_date:
        monday = datetime.strptime(start_date, "%Y-%m-%d")
    else:
        today = datetime.now()
        monday = today - timedelta(days=today.weekday())

    days = []
    for i in range(7):
        day = monday + timedelta(days=i)
        day_str = day.strftime("%Y-%m-%d")
        day_posts = store.get_posts_for_date(day_str)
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
    year: Optional[int] = None,
    month: Optional[int] = None,
):
    """Get a month view with post counts per day."""
    now = datetime.now()
    y = year or now.year
    m = month or now.month
    prefix = f"{y:04d}-{m:02d}"

    day_counts: dict[str, list] = {}
    for post in store.posts.values():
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
async def move_post(req: CalendarMoveRequest):
    """Drag-and-drop: move a post to a new date/time."""
    post = store.get_post(req.post_id)
    if not post:
        raise HTTPException(404, "Post not found")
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
):
    """Export calendar data as CSV or JSON."""
    events = []
    for post in store.posts.values():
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
