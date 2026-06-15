"""Models for planned & competitive features (v1.1 — v2.0+)."""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from .enums import Platform

# ── Enums ────────────────────────────────────────────────────────

class TeamRole(str, Enum):
    ADMIN = "admin"
    EDITOR = "editor"
    VIEWER = "viewer"


class ProjectStatus(str, Enum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class ProposalStatus(str, Enum):
    NEW = "new"
    ACCEPTED = "accepted"
    REJECTED = "rejected"


class PostReviewStatus(str, Enum):
    DRAFT = "draft"
    REVIEW = "review"
    APPROVED = "approved"
    REJECTED = "rejected"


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
    time: str | None = None  # HH:MM
    platforms: list[Platform] = Field(default_factory=list)
    status: str = "draft"
    color: str | None = None  # hex color per platform


class CalendarMoveRequest(BaseModel):
    post_id: str
    new_date: str  # YYYY-MM-DD
    new_time: str | None = None  # HH:MM


# ── Team ─────────────────────────────────────────────────────────

class Team(BaseModel):
    id: str
    name: str
    owner_id: str
    plan: str = "free"
    brand_kit: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)


class Project(BaseModel):
    id: str
    team_id: str
    name: str
    description: str = ""
    status: ProjectStatus = ProjectStatus.ACTIVE
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)


class TeamMembership(BaseModel):
    id: str
    team_id: str
    user_id: str
    role: TeamRole = TeamRole.VIEWER
    created_at: datetime = Field(default_factory=datetime.now)


class TeamInvite(BaseModel):
    id: str
    team_id: str
    email: str
    role: TeamRole = TeamRole.EDITOR
    token: str
    created_by_user_id: str
    accepted_at: datetime | None = None
    created_at: datetime = Field(default_factory=datetime.now)


class Proposal(BaseModel):
    id: str
    team_id: str
    project_id: str
    title: str
    description: str
    author_user_id: str
    status: ProposalStatus = ProposalStatus.NEW
    converted_post_id: str | None = None
    rejection_reason: str | None = None
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)


class TeamMember(BaseModel):
    id: str
    email: str
    name: str
    role: TeamRole = TeamRole.VIEWER
    avatar_url: str | None = None
    invited_at: datetime = Field(default_factory=datetime.now)
    accepted: bool = False


class InviteRequest(BaseModel):
    email: str
    name: str = ""
    role: TeamRole = TeamRole.EDITOR


class CreateTeamRequest(BaseModel):
    name: str


class CreateProjectRequest(BaseModel):
    team_id: str
    name: str
    description: str = ""


class UpdateProjectRequest(BaseModel):
    name: str | None = None
    description: str | None = None
    status: ProjectStatus | None = None


class CreateInviteRequest(BaseModel):
    team_id: str
    email: str
    role: TeamRole = TeamRole.EDITOR


class CreateProposalRequest(BaseModel):
    team_id: str
    project_id: str
    title: str
    description: str


class RejectProposalRequest(BaseModel):
    reason: str | None = None


class ReviewActionRequest(BaseModel):
    action: str
    comment: str | None = None


class ApprovalRequest(BaseModel):
    post_id: str
    action: str  # "approve" | "reject"
    comment: str | None = None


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
    target_id: str | None = None
    details: str | None = None
    created_at: datetime = Field(default_factory=datetime.now)


# ── Bulk Scheduling ──────────────────────────────────────────────

class UsageEvent(BaseModel):
    id: str
    user_id: str
    method: str
    path: str
    feature: str
    status_code: int
    team_id: str | None = None
    project_id: str | None = None
    duration_ms: int | None = None
    created_at: datetime = Field(default_factory=datetime.now)


class BulkPostRow(BaseModel):
    content: str
    platforms: list[str]
    date: str  # YYYY-MM-DD
    time: str  # HH:MM
    media_url: str | None = None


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
    avg_reach: float | None = None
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
    avg_reach: int | None = None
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
    platform: Platform | None = None
    setting_instructions: list[str] = Field(default_factory=list)
    custom_ai_wishes: str | None = Field(default=None, max_length=4000)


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
    title: str | None = None
    platforms: list[Platform] = Field(default_factory=list)
    check_interval: RSSCheckInterval = RSSCheckInterval.EVERY_HOUR
    post_template: str = "{{title}}\n\n{{link}}\n\n{{excerpt}}"
    keyword_filters: list[str] = Field(default_factory=list)
    category_filters: list[str] = Field(default_factory=list)
    active: bool = True
    last_checked_at: datetime | None = None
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
    published: str | None = None


# ── Mention Monitoring ───────────────────────────────────────────

class Mention(BaseModel):
    id: str
    platform: Platform
    author: str
    author_avatar: str | None = None
    text: str
    url: str | None = None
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
    title: str | None = None
    url: str | None = None
    icon: str | None = None
    image_url: str | None = None
    order: int = 0


class BioPage(BaseModel):
    id: str
    username: str
    title: str
    bio: str | None = None
    avatar_url: str | None = None
    theme_color: str = "#4F46E5"
    background_color: str = "#F9FAFB"
    blocks: list[BioBlock] = Field(default_factory=list)
    custom_domain: str | None = None
    total_clicks: int = 0
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)


class CreateBioPageRequest(BaseModel):
    username: str
    title: str
    bio: str | None = None


class UpdateBioPageRequest(BaseModel):
    title: str | None = None
    bio: str | None = None
    theme_color: str | None = None
    background_color: str | None = None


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
    text: str | None = None
    logo_url: str | None = None
    position: WatermarkPosition = WatermarkPosition.BOTTOM_RIGHT
    opacity: float = 0.5
    scale: float = 0.15
    created_at: datetime = Field(default_factory=datetime.now)


class SubtitlePreset(BaseModel):
    """Brand styling for burned-in subtitles."""

    id: str
    name: str
    font_name: str = "DejaVu Sans"
    font_size: int = 18
    primary_color: str = "#FFFFFF"
    outline_color: str = "#000000"
    bold: bool = True
    position: str = "bottom"
    created_at: datetime = Field(default_factory=datetime.now)

    def force_style(self) -> str:
        """Return ASS force_style string for ffmpeg subtitles."""

        def ass_color(hex_color: str) -> str:
            value = hex_color.lstrip("#")
            if len(value) != 6:
                value = "FFFFFF"
            r, g, b = value[0:2], value[2:4], value[4:6]
            return f"&H00{b}{g}{r}&".upper()

        alignment = {"bottom": 2, "middle": 5, "top": 8}.get(self.position, 2)
        return (
            f"FontName={self.font_name},FontSize={self.font_size},"
            f"PrimaryColour={ass_color(self.primary_color)},"
            f"OutlineColour={ass_color(self.outline_color)},"
            f"Bold={1 if self.bold else 0},Alignment={alignment}"
        )


class CreateSubtitlePresetRequest(BaseModel):
    """Request to create a subtitle styling preset."""

    name: str
    font_name: str = "DejaVu Sans"
    font_size: int = Field(default=18, ge=8, le=96)
    primary_color: str = "#FFFFFF"
    outline_color: str = "#000000"
    bold: bool = True
    position: str = "bottom"


class VideoProject(BaseModel):
    """Timeline video editor project stored as JSON."""

    id: str
    workspace_id: str
    name: str = "New video project"
    aspect: str = "9:16"
    tracks: list[dict[str, Any]] = Field(default_factory=list)
    subtitle_style: dict[str, Any] = Field(default_factory=dict)
    last_render_url: str | None = None
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)


class SaveVideoProjectRequest(BaseModel):
    """Request to create or update a timeline video project."""

    name: str | None = None
    aspect: str | None = None
    tracks: list[dict[str, Any]] | None = None
    subtitle_style: dict[str, Any] | None = None


class PhotoProject(BaseModel):
    """Layered photo editor project stored as JSON."""

    id: str
    workspace_id: str
    name: str = "New design"
    width: int = 1080
    height: int = 1080
    layers: list[dict[str, Any]] = Field(default_factory=list)
    preview_url: str | None = None
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)


class SavePhotoProjectRequest(BaseModel):
    """Request to create or update a photo editor project."""

    name: str | None = None
    width: int | None = Field(default=None, ge=64, le=8192)
    height: int | None = Field(default=None, ge=64, le=8192)
    layers: list[dict[str, Any]] | None = None
    preview_url: str | None = None


class CreateWatermarkRequest(BaseModel):
    name: str
    type: str = "text"
    text: str | None = None
    logo_url: str | None = None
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
    secret: str | None = None
    active: bool = True
    last_triggered_at: datetime | None = None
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
    status_code: int | None = None
    response_body: str | None = None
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
    last_run_at: datetime | None = None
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
    name: str | None = None
    topic: str | None = None
    platforms: list[Platform] | None = None
    tone: str | None = None
    goal: str | None = None
    frequency: AutoPostFrequency | None = None
    posts_per_run: int | None = Field(default=None, ge=1, le=5)
    active: bool | None = None
    auto_publish: bool | None = None
    require_approval: bool | None = None


# ── Inbox (Unified) ──────────────────────────────────────────────

class InboxMessage(BaseModel):
    id: str
    platform: Platform
    type: str  # "comment", "dm", "mention"
    author: str
    author_avatar: str | None = None
    text: str
    post_id: str | None = None
    url: str | None = None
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
    media_url: str | None = None
    scheduled_at: datetime | None = None
    metrics: dict[str, Any] | None = None  # {likes, comments, shares, views}


class ABTest(BaseModel):
    id: str
    name: str
    platform: Platform
    variants: list[ABVariant] = Field(default_factory=list)
    status: ABTestStatus = ABTestStatus.RUNNING
    winner_id: str | None = None
    created_at: datetime = Field(default_factory=datetime.now)
    completed_at: datetime | None = None


class CreateABTestRequest(BaseModel):
    name: str
    platform: Platform
    variants: list[dict[str, Any]]  # [{content, media_url, scheduled_at}]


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
    operations: list[dict[str, Any]] = Field(default_factory=list)
    # operations: [{type: "crop", params: {x,y,w,h}}, {type: "filter", params: {name: "sepia"}}]


class PhotoEditResult(BaseModel):
    original_url: str
    edited_url: str
    operations_applied: list[str]


# ── White-label Reports ──────────────────────────────────────────

class ReportConfig(BaseModel):
    id: str
    name: str
    logo_url: str | None = None
    brand_color: str = "#4F46E5"
    company_name: str = ""
    contact_info: str | None = None
    platforms: list[Platform] = Field(default_factory=list)
    period_days: int = 30
    created_at: datetime = Field(default_factory=datetime.now)


class CreateReportRequest(BaseModel):
    name: str
    logo_url: str | None = None
    brand_color: str = "#4F46E5"
    company_name: str = ""
    platforms: list[Platform] = Field(default_factory=list)
    period_days: int = 30


class GeneratedReport(BaseModel):
    id: str
    config_id: str
    file_url: str  # URL to download PDF
    generated_at: datetime = Field(default_factory=datetime.now)
