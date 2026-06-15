"""Scheduler service — checks for scheduled posts and publishes them.

Uses APScheduler for periodic checks. In production, this would be
a proper job queue (Celery, etc.).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any

from app.config import SCHEDULER_INTERVAL_SEC
from app.models.enums import PostStatus
from app.services.post_service import simulate_publish
from app.store import store

logger = logging.getLogger(__name__)

_scheduler_running = False
_yt_refresh_counter = 0  # refresh every ~30 min (60 iterations * 30s)
_stats_counter = 0  # collect stats every ~5 min (10 iterations * 30s)
YT_REFRESH_EVERY = 60
STATS_COLLECT_EVERY = 10


async def _auto_refresh_youtube_token() -> None:
    """Refresh YouTube access token if a refresh token is stored."""
    if not store.yt_refresh_token:
        return
    try:
        from app.services import youtube_service
        refreshed = await youtube_service.refresh_token(store.yt_refresh_token)
        if "access_token" in refreshed:
            store.yt_access_token = refreshed["access_token"]
            await store.save_async()
            logger.info("YouTube token auto-refreshed")
        else:
            logger.warning("YouTube token refresh failed: %s", refreshed.get("error"))
    except Exception as e:
        logger.error("YouTube auto-refresh error: %s", e)


async def check_scheduled_posts() -> list[str]:
    """Check and publish posts whose scheduled time has passed.

    Returns list of published post IDs.
    """
    now = datetime.now()
    published_ids: list[str] = []

    scheduled = store.get_scheduled_posts()
    due_posts = [p for p in scheduled if p.scheduled_at and p.scheduled_at <= now]

    if due_posts:
        for p in due_posts:
            logger.info("Publishing scheduled post %s", p.id)
        await asyncio.gather(*(simulate_publish(p) for p in due_posts))
        published_ids = [p.id for p in due_posts]

    return published_ids


async def scheduler_loop() -> None:
    """Background loop that checks scheduled posts every 30 seconds."""
    global _scheduler_running
    _scheduler_running = True
    logger.info("Scheduler started")

    global _yt_refresh_counter, _stats_counter
    while _scheduler_running:
        try:
            published = await check_scheduled_posts()
            if published:
                logger.info("Published %d scheduled posts: %s", len(published), published)
        except Exception as e:
            logger.error("Scheduler error: %s", e)

        # Auto-refresh YouTube token periodically
        _yt_refresh_counter += 1
        if _yt_refresh_counter >= YT_REFRESH_EVERY:
            _yt_refresh_counter = 0
            try:
                await _auto_refresh_youtube_token()
            except Exception as e:
                logger.error("YouTube refresh in scheduler: %s", e)

        # Collect real stats from platform APIs periodically
        _stats_counter += 1
        if _stats_counter >= STATS_COLLECT_EVERY:
            _stats_counter = 0
            try:
                from app.services.stats_collector import collect_all_published_stats
                updated = await collect_all_published_stats()
                if updated:
                    logger.info("Stats collected for %d posts", updated)
            except Exception as e:
                logger.error("Stats collection in scheduler: %s", e)

        await asyncio.sleep(SCHEDULER_INTERVAL_SEC)


def stop_scheduler() -> None:
    """Stop the scheduler loop."""
    global _scheduler_running
    _scheduler_running = False
    logger.info("Scheduler stopped")


def _post_summary(post: Any) -> dict[str, Any]:
    """Build a compact post dict for calendar/week views."""
    return {
        "id": post.id,
        "content": post.content[:80],
        "platforms": [p.value for p in post.platforms],
        "time": post.scheduled_at.strftime("%H:%M"),
    }


def get_calendar_data(
    year: int,
    month: int,
    *,
    team_id: str | None = None,
    project_id: str | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Get scheduled posts grouped by date for calendar view."""
    calendar: dict[str, list[dict[str, Any]]] = {}

    for post in store.list_posts(status=PostStatus.SCHEDULED, team_id=team_id, project_id=project_id):
        if not post.scheduled_at:
            continue
        if post.scheduled_at.year == year and post.scheduled_at.month == month:
            date_key = post.scheduled_at.strftime("%Y-%m-%d")
            calendar.setdefault(date_key, []).append(_post_summary(post))

    return calendar


def get_week_view(
    start_date: str,
    *,
    team_id: str | None = None,
    project_id: str | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Get scheduled posts for a 7-day period starting from start_date."""
    from datetime import timedelta

    from app.utils.date_utils import get_dates_in_range

    try:
        start = datetime.strptime(start_date, "%Y-%m-%d")
    except ValueError:
        start = datetime.now()
    end = start + timedelta(days=6)
    dates = get_dates_in_range(start, end)

    week: dict[str, list[dict[str, Any]]] = {d: [] for d in dates}

    for post in store.list_posts(status=PostStatus.SCHEDULED, team_id=team_id, project_id=project_id):
        if not post.scheduled_at:
            continue
        date_key = post.scheduled_at.strftime("%Y-%m-%d")
        if date_key in week:
            week[date_key].append(_post_summary(post))

    return week
