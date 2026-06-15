"""Reusable aggregation for real post statistics."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import UTC, datetime

from app.models.enums import AnalyticsPeriod, Platform, PostStatus
from app.models.post import Post, PostAnalytics
from app.models.post_stats import (
    DailyPostStats,
    PlatformPostStats,
    PostEngagementStats,
    PostStatsSummary,
    PostStatsTotals,
    TopPostStats,
)
from app.store.store import store
from app.utils.date_utils import format_date, get_period_range


def _as_utc_naive(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


def _post_stats_date(post: Post) -> datetime:
    return _as_utc_naive(post.created_at)


def _published_iso(post: Post) -> str | None:
    if not post.published_at:
        return None
    return _as_utc_naive(post.published_at).isoformat()


def _empty_platform_stats() -> PlatformPostStats:
    return PlatformPostStats()


def _status_bucket(status: PostStatus) -> str:
    if status == PostStatus.DRAFT:
        return "drafts"
    if status == PostStatus.SCHEDULED:
        return "scheduled"
    if status == PostStatus.PUBLISHED:
        return "published"
    return "failed"


def _filtered_posts(
    *,
    period: AnalyticsPeriod,
    platform: Platform | None,
    team_id: str | None,
    project_id: str | None,
) -> list[Post]:
    start, end = get_period_range(period.value)
    start = _as_utc_naive(start)
    end = _as_utc_naive(end)
    posts: list[Post] = []
    for post in store.list_posts():
        stats_date = _post_stats_date(post)
        if stats_date < start or stats_date > end:
            continue
        if platform and platform not in post.platforms:
            continue
        if team_id and post.team_id != team_id:
            continue
        if project_id and post.project_id != project_id:
            continue
        posts.append(post)
    return posts


def _engagement_for_post(
    post: Post,
    platform: Platform | None = None,
) -> PostEngagementStats:
    likes = comments = shares = views = 0
    for item in post.analytics:
        if platform and item.platform != platform:
            continue
        likes += item.likes
        comments += item.comments
        shares += item.shares
        views += item.views or item.reached_audience or 0
    total = likes + comments + shares
    rate = round(total / views * 100, 2) if views else 0.0
    return PostEngagementStats(
        likes=likes,
        comments=comments,
        shares=shares,
        views=views,
        engagement_rate=rate,
    )


def _add_engagement(target: PostEngagementStats, source: PostEngagementStats) -> None:
    target.likes += source.likes
    target.comments += source.comments
    target.shares += source.shares
    target.views += source.views


def _finalize_engagement(target: PostEngagementStats) -> None:
    total = target.likes + target.comments + target.shares
    target.engagement_rate = round(total / target.views * 100, 2) if target.views else 0.0


def _increment_platform(
    rows: defaultdict[str, PlatformPostStats],
    post: Post,
    analytics_by_platform: dict[Platform, list[PostAnalytics]],
) -> None:
    for platform in post.platforms:
        row = rows[platform.value]
        row.posts += 1
        setattr(row, _status_bucket(post.status), getattr(row, _status_bucket(post.status)) + 1)
        if post.ai_generated:
            row.ai_generated += 1
        for item in analytics_by_platform.get(platform, []):
            row.likes += item.likes
            row.comments += item.comments
            row.shares += item.shares
            row.views += item.views or item.reached_audience or 0


def _daily_row(day: str) -> DailyPostStats:
    return DailyPostStats(date=day)


def _top_post_row(post: Post) -> TopPostStats:
    engagement = _engagement_for_post(post)
    return TopPostStats(
        post_id=post.id,
        content=post.content[:120],
        status=post.status.value,
        platforms=[platform.value for platform in post.platforms],
        likes=engagement.likes,
        comments=engagement.comments,
        shares=engagement.shares,
        views=engagement.views,
        engagement_rate=engagement.engagement_rate,
        created_at=_as_utc_naive(post.created_at).isoformat(),
        published_at=_published_iso(post),
    )


def build_post_stats(
    *,
    period: AnalyticsPeriod = AnalyticsPeriod.ALL,
    platform: Platform | None = None,
    team_id: str | None = None,
    project_id: str | None = None,
) -> PostStatsSummary:
    """Build real content statistics from stored posts.

    Args:
        period: Created-at period filter.
        platform: Optional platform filter.
        team_id: Optional team scope.
        project_id: Optional project scope.

    Returns:
        A normalized statistics payload for frontend dashboards and admin views.
    """
    posts = _filtered_posts(
        period=period,
        platform=platform,
        team_id=team_id,
        project_id=project_id,
    )
    totals = PostStatsTotals(posts=len(posts))
    by_status = Counter(post.status.value for post in posts)
    by_platform: defaultdict[str, PlatformPostStats] = defaultdict(_empty_platform_stats)
    by_day: defaultdict[str, DailyPostStats] = defaultdict(lambda: _daily_row(""))
    engagement = PostEngagementStats()

    for post in posts:
        bucket = _status_bucket(post.status)
        setattr(totals, bucket, getattr(totals, bucket) + 1)
        if post.ai_generated:
            totals.ai_generated += 1
        totals.media_items += len(post.media)
        if post.analytics:
            totals.posts_with_analytics += 1

        analytics_by_platform: dict[Platform, list[PostAnalytics]] = defaultdict(list)
        for item in post.analytics:
            analytics_by_platform[item.platform].append(item)
        _increment_platform(by_platform, post, analytics_by_platform)

        day = format_date(_post_stats_date(post))
        if not by_day[day].date:
            by_day[day].date = day
        daily = by_day[day]
        daily.posts += 1
        setattr(daily, bucket, getattr(daily, bucket) + 1)

        post_engagement = _engagement_for_post(post, platform)
        _add_engagement(engagement, post_engagement)
        daily.likes += post_engagement.likes
        daily.comments += post_engagement.comments
        daily.shares += post_engagement.shares
        daily.views += post_engagement.views

    _finalize_engagement(engagement)
    for row in by_platform.values():
        _finalize_engagement(row)

    top_posts = sorted(
        [_top_post_row(post) for post in posts],
        key=lambda row: (row.engagement_rate, row.likes + row.comments + row.shares),
        reverse=True,
    )[:10]

    return PostStatsSummary(
        totals=totals,
        by_status=dict(by_status),
        by_platform=dict(sorted(by_platform.items())),
        by_day=sorted(by_day.values(), key=lambda row: row.date)[-90:],
        engagement=engagement,
        top_posts=top_posts,
    )
