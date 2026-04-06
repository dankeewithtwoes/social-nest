from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from .enums import AnalyticsPeriod, Platform


class TimeSlot(BaseModel):
    day_of_week: int  # 0=Mon, 6=Sun
    hour: int  # 0-23
    score: float  # 0.0-1.0


class AnalyticsSummary(BaseModel):
    total_posts: int = 0
    total_likes: int = 0
    total_comments: int = 0
    total_shares: int = 0
    total_views: int = 0
    avg_engagement_rate: float = 0.0
    follower_count: dict[str, int] = Field(default_factory=dict)
    follower_growth: dict[str, int] = Field(default_factory=dict)
    posts_by_platform: dict[str, int] = Field(default_factory=dict)
    best_posting_times: list[TimeSlot] = Field(default_factory=list)


class PlatformAnalytics(BaseModel):
    platform: Platform
    total_posts: int = 0
    total_likes: int = 0
    total_comments: int = 0
    total_shares: int = 0
    total_views: int = 0
    avg_engagement_rate: float = 0.0
    follower_count: int = 0
    follower_growth: int = 0


class DailyStats(BaseModel):
    date: str
    posts_count: int = 0
    likes: int = 0
    comments: int = 0
    shares: int = 0
    views: int = 0


class TopPost(BaseModel):
    post_id: str
    content: str
    platform: Platform
    likes: int = 0
    comments: int = 0
    shares: int = 0
    engagement_rate: float = 0.0


class HeatmapCell(BaseModel):
    day_of_week: int
    hour: int
    value: float


class AnalyticsFilter(BaseModel):
    period: AnalyticsPeriod = AnalyticsPeriod.MONTH
    platform: Optional[Platform] = None
