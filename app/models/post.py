from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field

from .enums import FBPostType, LIPostType, MAXPostType, MediaType, Platform, PostStatus, TGPostType, VKPostType, YTPostType


class MediaItem(BaseModel):
    id: str
    url: str
    type: MediaType = MediaType.IMAGE
    thumbnail_url: Optional[str] = None


class PostAnalytics(BaseModel):
    platform: Platform
    likes: int = 0
    comments: int = 0
    shares: int = 0
    views: Optional[int] = None
    engagement_rate: float = 0.0
    reached_audience: Optional[int] = None
    fetched_at: Optional[datetime] = None  # when stats were last fetched from API


class Post(BaseModel):
    id: str
    content: str
    platforms: list[Platform]
    media: list[MediaItem] = Field(default_factory=list)
    canva_design_id: Optional[str] = None
    status: PostStatus = PostStatus.DRAFT
    scheduled_at: Optional[datetime] = None
    published_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=datetime.now)
    analytics: list[PostAnalytics] = Field(default_factory=list)
    platform_post_ids: dict[str, str] = Field(default_factory=dict)  # {"vk": "123_456", "twitter": "17283..."}
    analytics_updated_at: Optional[datetime] = None
    template_id: Optional[str] = None
    ai_generated: bool = False
    vk_post_type: VKPostType = VKPostType.WALL_OWN
    vk_community_id: Optional[int] = None
    vk_photo_url: Optional[str] = None
    vk_video_link: Optional[str] = None
    tg_post_type: TGPostType = TGPostType.CHANNEL
    tg_chat_id: Optional[str] = None
    tg_photo_url: Optional[str] = None
    fb_post_type: FBPostType = FBPostType.PAGE_POST
    fb_page_id: Optional[str] = None
    fb_photo_url: Optional[str] = None
    li_post_type: LIPostType = LIPostType.TEXT
    li_image_url: Optional[str] = None
    li_article_url: Optional[str] = None
    li_article_title: Optional[str] = None
    li_organization_id: Optional[str] = None
    max_post_type: MAXPostType = MAXPostType.CHANNEL
    max_channel_id: Optional[str] = None
    max_photo_url: Optional[str] = None
    yt_post_type: YTPostType = YTPostType.VIDEO
    yt_video_url: Optional[str] = None
    yt_title: Optional[str] = None
    yt_description: Optional[str] = None
    yt_tags: Optional[str] = None


class CreatePostRequest(BaseModel):
    content: str
    platforms: list[Platform]
    media: list[MediaItem] = Field(default_factory=list)
    canva_design_id: Optional[str] = None
    schedule_at: Optional[datetime] = None
    template_id: Optional[str] = None
    ai_generated: bool = False
    vk_post_type: VKPostType = VKPostType.WALL_OWN
    vk_community_id: Optional[int] = None
    vk_photo_url: Optional[str] = None
    vk_video_link: Optional[str] = None
    tg_post_type: TGPostType = TGPostType.CHANNEL
    tg_chat_id: Optional[str] = None
    tg_photo_url: Optional[str] = None
    fb_post_type: FBPostType = FBPostType.PAGE_POST
    fb_page_id: Optional[str] = None
    fb_photo_url: Optional[str] = None
    li_post_type: LIPostType = LIPostType.TEXT
    li_image_url: Optional[str] = None
    li_article_url: Optional[str] = None
    li_article_title: Optional[str] = None
    li_organization_id: Optional[str] = None
    max_post_type: MAXPostType = MAXPostType.CHANNEL
    max_channel_id: Optional[str] = None
    max_photo_url: Optional[str] = None
    yt_post_type: YTPostType = YTPostType.VIDEO
    yt_video_url: Optional[str] = None
    yt_title: Optional[str] = None
    yt_description: Optional[str] = None
    yt_tags: Optional[str] = None


class UpdatePostRequest(BaseModel):
    content: Optional[str] = None
    platforms: Optional[list[Platform]] = None
    schedule_at: Optional[datetime] = None
    status: Optional[PostStatus] = None
    vk_post_type: Optional[VKPostType] = None
    vk_community_id: Optional[int] = None
    tg_post_type: Optional[TGPostType] = None
    tg_chat_id: Optional[str] = None
    fb_post_type: Optional[FBPostType] = None
    fb_page_id: Optional[str] = None
    li_post_type: Optional[LIPostType] = None
    li_organization_id: Optional[str] = None
    max_post_type: Optional[MAXPostType] = None
    max_channel_id: Optional[str] = None
    yt_post_type: Optional[YTPostType] = None
    yt_video_url: Optional[str] = None
    yt_title: Optional[str] = None
    yt_description: Optional[str] = None
    yt_tags: Optional[str] = None
