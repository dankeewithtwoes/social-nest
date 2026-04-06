from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Query

from app.models.analytics import (
    AnalyticsSummary,
    DailyStats,
    HeatmapCell,
    PlatformAnalytics,
    TopPost,
)
from app.models.enums import AnalyticsPeriod, Platform
from app.services import analytics_service

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get("/summary", response_model=AnalyticsSummary)
async def get_summary(
    period: AnalyticsPeriod = AnalyticsPeriod.MONTH,
    platform: Optional[Platform] = None,
):
    """Get overall analytics summary from real post data."""
    return analytics_service.get_summary(period, platform)


@router.get("/platform/{platform}", response_model=PlatformAnalytics)
async def get_platform_analytics(
    platform: Platform,
    period: AnalyticsPeriod = AnalyticsPeriod.MONTH,
):
    """Get analytics for a specific platform."""
    return analytics_service.get_platform_analytics(platform, period)


@router.get("/daily", response_model=list[DailyStats])
async def get_daily_stats(
    period: AnalyticsPeriod = AnalyticsPeriod.MONTH,
    platform: Optional[Platform] = None,
):
    """Get daily stats for timeline/bar chart."""
    return analytics_service.get_daily_stats(period, platform)


@router.get("/top-posts", response_model=list[TopPost])
async def get_top_posts(
    period: AnalyticsPeriod = AnalyticsPeriod.MONTH,
    limit: int = Query(10, ge=1, le=50),
    platform: Optional[Platform] = None,
):
    """Get top performing posts sorted by engagement rate."""
    return analytics_service.get_top_posts(period, limit, platform)


@router.get("/heatmap", response_model=list[HeatmapCell])
async def get_best_time_heatmap():
    """Get heatmap data for best posting times.

    Returns 7x24 grid (days x hours) with engagement scores.
    Peaks at 9:00, 12:00, 18:00, 21:00.
    """
    return analytics_service.get_best_time_heatmap()


@router.get("/followers/{platform}")
async def get_follower_growth(
    platform: Platform,
    period: AnalyticsPeriod = AnalyticsPeriod.MONTH,
):
    """Get follower growth timeline for a platform.

    Returns daily follower counts with +1-3% weekly growth trend.
    """
    return analytics_service.get_follower_growth_timeline(platform, period)


@router.get("/posts-by-platform")
async def get_posts_by_platform(period: AnalyticsPeriod = AnalyticsPeriod.MONTH):
    """Get post count breakdown by platform (for pie chart)."""
    summary = analytics_service.get_summary(period)
    return summary.posts_by_platform


@router.post("/collect-stats")
async def collect_stats():
    """Manually trigger stats collection from all platform APIs."""
    from app.services.stats_collector import collect_all_published_stats
    updated = await collect_all_published_stats()
    return {"ok": True, "posts_updated": updated}


@router.post("/collect-stats/{post_id}")
async def collect_stats_for_post(post_id: str):
    """Collect stats for a specific post."""
    from app.services.stats_collector import collect_stats_for_post
    updated = await collect_stats_for_post(post_id)
    return {"ok": True, "updated": updated}
