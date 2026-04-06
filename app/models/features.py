"""Models for planned & competitive features (v1.1 — v2.0+)."""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field

from .enums import Platform


# ── Enums ────────────────────────────────────────────────────────

class TeamRole(str, Enum):
    ADMIN = "admin"
    EDITOR = "editor"
    VIEWER = "viewer"


class ABTestStatus(str, Enum):
    RUNNING = "running"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class MentionSentiment(str, Enum):
    POSITIVE = "positive"
    NEGATIVE = "negative"
    NEUTRAL = "neutral"


class BioBlockType(str, Enum):
    LINK = "link"
    BUTTON = "button"
    VIDEO = "video"
    IMAGE = "image"
    SOCIAL = "social"
    TEXT = "text"


class WebhookEvent(str, Enum):
    POST_CREATED = "post.created"
    POST_PUBLISHED = "post.published"
    POST_FAILED = "post.failed"
    POST_SCHEDULED = "post.scheduled"


class RSSCheckInterval(str, Enum):
    EVERY_15_MIN = "15min"
    EVERY_HOUR = "1h"
    DAILY = "1d"


class AutoPostFrequency(str, Enum):
    DAILY = "daily"
    WEEKLY = "weekly"
    TREND = "trend"


# ── Calendar ─────────────────────────────────────────────────────

class CalendarEvent(BaseModel):
    post_id: str
    title: str
    date: str  # YYYY-MM-DD
    time: Optional[str] = None  # HH:MM
    platforms: list[Platform] = Field(default_factory=list)
    status: str = "draft"
    color: Optional[str] = None  # hex color per platform


class CalendarMoveRequest(BaseModel):
    post_id: str
    new_date: str  # YYYY-MM-DD
    new_time: Optional[str] = None  # HH:MM


# ── Team ─────────────────────────────────────────────────────────

class TeamMember(BaseModel):
    id: str
    email: str
    name: str
    role: TeamRole = TeamRole.VIEWER
    avatar_url: Optional[str] = None
    invited_at: datetime = Field(default_factory=datetime.now)
    accepted: bool = False


class InviteRequest(BaseModel):
    email: str
    name: str
    role: TeamRole = TeamRole.EDITOR


class ApprovalRequest(BaseModel):
    post_id: str
    action: str  # "approve" | "reject"
    comment: Optional[str] = None


class PostComment(BaseModel):
    id: str
    post_id: str
    author_id: str
    author_name: str
    text: str
    created_at: datetime = Field(default_factory=datetime.now)


class ActivityLog(BaseModel):
    id: str
    user_id: str
    user_name: str
    action: str  # "created_post", "approved_post", etc.
    target_id: Optional[str] = None
    details: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.now)


# ── Bulk Scheduling ──────────────────────────────────────────────

class BulkPostRow(BaseModel):
    content: str
    platforms: list[str]
    date: str  # YYYY-MM-DD
    time: str  # HH:MM
    media_url: Optional[str] = None


class BulkImportResult(BaseModel):
    total: int
    created: int
    errors: list[str] = Field(default_factory=list)


# ── Hashtag Manager ──────────────────────────────────────────────

class HashtagSet(BaseModel):
    id: str
    name: str
    category: str  # e.g. "travel", "food", "business"
    tags: list[str] = Field(default_factory=list)
    platforms: list[Platform] = Field(default_factory=list)
    usage_count: int = 0
    avg_reach: Optional[float] = None
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)


class CreateHashtagSetRequest(BaseModel):
    name: str
    category: str
    tags: list[str]
    platforms: list[Platform] = Field(default_factory=list)


class HashtagRecommendation(BaseModel):
    tag: str
    relevance: float  # 0-1
    avg_reach: Optional[int] = None
    platform: Platform


# ── AI Image Generation ──────────────────────────────────────────

class ImageStyle(str, Enum):
    PHOTO = "photo"
    ILLUSTRATION = "illustration"
    MINIMALIST = "minimalist"
    ABSTRACT = "abstract"
    CARTOON = "cartoon"


class ImageSize(str, Enum):
    SQUARE = "1:1"
    LANDSCAPE = "16:9"
    PORTRAIT = "9:16"
    INSTAGRAM = "4:5"


class GenerateImageRequest(BaseModel):
    prompt: str
    style: ImageStyle = ImageStyle.PHOTO
    size: ImageSize = ImageSize.SQUARE
    platform: Optional[Platform] = None


class GeneratedImage(BaseModel):
    id: str
    prompt: str
    style: ImageStyle
    size: ImageSize
    url: str  # mock URL or real URL
    created_at: datetime = Field(default_factory=datetime.now)


# ── RSS Auto-posting ─────────────────────────────────────────────

class RSSFeed(BaseModel):
    id: str
    url: str
    title: Optional[str] = None
    platforms: list[Platform] = Field(default_factory=list)
    check_interval: RSSCheckInterval = RSSCheckInterval.EVERY_HOUR
    post_template: str = "{{title}}\n\n{{link}}\n\n{{excerpt}}"
    keyword_filters: list[str] = Field(default_factory=list)
    category_filters: list[str] = Field(default_factory=list)
    active: bool = True
    last_checked_at: Optional[datetime] = None
    posts_created: int = 0
    created_at: datetime = Field(default_factory=datetime.now)


class CreateRSSFeedRequest(BaseModel):
    url: str
    platforms: list[Platform]
    check_interval: RSSCheckInterval = RSSCheckInterval.EVERY_HOUR
    post_template: str = "{{title}}\n\n{{link}}\n\n{{excerpt}}"
    keyword_filters: list[str] = Field(default_factory=list)


class RSSEntry(BaseModel):
    title: str
    link: str
    excerpt: str
    published: Optional[str] = None


# ── Mention Monitoring ───────────────────────────────────────────

class Mention(BaseModel):
    id: str
    platform: Platform
    author: str
    author_avatar: Optional[str] = None
    text: str
    url: Optional[str] = None
    sentiment: MentionSentiment = MentionSentiment.NEUTRAL
    keyword: str
    created_at: datetime = Field(default_factory=datetime.now)
    read: bool = False


class MonitorKeyword(BaseModel):
    id: str
    keyword: str
    platforms: list[Platform] = Field(default_factory=list)
    active: bool = True
    mentions_count: int = 0
    created_at: datetime = Field(default_factory=datetime.now)


class CreateKeywordRequest(BaseModel):
    keyword: str
    platforms: list[Platform]


# ── Bio Link (Linktree) ─────────────────────────────────────────

class BioBlock(BaseModel):
    id: str
    type: BioBlockType
    title: Optional[str] = None
    url: Optional[str] = None
    icon: Optional[str] = None
    image_url: Optional[str] = None
    order: int = 0


class BioPage(BaseModel):
    id: str
    username: str
    title: str
    bio: Optional[str] = None
    avatar_url: Optional[str] = None
    theme_color: str = "#4F46E5"
    background_color: str = "#F9FAFB"
    blocks: list[BioBlock] = Field(default_factory=list)
    custom_domain: Optional[str] = None
    total_clicks: int = 0
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)


class CreateBioPageRequest(BaseModel):
    username: str
    title: str
    bio: Optional[str] = None


class UpdateBioPageRequest(BaseModel):
    title: Optional[str] = None
    bio: Optional[str] = None
    theme_color: Optional[str] = None
    background_color: Optional[str] = None


# ── Watermark ────────────────────────────────────────────────────

class WatermarkPosition(str, Enum):
    TOP_LEFT = "top_left"
    TOP_RIGHT = "top_right"
    BOTTOM_LEFT = "bottom_left"
    BOTTOM_RIGHT = "bottom_right"
    CENTER = "center"


class WatermarkPreset(BaseModel):
    id: str
    name: str
    type: str = "text"  # "text" | "logo"
    text: Optional[str] = None
    logo_url: Optional[str] = None
    position: WatermarkPosition = WatermarkPosition.BOTTOM_RIGHT
    opacity: float = 0.5
    scale: float = 0.15
    created_at: datetime = Field(default_factory=datetime.now)


class CreateWatermarkRequest(BaseModel):
    name: str
    type: str = "text"
    text: Optional[str] = None
    logo_url: Optional[str] = None
    position: WatermarkPosition = WatermarkPosition.BOTTOM_RIGHT
    opacity: float = 0.5
    scale: float = 0.15


class ApplyWatermarkRequest(BaseModel):
    image_url: str
    preset_id: str


# ── Integrations (Zapier/Make) ───────────────────────────────────

class Webhook(BaseModel):
    id: str
    name: str
    url: str
    events: list[WebhookEvent] = Field(default_factory=list)
    secret: Optional[str] = None
    active: bool = True
    last_triggered_at: Optional[datetime] = None
    trigger_count: int = 0
    created_at: datetime = Field(default_factory=datetime.now)


class CreateWebhookRequest(BaseModel):
    name: str
    url: str
    events: list[WebhookEvent]


class WebhookLog(BaseModel):
    id: str
    webhook_id: str
    event: WebhookEvent
    status_code: Optional[int] = None
    response_body: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.now)


# Auto-posting

class AutoPostCampaign(BaseModel):
    id: str
    name: str
    topic: str
    platforms: list[Platform] = Field(default_factory=list)
    tone: str = "friendly"
    goal: str = "inform"
    frequency: AutoPostFrequency = AutoPostFrequency.DAILY
    posts_per_run: int = 1
    active: bool = True
    auto_publish: bool = False
    require_approval: bool = True
    last_run_at: Optional[datetime] = None
    posts_created: int = 0
    created_at: datetime = Field(default_factory=datetime.now)


class CreateAutoPostCampaignRequest(BaseModel):
    name: str
    topic: str
    platforms: list[Platform]
    tone: str = "friendly"
    goal: str = "inform"
    frequency: AutoPostFrequency = AutoPostFrequency.DAILY
    posts_per_run: int = Field(default=1, ge=1, le=5)
    auto_publish: bool = False
    require_approval: bool = True


class UpdateAutoPostCampaignRequest(BaseModel):
    name: Optional[str] = None
    topic: Optional[str] = None
    platforms: Optional[list[Platform]] = None
    tone: Optional[str] = None
    goal: Optional[str] = None
    frequency: Optional[AutoPostFrequency] = None
    posts_per_run: Optional[int] = Field(default=None, ge=1, le=5)
    active: Optional[bool] = None
    auto_publish: Optional[bool] = None
    require_approval: Optional[bool] = None


# ── Inbox (Unified) ──────────────────────────────────────────────

class InboxMessage(BaseModel):
    id: str
    platform: Platform
    type: str  # "comment", "dm", "mention"
    author: str
    author_avatar: Optional[str] = None
    text: str
    post_id: Optional[str] = None
    url: Optional[str] = None
    read: bool = False
    replied: bool = False
    created_at: datetime = Field(default_factory=datetime.now)


class InboxReplyRequest(BaseModel):
    message_id: str
    text: str


# ── A/B Testing ──────────────────────────────────────────────────

class ABVariant(BaseModel):
    id: str
    label: str  # "A", "B", "C"
    content: str
    media_url: Optional[str] = None
    scheduled_at: Optional[datetime] = None
    metrics: Optional[dict] = None  # {likes, comments, shares, views}


class ABTest(BaseModel):
    id: str
    name: str
    platform: Platform
    variants: list[ABVariant] = Field(default_factory=list)
    status: ABTestStatus = ABTestStatus.RUNNING
    winner_id: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.now)
    completed_at: Optional[datetime] = None


class CreateABTestRequest(BaseModel):
    name: str
    platform: Platform
    variants: list[dict]  # [{content, media_url, scheduled_at}]


# ── Best Time Recommendation ─────────────────────────────────────

class TimeSlot(BaseModel):
    day: int  # 0=Mon, 6=Sun
    hour: int  # 0-23
    score: float  # 0-1 engagement score
    avg_engagement: float = 0.0


class BestTimeRecommendation(BaseModel):
    platform: Platform
    best_slots: list[TimeSlot]
    sample_size: int = 0
    confidence: float = 0.0  # 0-1


# ── Photo Editor (stub) ─────────────────────────────────────────

class PhotoEditRequest(BaseModel):
    image_url: str
    operations: list[dict] = Field(default_factory=list)
    # operations: [{type: "crop", params: {x,y,w,h}}, {type: "filter", params: {name: "sepia"}}]


class PhotoEditResult(BaseModel):
    original_url: str
    edited_url: str
    operations_applied: list[str]


# ── White-label Reports ──────────────────────────────────────────

class ReportConfig(BaseModel):
    id: str
    name: str
    logo_url: Optional[str] = None
    brand_color: str = "#4F46E5"
    company_name: str = ""
    contact_info: Optional[str] = None
    platforms: list[Platform] = Field(default_factory=list)
    period_days: int = 30
    created_at: datetime = Field(default_factory=datetime.now)


class CreateReportRequest(BaseModel):
    name: str
    logo_url: Optional[str] = None
    brand_color: str = "#4F46E5"
    company_name: str = ""
    platforms: list[Platform] = Field(default_factory=list)
    period_days: int = 30


class GeneratedReport(BaseModel):
    id: str
    config_id: str
    file_url: str  # URL to download PDF
    generated_at: datetime = Field(default_factory=datetime.now)
