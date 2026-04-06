from __future__ import annotations

from fastapi import APIRouter, Query

from app.services import scheduler_service

router = APIRouter(prefix="/scheduler", tags=["Scheduler"])


@router.get("/calendar")
async def get_calendar(year: int = Query(...), month: int = Query(..., ge=1, le=12)):
    """Get calendar view with scheduled posts for a given month.

    Returns dict with date keys and lists of post summaries.
    """
    return scheduler_service.get_calendar_data(year, month)


@router.get("/week")
async def get_week_view(start_date: str = Query(..., description="YYYY-MM-DD")):
    """Get week view starting from a specific date.

    Returns 7 days with scheduled post summaries.
    """
    return scheduler_service.get_week_view(start_date)


@router.post("/check")
async def check_and_publish():
    """Manually trigger check for scheduled posts to publish.

    The scheduler runs automatically every 30 seconds,
    but this endpoint allows manual triggering.
    """
    published = await scheduler_service.check_scheduled_posts()
    return {
        "published_count": len(published),
        "published_ids": published,
    }
