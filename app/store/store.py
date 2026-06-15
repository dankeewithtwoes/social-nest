"""In-memory store with JSON persistence.

Data is saved to data/store.json on every write.
Replace with a real database (PostgreSQL, SQLite) for production.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import uuid
from datetime import datetime
from typing import Any

from app.config import DATA_DIR
from app.constants.system_templates import SYSTEM_TEMPLATES
from app.models.account import AccountSettings, SocialAccount
from app.models.ai_settings import AIRequestSettings
from app.models.auth import Session, User
from app.models.canva import CanvaDesign, CanvaToken, CanvaUserProfile
from app.models.enums import Platform, PostStatus
from app.models.errors import ErrorEvent
from app.models.features import (
    ABTest,
    ActivityLog,
    AutoPostCampaign,
    BioPage,
    GeneratedImage,
    HashtagSet,
    InboxMessage,
    Mention,
    MonitorKeyword,
    PhotoProject,
    PostComment,
    Project,
    Proposal,
    ReportConfig,
    RSSFeed,
    SubtitlePreset,
    Team,
    TeamInvite,
    TeamMember,
    TeamMembership,
    TeamRole,
    UsageEvent,
    VideoProject,
    WatermarkPreset,
    Webhook,
)
from app.models.ord import OrdCreative
from app.models.post import MediaItem, Post
from app.models.template import Template

logger = logging.getLogger(__name__)

_STORE_FILE = DATA_DIR / "store.json"


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _to_json(obj: Any) -> Any:
    """Recursively convert Pydantic models / datetimes to JSON-safe types."""
    if hasattr(obj, "model_dump"):
        return _to_json(obj.model_dump())
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {k: _to_json(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_to_json(i) for i in obj]
    return obj


def _usage_key(team_id: str, metric: str, period: str) -> str:
    """Encode a usage counter key for JSON persistence."""
    return f"{team_id}:{metric}:{period}"


def _encode_usage_counters(counters: dict[Any, int]) -> dict[str, int]:
    """Convert tuple or string usage-counter keys into JSON-safe strings."""
    encoded: dict[str, int] = {}
    for key, value in counters.items():
        if isinstance(key, tuple) and len(key) == 3:
            encoded[_usage_key(str(key[0]), str(key[1]), str(key[2]))] = int(value)
        elif isinstance(key, tuple) and len(key) == 2:
            encoded[_usage_key(str(key[0]), str(key[1]), datetime.now().strftime("%Y-%m"))] = int(value)
        else:
            encoded[str(key)] = int(value)
    return encoded


def _decode_usage_counters(raw: dict[str, Any]) -> dict[str, int]:
    """Load usage counters from a JSON object."""
    result: dict[str, int] = {}
    for key, value in raw.items():
        with contextlib.suppress(TypeError, ValueError):
            result[str(key)] = int(value)
    return result


class AppStore:
    """Singleton-like in-memory data store with JSON file persistence."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self.posts: dict[str, Post] = {}
        self.templates: dict[str, Template] = {}
        self.accounts: dict[Platform, SocialAccount] = {}
        self.canva_designs: dict[str, CanvaDesign] = {}
        self.settings: AccountSettings = AccountSettings()
        self.vk_token: str = ""
        self.vk_user_id: int = 0
        self.tg_bot_token: str = ""
        self.tg_channels: list[dict[str, Any]] = []  # [{id, title, username, members}]
        self.fb_user_token: str = ""
        self.fb_pages: list[dict[str, Any]] = []  # [{id, name, access_token, fan_count}]
        self.twitter_access_token: str = ""
        self.twitter_refresh_token: str = ""
        self.li_access_token: str = ""
        self.li_person_id: str = ""
        self.li_organizations: list[dict[str, Any]] = []  # [{id, name, logo}]
        self.max_bot_token: str = ""
        self.max_channels: list[dict[str, Any]] = []  # [{id, title, type}]
        self.yt_access_token: str = ""
        self.yt_refresh_token: str = ""
        self.yt_channel_id: str = ""
        self.dzen_token: str = ""
        self.dzen_channel: str = ""
        self.rutube_token: str = ""
        self.canva_token: CanvaToken | None = None
        self.canva_user: CanvaUserProfile | None = None
        self.canva_state: str = ""  # CSRF state for OAuth
        self.users: dict[str, User] = {}
        self.sessions: dict[str, Session] = {}
        self.teams: dict[str, Team] = {}
        self.team_memberships: dict[str, TeamMembership] = {}
        self.team_invites: dict[str, TeamInvite] = {}
        self.projects: dict[str, Project] = {}
        self.proposals: dict[str, Proposal] = {}

        # ── New features (v1.1 — v2.0+) ──
        self.team_members: dict[str, TeamMember] = {}
        self.post_comments: dict[str, PostComment] = {}  # comment_id -> comment
        self.activity_log: list[ActivityLog] = []
        self.usage_events: list[UsageEvent] = []
        self.error_events: list[ErrorEvent] = []
        self.hashtag_sets: dict[str, HashtagSet] = {}
        self.generated_images: dict[str, GeneratedImage] = {}
        self.rss_feeds: dict[str, RSSFeed] = {}
        self.monitor_keywords: dict[str, MonitorKeyword] = {}
        self.mentions: dict[str, Mention] = {}
        self.bio_pages: dict[str, BioPage] = {}
        self.watermark_presets: dict[str, WatermarkPreset] = {}
        self.subtitle_presets: dict[str, SubtitlePreset] = {}
        self.video_projects: dict[str, VideoProject] = {}
        self.photo_projects: dict[str, PhotoProject] = {}
        self.webhooks: dict[str, Webhook] = {}
        self.inbox_messages: dict[str, InboxMessage] = {}
        self.ab_tests: dict[str, ABTest] = {}
        self.report_configs: dict[str, ReportConfig] = {}
        self.auto_post_campaigns: dict[str, AutoPostCampaign] = {}
        self.usage_counters: dict[Any, int] = {}
        self.jobs: dict[str, dict[str, Any]] = {}
        self.billing_payments: dict[str, dict[str, Any]] = {}
        self.ord_creatives: dict[str, OrdCreative] = {}
        self.media_library: list[dict[str, Any]] = []
        self.ai_tokens: dict[str, str | None] = {}
        self.brand_voice_profile: dict[str, Any] = {}
        self.ai_default_settings: AIRequestSettings = AIRequestSettings()

        self._init_accounts()
        self._init_system_templates()
        self._load()
        # Seed AI tokens from environment on first run
        if not self.ai_tokens:
            from app.config import settings
            self.ai_tokens = {
                "hf_api_token": settings.hf_api_token.get_secret_value() if settings.hf_api_token else None,
                "openrouter_api_key": settings.openrouter_api_key.get_secret_value() if settings.openrouter_api_key else None,
            }

    def get_ai_token(self, key: str) -> str | None:
        """Return a runtime AI token if set, otherwise fall back to env config."""
        if key in self.ai_tokens:
            return self.ai_tokens[key]
        from app.config import settings
        mapping = {
            "hf_api_token": settings.hf_api_token,
            "openrouter_api_key": settings.openrouter_api_key,
        }
        secret = mapping.get(key)
        return secret.get_secret_value() if secret else None

    # ── Persistence ──────────────────────────────────────────────

    def _load(self) -> None:
        if not _STORE_FILE.exists():
            return
        try:
            raw = json.loads(_STORE_FILE.read_text(encoding="utf-8"))
            for pid, data in raw.get("posts", {}).items():
                try:
                    self.posts[pid] = Post.model_validate(data)
                except Exception as e:
                    logger.warning("Skipping corrupt post %s: %s", pid, e)
            for tid, data in raw.get("user_templates", {}).items():
                try:
                    self.templates[tid] = Template.model_validate(data)
                except Exception as e:
                    logger.warning("Skipping corrupt template %s: %s", tid, e)
            for pl_str, data in raw.get("accounts", {}).items():
                try:
                    pl = Platform(pl_str)
                    self.accounts[pl] = SocialAccount.model_validate(data)
                except Exception as e:
                    logger.warning("Skipping corrupt account %s: %s", pl_str, e)
            for did, data in raw.get("canva_designs", {}).items():
                try:
                    self.canva_designs[did] = CanvaDesign.model_validate(data)
                except Exception as e:
                    logger.warning("Skipping corrupt canva design %s: %s", did, e)
            if raw.get("settings"):
                try:
                    self.settings = AccountSettings.model_validate(raw["settings"])
                except Exception as e:
                    logger.warning("Skipping corrupt settings: %s", e)
            self.vk_token = raw.get("vk_token", "")
            self.vk_user_id = raw.get("vk_user_id", 0)
            self.tg_bot_token = raw.get("tg_bot_token", "")
            self.tg_channels = raw.get("tg_channels", [])
            self.fb_user_token = raw.get("fb_user_token", "")
            self.fb_pages = raw.get("fb_pages", [])
            self.twitter_access_token = raw.get("twitter_access_token", "")
            self.twitter_refresh_token = raw.get("twitter_refresh_token", "")
            self.li_access_token = raw.get("li_access_token", "")
            self.li_person_id = raw.get("li_person_id", "")
            self.li_organizations = raw.get("li_organizations", [])
            self.max_bot_token = raw.get("max_bot_token", "")
            self.max_channels = raw.get("max_channels", [])
            self.yt_access_token = raw.get("yt_access_token", "")
            self.yt_refresh_token = raw.get("yt_refresh_token", "")
            self.yt_channel_id = raw.get("yt_channel_id", "")
            self.dzen_token = raw.get("dzen_token", "")
            self.dzen_channel = raw.get("dzen_channel", "")
            self.rutube_token = raw.get("rutube_token", "")
            if raw.get("canva_token"):
                try:
                    self.canva_token = CanvaToken.model_validate(raw["canva_token"])
                except Exception as e:
                    logger.warning("Skipping corrupt canva_token: %s", e)
            if raw.get("canva_user"):
                try:
                    self.canva_user = CanvaUserProfile.model_validate(raw["canva_user"])
                except Exception as e:
                    logger.warning("Skipping corrupt canva_user: %s", e)
            # ── Load new features data ──
            _workspace_loaders: list[tuple[str, Any, dict[str, Any]]] = [
                ("users", User, self.users),
                ("sessions", Session, self.sessions),
                ("teams", Team, self.teams),
                ("team_memberships", TeamMembership, self.team_memberships),
                ("team_invites", TeamInvite, self.team_invites),
                ("projects", Project, self.projects),
                ("proposals", Proposal, self.proposals),
            ]
            for key, model_cls, target_dict in _workspace_loaders:
                for item_id, data in raw.get(key, {}).items():
                    try:
                        target_dict[item_id] = model_cls.model_validate(data)
                    except Exception as e:
                        logger.warning("Skipping corrupt %s %s: %s", key, item_id, e)
            _feature_loaders: list[tuple[str, Any, dict[str, Any]]] = [
                ("team_members", TeamMember, self.team_members),
                ("hashtag_sets", HashtagSet, self.hashtag_sets),
                ("generated_images", GeneratedImage, self.generated_images),
                ("rss_feeds", RSSFeed, self.rss_feeds),
                ("monitor_keywords", MonitorKeyword, self.monitor_keywords),
                ("mentions", Mention, self.mentions),
                ("bio_pages", BioPage, self.bio_pages),
                ("watermark_presets", WatermarkPreset, self.watermark_presets),
                ("subtitle_presets", SubtitlePreset, self.subtitle_presets),
                ("video_projects", VideoProject, self.video_projects),
                ("photo_projects", PhotoProject, self.photo_projects),
                ("webhooks", Webhook, self.webhooks),
                ("inbox_messages", InboxMessage, self.inbox_messages),
                ("ab_tests", ABTest, self.ab_tests),
                ("report_configs", ReportConfig, self.report_configs),
                ("post_comments", PostComment, self.post_comments),
                ("auto_post_campaigns", AutoPostCampaign, self.auto_post_campaigns),
                ("ord_creatives", OrdCreative, self.ord_creatives),
            ]
            for key, model_cls, target_dict in _feature_loaders:
                for item_id, data in raw.get(key, {}).items():
                    try:
                        target_dict[item_id] = model_cls.model_validate(data)
                    except Exception as e:
                        logger.warning("Skipping corrupt %s %s: %s", key, item_id, e)
            for data in raw.get("activity_log", []):
                with contextlib.suppress(Exception):
                    self.activity_log.append(ActivityLog.model_validate(data))
            for data in raw.get("usage_events", []):
                with contextlib.suppress(Exception):
                    self.usage_events.append(UsageEvent.model_validate(data))
            for data in raw.get("error_events", []):
                with contextlib.suppress(Exception):
                    self.error_events.append(ErrorEvent.model_validate(data))
            self.usage_counters = _decode_usage_counters(raw.get("usage_counters", {}))
            self.jobs = raw.get("jobs", {})
            self.billing_payments = raw.get("billing_payments", {})
            self.media_library = raw.get("media_library", [])
            self.ai_tokens = raw.get("ai_tokens", {})
            self.brand_voice_profile = raw.get("brand_voice_profile", {})
            if raw.get("ai_default_settings"):
                with contextlib.suppress(Exception):
                    self.ai_default_settings = AIRequestSettings.model_validate(
                        raw["ai_default_settings"]
                    )
        except Exception as e:
            logger.error("Failed to load store from %s: %s", _STORE_FILE, e)

    async def save_async(self) -> None:
        """Async-safe save: acquires lock and writes to disk."""
        async with self._lock:
            self._save_sync()

    def save(self) -> None:
        """Synchronous save for non-async contexts."""
        self._save_sync()

    def _save_sync(self) -> None:
        user_templates = {
            tid: _to_json(t)
            for tid, t in self.templates.items()
            if not t.is_system
        }
        data = {
            "posts":          {pid: _to_json(p) for pid, p in self.posts.items()},
            "user_templates": user_templates,
            "accounts":       {pl.value: _to_json(a) for pl, a in self.accounts.items()},
            "canva_designs":  {did: _to_json(d) for did, d in self.canva_designs.items()},
            "settings":       _to_json(self.settings),
            "vk_token":       self.vk_token,
            "vk_user_id":     self.vk_user_id,
            "tg_bot_token":   self.tg_bot_token,
            "tg_channels":    self.tg_channels,
            "fb_user_token":  self.fb_user_token,
            "fb_pages":       self.fb_pages,
            "twitter_access_token":  self.twitter_access_token,
            "twitter_refresh_token": self.twitter_refresh_token,
            "li_access_token":    self.li_access_token,
            "li_person_id":       self.li_person_id,
            "li_organizations":   self.li_organizations,
            "max_bot_token":      self.max_bot_token,
            "max_channels":       self.max_channels,
            "yt_access_token":    self.yt_access_token,
            "yt_refresh_token":   self.yt_refresh_token,
            "yt_channel_id":      self.yt_channel_id,
            "dzen_token":         self.dzen_token,
            "dzen_channel":       self.dzen_channel,
            "rutube_token":       self.rutube_token,
            "canva_token":  _to_json(self.canva_token) if self.canva_token else None,
            "canva_user":   _to_json(self.canva_user) if self.canva_user else None,
            "users":          {k: _to_json(v) for k, v in self.users.items()},
            "sessions":       {k: _to_json(v) for k, v in self.sessions.items()},
            "teams":          {k: _to_json(v) for k, v in self.teams.items()},
            "team_memberships": {k: _to_json(v) for k, v in self.team_memberships.items()},
            "team_invites":   {k: _to_json(v) for k, v in self.team_invites.items()},
            "projects":       {k: _to_json(v) for k, v in self.projects.items()},
            "proposals":      {k: _to_json(v) for k, v in self.proposals.items()},
            # ── New features ──
            "team_members":      {k: _to_json(v) for k, v in self.team_members.items()},
            "post_comments":     {k: _to_json(v) for k, v in self.post_comments.items()},
            "activity_log":      [_to_json(a) for a in self.activity_log[-200:]],
            "usage_events":      [_to_json(e) for e in self.usage_events[-1000:]],
            "error_events":      [_to_json(e) for e in self.error_events[-500:]],
            "hashtag_sets":      {k: _to_json(v) for k, v in self.hashtag_sets.items()},
            "generated_images":  {k: _to_json(v) for k, v in self.generated_images.items()},
            "rss_feeds":         {k: _to_json(v) for k, v in self.rss_feeds.items()},
            "monitor_keywords":  {k: _to_json(v) for k, v in self.monitor_keywords.items()},
            "mentions":          {k: _to_json(v) for k, v in self.mentions.items()},
            "bio_pages":         {k: _to_json(v) for k, v in self.bio_pages.items()},
            "watermark_presets": {k: _to_json(v) for k, v in self.watermark_presets.items()},
            "subtitle_presets":  {k: _to_json(v) for k, v in self.subtitle_presets.items()},
            "video_projects":    {k: _to_json(v) for k, v in self.video_projects.items()},
            "photo_projects":    {k: _to_json(v) for k, v in self.photo_projects.items()},
            "webhooks":          {k: _to_json(v) for k, v in self.webhooks.items()},
            "inbox_messages":    {k: _to_json(v) for k, v in self.inbox_messages.items()},
            "ab_tests":          {k: _to_json(v) for k, v in self.ab_tests.items()},
            "report_configs":    {k: _to_json(v) for k, v in self.report_configs.items()},
            "auto_post_campaigns": {k: _to_json(v) for k, v in self.auto_post_campaigns.items()},
            "ord_creatives":     {k: _to_json(v) for k, v in self.ord_creatives.items()},
            "usage_counters":    _encode_usage_counters(self.usage_counters),
            "jobs":              _to_json(self.jobs),
            "billing_payments":  _to_json(self.billing_payments),
            "media_library":     _to_json(self.media_library[-500:]),
            "ai_tokens": self.ai_tokens,
            "brand_voice_profile": self.brand_voice_profile,
            "ai_default_settings": _to_json(self.ai_default_settings),
        }
        tmp = _STORE_FILE.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        tmp.replace(_STORE_FILE)

    # ── Initialization ────────────────────────────────────────────

    def _init_accounts(self) -> None:
        for p in Platform:
            if p not in self.accounts:
                self.accounts[p] = SocialAccount(platform=p)

    def _init_system_templates(self) -> None:
        for t in SYSTEM_TEMPLATES:
            self.templates[t.id] = t.model_copy()

    # ── Posts ─────────────────────────────────────────────────────

    def create_post(
        self,
        content: str,
        platforms: list[Platform],
        *,
        media: list[MediaItem] | None = None,
        schedule_at: datetime | None = None,
        template_id: str | None = None,
        ai_generated: bool = False,
        canva_design_id: str | None = None,
        vk_post_type: Any = None,
        vk_community_id: int | None = None,
        vk_photo_url: str | None = None,
        vk_video_link: str | None = None,
        tg_post_type: Any = None,
        tg_chat_id: str | None = None,
        tg_photo_url: str | None = None,
        fb_post_type: Any = None,
        fb_page_id: str | None = None,
        fb_photo_url: str | None = None,
        li_post_type: Any = None,
        li_image_url: str | None = None,
        li_article_url: str | None = None,
        li_article_title: str | None = None,
        li_organization_id: str | None = None,
        max_post_type: Any = None,
        max_channel_id: str | None = None,
        max_photo_url: str | None = None,
        yt_post_type: Any = None,
        yt_video_url: str | None = None,
        yt_title: str | None = None,
        yt_description: str | None = None,
        yt_tags: str | None = None,
        rutube_video_url: str | None = None,
        is_ad: bool = False,
        erid: str | None = None,
        ad_advertiser_name: str | None = None,
        ad_advertiser_inn: str | None = None,
        team_id: str | None = None,
        project_id: str | None = None,
        created_by_user_id: str | None = None,
        assignee_id: str | None = None,
        review_status: str = "draft",
    ) -> Post:
        from app.models.enums import (
            FBPostType,
            LIPostType,
            MAXPostType,
            TGPostType,
            VKPostType,
            YTPostType,
        )
        post = Post(
            id=_new_id(),
            content=content,
            platforms=platforms,
            media=media or [],
            status=PostStatus.SCHEDULED if schedule_at else PostStatus.DRAFT,
            scheduled_at=schedule_at,
            template_id=template_id,
            ai_generated=ai_generated,
            canva_design_id=canva_design_id,
            vk_post_type=vk_post_type or VKPostType.WALL_OWN,
            vk_community_id=vk_community_id,
            vk_photo_url=vk_photo_url,
            vk_video_link=vk_video_link,
            tg_post_type=tg_post_type or TGPostType.CHANNEL,
            tg_chat_id=tg_chat_id,
            tg_photo_url=tg_photo_url,
            fb_post_type=fb_post_type or FBPostType.PAGE_POST,
            fb_page_id=fb_page_id,
            fb_photo_url=fb_photo_url,
            li_post_type=li_post_type or LIPostType.TEXT,
            li_image_url=li_image_url,
            li_article_url=li_article_url,
            li_article_title=li_article_title,
            li_organization_id=li_organization_id,
            max_post_type=max_post_type or MAXPostType.CHANNEL,
            max_channel_id=max_channel_id,
            max_photo_url=max_photo_url,
            yt_post_type=yt_post_type or YTPostType.VIDEO,
            yt_video_url=yt_video_url,
            yt_title=yt_title,
            yt_description=yt_description,
            yt_tags=yt_tags,
            rutube_video_url=rutube_video_url,
            is_ad=is_ad,
            erid=erid,
            ad_advertiser_name=ad_advertiser_name,
            ad_advertiser_inn=ad_advertiser_inn,
            team_id=team_id,
            project_id=project_id,
            created_by_user_id=created_by_user_id,
            assignee_id=assignee_id,
            review_status=review_status,
        )
        self.posts[post.id] = post
        return post

    def get_post(self, post_id: str) -> Post | None:
        return self.posts.get(post_id)

    def list_posts(
        self,
        *,
        platform: Platform | None = None,
        status: PostStatus | None = None,
        team_id: str | None = None,
        project_id: str | None = None,
    ) -> list[Post]:
        result = [
            p for p in self.posts.values()
            if (not platform or platform in p.platforms)
            and (not status or p.status == status)
            and (not team_id or p.team_id == team_id)
            and (not project_id or p.project_id == project_id)
        ]
        result.sort(key=lambda p: p.created_at, reverse=True)
        return result

    def update_post(self, post_id: str, **kwargs: Any) -> Post | None:
        post = self.posts.get(post_id)
        if not post:
            return None
        for k, v in kwargs.items():
            if v is not None and hasattr(post, k):
                setattr(post, k, v)
        return post

    def delete_post(self, post_id: str) -> bool:
        return self.posts.pop(post_id, None) is not None

    def publish_post(self, post_id: str) -> Post | None:
        post = self.posts.get(post_id)
        if not post:
            return None
        post.status = PostStatus.PUBLISHED
        post.published_at = datetime.now()
        return post

    def get_scheduled_posts(self) -> list[Post]:
        return self.list_posts(status=PostStatus.SCHEDULED)

    def get_posts_for_date(
        self,
        date_str: str,
        *,
        team_id: str | None = None,
        project_id: str | None = None,
    ) -> list[Post]:
        return [
            p for p in self.posts.values()
            if p.scheduled_at and p.scheduled_at.strftime("%Y-%m-%d") == date_str
            and (not team_id or p.team_id == team_id)
            and (not project_id or p.project_id == project_id)
        ]

    # ── Templates ─────────────────────────────────────────────────

    # ── Workspace / auth helpers ─────────────────────────────────────────

    def get_user_by_email(self, email: str) -> User | None:
        normalized = email.strip().lower()
        return next((u for u in self.users.values() if u.email.lower() == normalized), None)

    def get_session_by_hash(self, token_hash: str) -> Session | None:
        return next((s for s in self.sessions.values() if s.token_hash == token_hash), None)

    def delete_session(self, session_id: str) -> None:
        if session_id in self.sessions:
            self.sessions.pop(session_id)

    def get_user_membership(self, user_id: str, team_id: str) -> TeamMembership | None:
        return next(
            (
                membership
                for membership in self.team_memberships.values()
                if membership.user_id == user_id and membership.team_id == team_id
            ),
            None,
        )

    def get_user_role(self, user_id: str, team_id: str) -> TeamRole | None:
        team = self.teams.get(team_id)
        if team and team.owner_id == user_id:
            return TeamRole.ADMIN
        membership = self.get_user_membership(user_id, team_id)
        return membership.role if membership else None

    def list_user_memberships(self, user_id: str) -> list[TeamMembership]:
        memberships = [m for m in self.team_memberships.values() if m.user_id == user_id]
        memberships.sort(key=lambda m: m.created_at)
        return memberships

    def list_projects_for_team(
        self, team_id: str, *, include_archived: bool = False
    ) -> list[Project]:
        projects = [
            p for p in self.projects.values()
            if p.team_id == team_id and (include_archived or p.status.value == "active")
        ]
        projects.sort(key=lambda p: p.created_at)
        return projects

    def user_can_access_team(self, user_id: str, team_id: str) -> bool:
        return self.get_user_role(user_id, team_id) is not None

    def user_can_access_project(self, user_id: str, project_id: str) -> bool:
        project = self.projects.get(project_id)
        return bool(project and self.user_can_access_team(user_id, project.team_id))

    def create_default_workspace_for_user(
        self, user: User, *, migrate_orphan_posts: bool = False
    ) -> tuple[Team, Project]:
        existing_memberships = self.list_user_memberships(user.id)
        if existing_memberships:
            team = self.teams[existing_memberships[0].team_id]
            projects = self.list_projects_for_team(team.id, include_archived=True)
            if projects:
                return team, projects[0]

        team = Team(id=_new_id(), name=f"{user.name}'s team", owner_id=user.id)
        project = Project(id=_new_id(), team_id=team.id, name="Default project")
        membership = TeamMembership(
            id=_new_id(),
            team_id=team.id,
            user_id=user.id,
            role=TeamRole.ADMIN,
        )
        self.teams[team.id] = team
        self.projects[project.id] = project
        self.team_memberships[membership.id] = membership

        if migrate_orphan_posts:
            for post in self.posts.values():
                if not post.team_id:
                    post.team_id = team.id
                if not post.project_id:
                    post.project_id = project.id
                if not post.created_by_user_id:
                    post.created_by_user_id = user.id

        return team, project

    def create_template(self, template: Template) -> Template:
        template.id = _new_id()
        template.created_at = datetime.now()
        template.updated_at = datetime.now()
        self.templates[template.id] = template
        return template

    def get_template(self, template_id: str) -> Template | None:
        return self.templates.get(template_id)

    def list_templates(
        self,
        *,
        category: str | None = None,
        platform: Platform | None = None,
        system_only: bool = False,
        user_only: bool = False,
        favorites_only: bool = False,
    ) -> list[Template]:
        return [
            t for t in self.templates.values()
            if (not category or t.category.value == category)
            and (not platform or platform in t.platforms)
            and (not system_only or t.is_system)
            and (not user_only or not t.is_system)
            and (not favorites_only or t.is_favorite)
        ]

    def update_template(self, template_id: str, **kwargs: Any) -> Template | None:
        tmpl = self.templates.get(template_id)
        if not tmpl:
            return None
        for k, v in kwargs.items():
            if v is not None and hasattr(tmpl, k):
                setattr(tmpl, k, v)
        tmpl.updated_at = datetime.now()
        return tmpl

    def delete_template(self, template_id: str) -> bool:
        tmpl = self.templates.get(template_id)
        if tmpl and tmpl.is_system:
            return False
        return self.templates.pop(template_id, None) is not None

    def toggle_favorite(self, template_id: str) -> Template | None:
        tmpl = self.templates.get(template_id)
        if not tmpl:
            return None
        tmpl.is_favorite = not tmpl.is_favorite
        return tmpl

    # ── Accounts ──────────────────────────────────────────────────

    def connect_account(
        self, platform: Platform, username: str, *, _skip_save: bool = False
    ) -> SocialAccount:
        acc = self.accounts[platform]
        acc.connected = True
        acc.username = username
        acc.connected_at = datetime.now()
        return acc

    def disconnect_account(self, platform: Platform, *, _skip_save: bool = False) -> SocialAccount:
        acc = self.accounts[platform]
        acc.connected = False
        acc.username = None
        acc.connected_at = None
        return acc

    def get_account(self, platform: Platform) -> SocialAccount:
        return self.accounts[platform]

    def list_accounts(self) -> list[SocialAccount]:
        return list(self.accounts.values())

    def set_vk_credentials(
        self, token: str, user_id: int, username: str, avatar: str | None = None
    ) -> SocialAccount:
        """Set VK token/user and connect the account atomically."""
        self.vk_token = token
        self.vk_user_id = user_id
        acc = self.connect_account(Platform.VK, username, _skip_save=True)
        if avatar:
            acc.avatar_url = avatar
        return acc

    def clear_vk_credentials(self) -> SocialAccount:
        """Clear VK credentials and disconnect."""
        self.vk_token = ""
        self.vk_user_id = 0
        acc = self.disconnect_account(Platform.VK, _skip_save=True)
        return acc

    def set_tg_credentials(
        self, bot_token: str, bot_username: str
    ) -> SocialAccount:
        """Set Telegram bot token and connect the account."""
        self.tg_bot_token = bot_token
        acc = self.connect_account(Platform.TELEGRAM, f"@{bot_username}", _skip_save=True)
        return acc

    def clear_tg_credentials(self) -> SocialAccount:
        """Clear Telegram credentials and disconnect."""
        self.tg_bot_token = ""
        self.tg_channels = []
        acc = self.disconnect_account(Platform.TELEGRAM, _skip_save=True)
        return acc

    def set_fb_credentials(
        self,
        user_token: str,
        username: str,
        avatar: str | None = None,
        pages: list[dict[str, Any]] | None = None,
    ) -> SocialAccount:
        """Set Facebook user token, pages, and connect the account."""
        self.fb_user_token = user_token
        self.fb_pages = [
            {
                "id": p["id"],
                "name": p["name"],
                "access_token": p["access_token"],
                "fan_count": p.get("fan_count", 0),
            }
            for p in (pages or [])
        ]
        acc = self.connect_account(Platform.FACEBOOK, username, _skip_save=True)
        if avatar:
            acc.avatar_url = avatar
        return acc

    def clear_fb_credentials(self) -> SocialAccount:
        """Clear Facebook credentials and disconnect."""
        self.fb_user_token = ""
        self.fb_pages = []
        acc = self.disconnect_account(Platform.FACEBOOK, _skip_save=True)
        return acc

    def set_twitter_credentials(
        self,
        access_token: str,
        refresh_token: str,
        username: str,
        avatar: str | None = None,
    ) -> SocialAccount:
        """Set X (Twitter) tokens and connect the account."""
        self.twitter_access_token = access_token
        self.twitter_refresh_token = refresh_token
        acc = self.connect_account(Platform.TWITTER, username, _skip_save=True)
        if avatar:
            acc.avatar_url = avatar
        return acc

    def clear_twitter_credentials(self) -> SocialAccount:
        """Clear Twitter credentials and disconnect."""
        self.twitter_access_token = ""
        self.twitter_refresh_token = ""
        acc = self.disconnect_account(Platform.TWITTER, _skip_save=True)
        return acc

    def set_li_credentials(
        self,
        access_token: str,
        person_id: str,
        username: str,
        avatar: str | None = None,
        organizations: list[dict[str, Any]] | None = None,
    ) -> SocialAccount:
        """Set LinkedIn access token, person ID, orgs, and connect the account."""
        self.li_access_token = access_token
        self.li_person_id = person_id
        self.li_organizations = [
            {"id": o["id"], "name": o["name"], "logo": o.get("logo")}
            for o in (organizations or [])
        ]
        acc = self.connect_account(Platform.LINKEDIN, username, _skip_save=True)
        if avatar:
            acc.avatar_url = avatar
        return acc

    def clear_li_credentials(self) -> SocialAccount:
        """Clear LinkedIn credentials and disconnect."""
        self.li_access_token = ""
        self.li_person_id = ""
        self.li_organizations = []
        acc = self.disconnect_account(Platform.LINKEDIN, _skip_save=True)
        return acc

    def add_tg_channel(self, channel: dict[str, Any]) -> None:
        """Add a Telegram channel/group to the saved list."""
        # Remove if already exists
        self.tg_channels = [c for c in self.tg_channels if c["id"] != channel["id"]]
        self.tg_channels.append(channel)

    def remove_tg_channel(self, chat_id: str) -> None:
        """Remove a saved channel/group."""
        self.tg_channels = [c for c in self.tg_channels if str(c["id"]) != str(chat_id)]

    # ── MAX ────────────────────────────────────────────────────────

    def set_max_credentials(
        self, bot_token: str, bot_name: str
    ) -> SocialAccount:
        """Set MAX bot token and connect the account."""
        self.max_bot_token = bot_token
        acc = self.connect_account(Platform.MAX, bot_name, _skip_save=True)
        return acc

    def clear_max_credentials(self) -> SocialAccount:
        """Clear MAX credentials and disconnect."""
        self.max_bot_token = ""
        self.max_channels = []
        acc = self.disconnect_account(Platform.MAX, _skip_save=True)
        return acc

    def add_max_channel(self, channel: dict[str, Any]) -> None:
        """Add a MAX channel to the saved list."""
        self.max_channels = [c for c in self.max_channels if c["id"] != channel["id"]]
        self.max_channels.append(channel)

    def remove_max_channel(self, channel_id: str) -> None:
        """Remove a saved MAX channel."""
        self.max_channels = [c for c in self.max_channels if str(c["id"]) != str(channel_id)]

    # ── YouTube ────────────────────────────────────────────────────

    def set_yt_credentials(
        self,
        access_token: str,
        refresh_token: str,
        channel_id: str,
        channel_title: str,
        thumbnail: str | None = None,
    ) -> SocialAccount:
        """Set YouTube tokens and connect the account."""
        self.yt_access_token = access_token
        self.yt_refresh_token = refresh_token
        self.yt_channel_id = channel_id
        acc = self.connect_account(Platform.YOUTUBE, channel_title, _skip_save=True)
        if thumbnail:
            acc.avatar_url = thumbnail
        return acc

    def clear_yt_credentials(self) -> SocialAccount:
        """Clear YouTube credentials and disconnect."""
        self.yt_access_token = ""
        self.yt_refresh_token = ""
        self.yt_channel_id = ""
        acc = self.disconnect_account(Platform.YOUTUBE, _skip_save=True)
        return acc

    def set_dzen_credentials(self, token: str, channel: str = "Dzen Channel") -> SocialAccount:
        """Set Dzen token and connect the account."""
        self.dzen_token = token
        self.dzen_channel = channel or "Dzen Channel"
        return self.connect_account(Platform.DZEN, self.dzen_channel, _skip_save=True)

    def clear_dzen_credentials(self) -> SocialAccount:
        """Clear Dzen credentials and disconnect."""
        self.dzen_token = ""
        self.dzen_channel = ""
        return self.disconnect_account(Platform.DZEN, _skip_save=True)

    def set_rutube_credentials(self, token: str, username: str = "RuTube") -> SocialAccount:
        """Set RuTube token and connect the account."""
        self.rutube_token = token
        return self.connect_account(Platform.RUTUBE, username or "RuTube", _skip_save=True)

    def clear_rutube_credentials(self) -> SocialAccount:
        """Clear RuTube credentials and disconnect."""
        self.rutube_token = ""
        return self.disconnect_account(Platform.RUTUBE, _skip_save=True)

    # ── Canva ──────────────────────────────────────────────────────

    def add_canva_design(self, design: CanvaDesign) -> CanvaDesign:
        self.canva_designs[design.id] = design
        return design

    def list_canva_designs(self) -> list[CanvaDesign]:
        return sorted(
            self.canva_designs.values(),
            key=lambda d: d.updated_at,
            reverse=True,
        )

    def get_canva_design(self, design_id: str) -> CanvaDesign | None:
        return self.canva_designs.get(design_id)

    def delete_canva_design(self, design_id: str) -> bool:
        return self.canva_designs.pop(design_id, None) is not None

    def set_canva_credentials(
        self, token: CanvaToken, user: CanvaUserProfile
    ) -> None:
        self.canva_token = token
        self.canva_user = user

    def clear_canva_credentials(self) -> None:
        self.canva_token = None
        self.canva_user = None
        self.canva_designs.clear()

    def is_canva_connected(self) -> bool:
        return self.canva_token is not None and self.canva_user is not None


def get_store() -> AppStore:
    """Return the singleton AppStore instance."""
    return store


store = AppStore()
