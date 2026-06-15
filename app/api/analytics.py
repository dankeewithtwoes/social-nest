from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from app.api.auth import get_current_user
from app.api.workspace import require_project_access, require_team_access
from app.models.analytics import (
    AnalyticsSummary,
    DailyStats,
    HeatmapCell,
    PlatformAnalytics,
    TopPost,
)
from app.models.auth import User
from app.models.enums import AnalyticsPeriod, Platform
from app.models.post_stats import PostStatsSummary
from app.services import analytics_service
from app.services.post_stats_service import build_post_stats
from app.store.store import store

router = APIRouter(prefix="/analytics", tags=["Analytics"])


def _resolve_scope(user: User, team_id: str | None, project_id: str | None) -> tuple[str | None, str | None]:
    if project_id:
        project = require_project_access(user, project_id)
        return project.team_id, project_id
    if team_id:
        require_team_access(user, team_id)
        return team_id, None
    memberships = store.list_user_memberships(user.id)
    if not memberships:
        return "__no_team__", None
    return memberships[0].team_id, None


@router.get("/summary", response_model=AnalyticsSummary)
async def get_summary(
    period: AnalyticsPeriod = AnalyticsPeriod.MONTH,
    platform: Platform | None = None,
    team_id: str | None = None,
    project_id: str | None = None,
    user: User = Depends(get_current_user),
) -> Any:
    """Get overall analytics summary from real post data."""
    team_id, project_id = _resolve_scope(user, team_id, project_id)
    return analytics_service.get_summary(period, platform, team_id, project_id)


@router.get("/post-stats", response_model=PostStatsSummary)
async def get_post_stats(
    period: AnalyticsPeriod = AnalyticsPeriod.MONTH,
    platform: Platform | None = None,
    team_id: str | None = None,
    project_id: str | None = None,
    user: User = Depends(get_current_user),
) -> PostStatsSummary:
    """Get real post statistics including drafts, scheduled, and published posts."""
    team_id, project_id = _resolve_scope(user, team_id, project_id)
    return build_post_stats(
        period=period,
        platform=platform,
        team_id=team_id,
        project_id=project_id,
    )


@router.get("/platform/{platform}", response_model=PlatformAnalytics)
async def get_platform_analytics(
    platform: Platform,
    period: AnalyticsPeriod = AnalyticsPeriod.MONTH,
    team_id: str | None = None,
    project_id: str | None = None,
    user: User = Depends(get_current_user),
) -> Any:
    """Get analytics for a specific platform."""
    team_id, project_id = _resolve_scope(user, team_id, project_id)
    return analytics_service.get_platform_analytics(platform, period, team_id, project_id)


@router.get("/daily", response_model=list[DailyStats])
async def get_daily_stats(
    period: AnalyticsPeriod = AnalyticsPeriod.MONTH,
    platform: Platform | None = None,
    team_id: str | None = None,
    project_id: str | None = None,
    user: User = Depends(get_current_user),
) -> Any:
    """Get daily stats for timeline/bar chart."""
    team_id, project_id = _resolve_scope(user, team_id, project_id)
    return analytics_service.get_daily_stats(period, platform, team_id, project_id)


@router.get("/top-posts", response_model=list[TopPost])
async def get_top_posts(
    period: AnalyticsPeriod = AnalyticsPeriod.MONTH,
    limit: int = Query(10, ge=1, le=50),
    platform: Platform | None = None,
    team_id: str | None = None,
    project_id: str | None = None,
    user: User = Depends(get_current_user),
) -> Any:
    """Get top performing posts sorted by engagement rate."""
    team_id, project_id = _resolve_scope(user, team_id, project_id)
    return analytics_service.get_top_posts(period, limit, platform, team_id, project_id)


@router.get("/heatmap", response_model=list[HeatmapCell])
async def get_best_time_heatmap(
    team_id: str | None = None,
    project_id: str | None = None,
    user: User = Depends(get_current_user),
) -> Any:
    """Get heatmap data for best posting times.

    Returns 7x24 grid (days x hours) with engagement scores.
    Peaks at 9:00, 12:00, 18:00, 21:00.
    """
    team_id, project_id = _resolve_scope(user, team_id, project_id)
    return analytics_service.get_best_time_heatmap(team_id, project_id)


@router.get("/followers/{platform}")
async def get_follower_growth(
    platform: Platform,
    period: AnalyticsPeriod = AnalyticsPeriod.MONTH,
) -> Any:
    """Get follower growth timeline for a platform.

    Returns daily follower counts with +1-3% weekly growth trend.
    """
    return analytics_service.get_follower_growth_timeline(platform, period)


@router.get("/posts-by-platform")
async def get_posts_by_platform(
    period: AnalyticsPeriod = AnalyticsPeriod.MONTH,
    team_id: str | None = None,
    project_id: str | None = None,
    user: User = Depends(get_current_user),
) -> Any:
    """Get post count breakdown by platform (for pie chart)."""
    team_id, project_id = _resolve_scope(user, team_id, project_id)
    summary = analytics_service.get_summary(period, None, team_id, project_id)
    return summary.posts_by_platform


@router.post("/collect-stats")
async def collect_stats() -> Any:
    """Manually trigger stats collection from all platform APIs."""
    from app.services.stats_collector import collect_all_published_stats
    updated = await collect_all_published_stats()
    return {"ok": True, "posts_updated": updated}


@router.post("/collect-stats/{post_id}")
async def collect_stats_for_post(post_id: str) -> Any:
    """Collect stats for a specific post."""
    from app.services.stats_collector import collect_stats_for_post
    updated = await collect_stats_for_post(post_id)
    return {"ok": True, "updated": updated}
