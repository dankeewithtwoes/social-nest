from __future__ import annotations

from enum import Enum


class Platform(str, Enum):
    TWITTER = "twitter"
    INSTAGRAM = "instagram"
    LINKEDIN = "linkedin"
    TELEGRAM = "telegram"
    FACEBOOK = "facebook"
    VK = "vk"
    MAX = "max"
    YOUTUBE = "youtube"
    DZEN = "dzen"
    RUTUBE = "rutube"


class PostStatus(str, Enum):
    DRAFT = "draft"
    SCHEDULED = "scheduled"
    PUBLISHED = "published"
    FAILED = "failed"


class TemplateCategory(str, Enum):
    SELLING = "selling"
    INFORMATIONAL = "informational"
    ENTERTAINING = "entertaining"
    STORIES = "stories"
    ANNOUNCEMENTS = "announcements"
    TESTIMONIALS = "testimonials"
    BEHIND_SCENES = "behind_scenes"
    EDUCATIONAL = "educational"
    MOTIVATIONAL = "motivational"
    SEASONAL = "seasonal"
    CUSTOM = "custom"


class ToneOfVoice(str, Enum):
    PROFESSIONAL = "professional"
    FRIENDLY = "friendly"
    HUMOROUS = "humorous"
    INSPIRING = "inspiring"
    PROVOCATIVE = "provocative"
    EXPERT = "expert"
    CASUAL = "casual"


class PostGoal(str, Enum):
    SELL = "sell"
    INFORM = "inform"
    ENTERTAIN = "entertain"
    ENGAGE = "engage"
    EDUCATE = "educate"


class ContentLength(str, Enum):
    SHORT = "short"
    MEDIUM = "medium"
    LONG = "long"


class AIRequestType(str, Enum):
    GENERATE = "generate"
    ADAPT = "adapt"
    IMPROVE = "improve"
    IDEAS = "ideas"


class AnalyticsPeriod(str, Enum):
    WEEK = "7d"
    MONTH = "30d"
    QUARTER = "90d"
    ALL = "all"

    @property
    def days(self) -> int:
        return {self.WEEK: 7, self.MONTH: 30, self.QUARTER: 90, self.ALL: 365}[self]


class NotificationType(str, Enum):
    SCHEDULED_REMINDER = "scheduled_reminder"
    PUBLISH_SUCCESS = "publish_success"
    PUBLISH_ERROR = "publish_error"
    WEEKLY_REPORT = "weekly_report"


class MediaType(str, Enum):
    IMAGE = "image"
    VIDEO = "video"


class VKPostType(str, Enum):
    WALL_OWN = "wall_own"
    WALL_COMMUNITY = "wall_community"
    STORY = "story"
    VIDEO = "video"


class TGPostType(str, Enum):
    CHANNEL = "channel"
    GROUP = "group"


class FBPostType(str, Enum):
    PAGE_POST = "page_post"
    PAGE_STORY = "page_story"


class LIPostType(str, Enum):
    TEXT = "text"
    ARTICLE = "article"
    IMAGE = "image"


class MAXPostType(str, Enum):
    CHANNEL = "channel"
    CHAT = "chat"


class YTPostType(str, Enum):
    VIDEO = "video"
    SHORT = "short"
