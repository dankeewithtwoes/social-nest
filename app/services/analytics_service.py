"""Analytics service — uses real data from published posts in the store."""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from typing import Any

from app.models.analytics import (
    AnalyticsSummary,
    DailyStats,
    HeatmapCell,
    PlatformAnalytics,
    TimeSlot,
    TopPost,
)
from app.models.enums import AnalyticsPeriod, Platform, PostStatus
from app.store import store
from app.utils.date_utils import format_date, get_period_range


def _get_published_posts_in_period(
    period: AnalyticsPeriod,
    platform: Platform | None = None,
    team_id: str | None = None,
    project_id: str | None = None,
) -> Any:
    """Get published posts within the given period, optionally filtered by platform."""
    start, end = get_period_range(period.value)
    result = []
    for post in store.list_posts():
        if post.status != PostStatus.PUBLISHED:
            continue
        pub = post.published_at or post.created_at
        if pub < start or pub > end:
            continue
        if platform and platform not in post.platforms:
            continue
        if team_id and post.team_id != team_id:
            continue
        if project_id and post.project_id != project_id:
            continue
        result.append(post)
    return result


def get_summary(
    period: AnalyticsPeriod = AnalyticsPeriod.MONTH,
    platform: Platform | None = None,
    team_id: str | None = None,
    project_id: str | None = None,
) -> AnalyticsSummary:
    """Build analytics summary from real post data."""
    posts = _get_published_posts_in_period(period, platform, team_id, project_id)

    total_likes = 0
    total_comments = 0
    total_shares = 0
    total_views = 0
    posts_by_platform: dict[str, int] = defaultdict(int)

    for post in posts:
        for pl in post.platforms:
            posts_by_platform[pl.value] += 1
        for a in post.analytics:
            if platform and a.platform != platform:
                continue
            total_likes += a.likes
            total_comments += a.comments
            total_shares += a.shares
            total_views += (a.views or 0)

    total_engagement = total_likes + total_comments + total_shares
    avg_er = round(total_engagement / max(total_views, 1) * 100, 2) if total_views else 0.0

    best_times = _compute_best_times(posts)

    return AnalyticsSummary(
        total_posts=len(posts),
        total_likes=total_likes,
        total_comments=total_comments,
        total_shares=total_shares,
        total_views=total_views,
        avg_engagement_rate=avg_er,
        follower_count={},
        follower_growth={},
        posts_by_platform=dict(posts_by_platform),
        best_posting_times=best_times,
    )


def get_platform_analytics(
    platform: Platform,
    period: AnalyticsPeriod = AnalyticsPeriod.MONTH,
    team_id: str | None = None,
    project_id: str | None = None,
) -> PlatformAnalytics:
    """Get analytics for a specific platform from real data."""
    posts = _get_published_posts_in_period(period, platform, team_id, project_id)

    total_likes = 0
    total_comments = 0
    total_shares = 0
    total_views = 0

    for post in posts:
        for a in post.analytics:
            if a.platform != platform:
                continue
            total_likes += a.likes
            total_comments += a.comments
            total_shares += a.shares
            total_views += (a.views or 0)

    total_engagement = total_likes + total_comments + total_shares
    avg_er = round(total_engagement / max(total_views, 1) * 100, 2) if total_views else 0.0

    return PlatformAnalytics(
        platform=platform,
        total_posts=len(posts),
        total_likes=total_likes,
        total_comments=total_comments,
        total_shares=total_shares,
        total_views=total_views,
        avg_engagement_rate=avg_er,
        follower_count=0,
        follower_growth=0,
    )


def get_daily_stats(
    period: AnalyticsPeriod = AnalyticsPeriod.MONTH,
    platform: Platform | None = None,
    team_id: str | None = None,
    project_id: str | None = None,
) -> list[DailyStats]:
    """Aggregate real post analytics by day."""
    start, end = get_period_range(period.value)
    posts = _get_published_posts_in_period(period, platform, team_id, project_id)

    # Build daily buckets
    daily: dict[str, DailyStats] = {}
    current = start
    while current <= end:
        d = format_date(current)
        daily[d] = DailyStats(date=d)
        current += timedelta(days=1)

    for post in posts:
        pub = post.published_at or post.created_at
        date_key = format_date(pub)
        if date_key not in daily:
            continue
        ds = daily[date_key]
        ds.posts_count += 1
        for a in post.analytics:
            if platform and a.platform != platform:
                continue
            ds.likes += a.likes
            ds.comments += a.comments
            ds.shares += a.shares
            ds.views += (a.views or 0)

    return sorted(daily.values(), key=lambda d: d.date)


def get_top_posts(
    period: AnalyticsPeriod = AnalyticsPeriod.MONTH,
    limit: int = 10,
    platform: Platform | None = None,
    team_id: str | None = None,
    project_id: str | None = None,
) -> list[TopPost]:
    """Return top posts by engagement from real data."""
    posts = _get_published_posts_in_period(period, platform, team_id, project_id)
    top: list[TopPost] = []

    for post in posts:
        for a in post.analytics:
            if platform and a.platform != platform:
                continue
            top.append(
                TopPost(
                    post_id=post.id,
                    content=post.content[:100],
                    platform=a.platform,
                    likes=a.likes,
                    comments=a.comments,
                    shares=a.shares,
                    engagement_rate=a.engagement_rate,
                )
            )

    top.sort(key=lambda p: p.engagement_rate, reverse=True)
    return top[:limit]


def get_best_time_heatmap(
    team_id: str | None = None,
    project_id: str | None = None,
) -> list[HeatmapCell]:
    """Build heatmap from real publishing times and engagement data.

    Groups posts by (day_of_week, hour) and averages engagement rate.
    """
    # Collect engagement by (day, hour) from all published posts
    bucket: dict[tuple[int, int], list[float]] = defaultdict(list)

    for post in store.list_posts():
        if post.status != PostStatus.PUBLISHED:
            continue
        if team_id and post.team_id != team_id:
            continue
        if project_id and post.project_id != project_id:
            continue
        pub = post.published_at or post.created_at
        dow = pub.weekday()  # 0=Mon
        hour = pub.hour

        for a in post.analytics:
            bucket[(dow, hour)].append(a.engagement_rate)

    # Compute max for normalization
    averages: dict[tuple[int, int], float] = {}
    for key, rates in bucket.items():
        averages[key] = sum(rates) / len(rates)
    max_val = max(averages.values()) if averages else 1.0

    cells: list[HeatmapCell] = []
    for day in range(7):
        for hour in range(24):
            avg = averages.get((day, hour), 0.0)
            value = round(avg / max_val, 2) if max_val > 0 else 0.0
            cells.append(HeatmapCell(day_of_week=day, hour=hour, value=value))

    return cells


def get_follower_growth_timeline(
    platform: Platform,
    period: AnalyticsPeriod = AnalyticsPeriod.MONTH,
) -> list[dict[str, Any]]:
    """Follower growth — not available without platform API integration.

    Returns empty list. Can be extended to store follower snapshots.
    """
    return []


def _compute_best_times(posts: Any) -> list[TimeSlot]:
    """Compute best posting times from real engagement data."""
    bucket: dict[tuple[int, int], list[float]] = defaultdict(list)

    for post in posts:
        pub = post.published_at or post.created_at
        dow = pub.weekday()
        hour = pub.hour
        for a in post.analytics:
            bucket[(dow, hour)].append(a.engagement_rate)

    slots = []
    for (day, hour), rates in bucket.items():
        avg = sum(rates) / len(rates)
        slots.append(TimeSlot(day_of_week=day, hour=hour, score=round(avg, 2)))

    slots.sort(key=lambda s: s.score, reverse=True)
    return slots[:10]
