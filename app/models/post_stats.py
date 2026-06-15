"""Pydantic models for real post statistics."""

from __future__ import annotations

from pydantic import BaseModel, Field


class PostStatsTotals(BaseModel):
    """High-level content counters across stored posts."""

    posts: int = 0
    drafts: int = 0
    scheduled: int = 0
    published: int = 0
    failed: int = 0
    ai_generated: int = 0
    media_items: int = 0
    posts_with_analytics: int = 0


class PostEngagementStats(BaseModel):
    """Aggregated engagement metrics from post analytics rows."""

    likes: int = 0
    comments: int = 0
    shares: int = 0
    views: int = 0
    engagement_rate: float = 0.0


class PlatformPostStats(PostEngagementStats):
    """Per-platform post counts and engagement."""

    posts: int = 0
    drafts: int = 0
    scheduled: int = 0
    published: int = 0
    failed: int = 0
    ai_generated: int = 0


class DailyPostStats(BaseModel):
    """Daily content counters for charts."""

    date: str
    posts: int = 0
    drafts: int = 0
    scheduled: int = 0
    published: int = 0
    failed: int = 0
    likes: int = 0
    comments: int = 0
    shares: int = 0
    views: int = 0


class TopPostStats(BaseModel):
    """Top post row sorted by real engagement."""

    post_id: str
    content: str
    status: str
    platforms: list[str] = Field(default_factory=list)
    likes: int = 0
    comments: int = 0
    shares: int = 0
    views: int = 0
    engagement_rate: float = 0.0
    created_at: str
    published_at: str | None = None


class PostStatsSummary(BaseModel):
    """Reusable post statistics payload for analytics and owner admin."""

    totals: PostStatsTotals = Field(default_factory=PostStatsTotals)
    by_status: dict[str, int] = Field(default_factory=dict)
    by_platform: dict[str, PlatformPostStats] = Field(default_factory=dict)
    by_day: list[DailyPostStats] = Field(default_factory=list)
    engagement: PostEngagementStats = Field(default_factory=PostEngagementStats)
    top_posts: list[TopPostStats] = Field(default_factory=list)
