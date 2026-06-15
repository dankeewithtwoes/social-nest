from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from .enums import (
    FBPostType,
    LIPostType,
    MAXPostType,
    MediaType,
    Platform,
    PostStatus,
    TGPostType,
    VKPostType,
    YTPostType,
)


class MediaItem(BaseModel):
    id: str
    url: str
    type: MediaType = MediaType.IMAGE
    thumbnail_url: str | None = None


class PostAnalytics(BaseModel):
    platform: Platform
    likes: int = 0
    comments: int = 0
    shares: int = 0
    views: int | None = None
    engagement_rate: float = 0.0
    reached_audience: int | None = None
    fetched_at: datetime | None = None  # when stats were last fetched from API


class Post(BaseModel):
    id: str
    content: str
    platforms: list[Platform]
    media: list[MediaItem] = Field(default_factory=list)
    canva_design_id: str | None = None
    status: PostStatus = PostStatus.DRAFT
    scheduled_at: datetime | None = None
    published_at: datetime | None = None
    created_at: datetime = Field(default_factory=datetime.now)
    analytics: list[PostAnalytics] = Field(default_factory=list)
    # Example: {"vk": "123_456", "twitter": "17283..."}
    platform_post_ids: dict[str, str] = Field(default_factory=dict)
    analytics_updated_at: datetime | None = None
    template_id: str | None = None
    ai_generated: bool = False
    vk_post_type: VKPostType = VKPostType.WALL_OWN
    vk_community_id: int | None = None
    vk_photo_url: str | None = None
    vk_video_link: str | None = None
    tg_post_type: TGPostType = TGPostType.CHANNEL
    tg_chat_id: str | None = None
    tg_photo_url: str | None = None
    fb_post_type: FBPostType = FBPostType.PAGE_POST
    fb_page_id: str | None = None
    fb_photo_url: str | None = None
    li_post_type: LIPostType = LIPostType.TEXT
    li_image_url: str | None = None
    li_article_url: str | None = None
    li_article_title: str | None = None
    li_organization_id: str | None = None
    max_post_type: MAXPostType = MAXPostType.CHANNEL
    max_channel_id: str | None = None
    max_photo_url: str | None = None
    yt_post_type: YTPostType = YTPostType.VIDEO
    yt_video_url: str | None = None
    yt_title: str | None = None
    yt_description: str | None = None
    yt_tags: str | None = None
    rutube_video_url: str | None = None
    is_ad: bool = False
    erid: str | None = None
    ad_advertiser_name: str | None = None
    ad_advertiser_inn: str | None = None
    team_id: str | None = None
    project_id: str | None = None
    created_by_user_id: str | None = None
    assignee_id: str | None = None
    review_status: str = "draft"


class CreatePostRequest(BaseModel):
    content: str
    platforms: list[Platform]
    media: list[MediaItem] = Field(default_factory=list)
    canva_design_id: str | None = None
    schedule_at: datetime | None = None
    template_id: str | None = None
    ai_generated: bool = False
    vk_post_type: VKPostType = VKPostType.WALL_OWN
    vk_community_id: int | None = None
    vk_photo_url: str | None = None
    vk_video_link: str | None = None
    tg_post_type: TGPostType = TGPostType.CHANNEL
    tg_chat_id: str | None = None
    tg_photo_url: str | None = None
    fb_post_type: FBPostType = FBPostType.PAGE_POST
    fb_page_id: str | None = None
    fb_photo_url: str | None = None
    li_post_type: LIPostType = LIPostType.TEXT
    li_image_url: str | None = None
    li_article_url: str | None = None
    li_article_title: str | None = None
    li_organization_id: str | None = None
    max_post_type: MAXPostType = MAXPostType.CHANNEL
    max_channel_id: str | None = None
    max_photo_url: str | None = None
    yt_post_type: YTPostType = YTPostType.VIDEO
    yt_video_url: str | None = None
    yt_title: str | None = None
    yt_description: str | None = None
    yt_tags: str | None = None
    rutube_video_url: str | None = None
    is_ad: bool = False
    erid: str | None = None
    ad_advertiser_name: str | None = None
    ad_advertiser_inn: str | None = None
    team_id: str | None = None
    project_id: str | None = None
    assignee_id: str | None = None
    review_status: str = "draft"


class UpdatePostRequest(BaseModel):
    content: str | None = None
    platforms: list[Platform] | None = None
    schedule_at: datetime | None = None
    status: PostStatus | None = None
    vk_post_type: VKPostType | None = None
    vk_community_id: int | None = None
    tg_post_type: TGPostType | None = None
    tg_chat_id: str | None = None
    fb_post_type: FBPostType | None = None
    fb_page_id: str | None = None
    li_post_type: LIPostType | None = None
    li_organization_id: str | None = None
    max_post_type: MAXPostType | None = None
    max_channel_id: str | None = None
    yt_post_type: YTPostType | None = None
    yt_video_url: str | None = None
    yt_title: str | None = None
    yt_description: str | None = None
    yt_tags: str | None = None
    rutube_video_url: str | None = None
    is_ad: bool | None = None
    erid: str | None = None
    ad_advertiser_name: str | None = None
    ad_advertiser_inn: str | None = None
    team_id: str | None = None
    project_id: str | None = None
    assignee_id: str | None = None
    review_status: str | None = None


class HistoricalImportConnectionRequirement(BaseModel):
    platform: Platform
    message: str
    required: list[str] = Field(default_factory=list)
    action_label: str = "Подключить сервис"


class HistoricalPostImportRequest(BaseModel):
    platforms: list[Platform] = Field(..., min_length=1)
    limit: int = Field(default=20, ge=1, le=100)
    team_id: str | None = None
    project_id: str | None = None
    mode: Literal["connected"] = "connected"


class HistoricalPostImportResponse(BaseModel):
    created: int = 0
    skipped: int = 0
    imported: list[Post] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    required_connections: list[HistoricalImportConnectionRequirement] = Field(default_factory=list)
