"""Models for AI Studio — multi-modal AI content creation pipeline."""
from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field

# ── Enums ─────────────────────────────────────────────────────

class AIProvider(str, Enum):
    QWEN = "qwen"
    GEMINI = "gemini"
    GROQ = "groq"


class VideoStatus(str, Enum):
    DRAFT = "draft"
    GENERATING = "generating"
    COMPOSING = "composing"
    READY = "ready"
    FAILED = "failed"


class VoiceLanguage(str, Enum):
    RU = "ru"
    EN = "en"


class MusicGenre(str, Enum):
    POP = "pop"
    LOFI = "lofi"
    CINEMATIC = "cinematic"
    ELECTRONIC = "electronic"
    AMBIENT = "ambient"
    CORPORATE = "corporate"
    UPBEAT = "upbeat"


class AvatarStyle(str, Enum):
    REALISTIC = "realistic"
    CARTOON = "cartoon"
    ANIME = "anime"
    BUSINESS = "business"
    CREATIVE = "creative"


# ── Requests ──────────────────────────────────────────────────

class StudioTextRequest(BaseModel):
    """Generate text/script with OpenRouter."""
    prompt: str
    type: str = "script"  # script, caption, voiceover, description
    language: str = "ru"
    max_length: int = 1000


class StudioImageRequest(BaseModel):
    """Generate image with OpenRouter-assisted local rendering."""
    prompt: str
    style: str = "photo"
    width: int = 1024
    height: int = 1024
    setting_instructions: list[str] = Field(default_factory=list)
    custom_ai_wishes: str | None = Field(default=None, max_length=4000)


class StudioVoiceRequest(BaseModel):
    """Generate voiceover / TTS."""
    text: str
    language: VoiceLanguage = VoiceLanguage.RU


class StudioMusicRequest(BaseModel):
    """Generate background music."""
    prompt: str = "upbeat background music for social media"
    genre: MusicGenre = MusicGenre.CORPORATE
    duration_seconds: int = 15


class StudioSoundRequest(BaseModel):
    """Generate sound effects."""
    prompt: str  # e.g. "notification chime", "whoosh transition"


class StudioAvatarRequest(BaseModel):
    """Generate AI avatar image."""
    description: str = "professional social media manager"
    style: AvatarStyle = AvatarStyle.REALISTIC
    gender: str = "neutral"  # male, female, neutral


class StudioVideoRequest(BaseModel):
    """Create video from AI pipeline — orchestrates all models."""
    topic: str
    style: str = "social_reel"  # social_reel, presentation, promo, story
    duration_seconds: int = 15  # 5, 10, 15, 30
    voice_enabled: bool = True
    music_enabled: bool = True
    music_genre: MusicGenre = MusicGenre.CORPORATE
    avatar_enabled: bool = False
    avatar_style: AvatarStyle = AvatarStyle.REALISTIC
    language: VoiceLanguage = VoiceLanguage.RU
    num_scenes: int = 3


# ── Response / Project Models ─────────────────────────────────

class GeneratedAsset(BaseModel):
    """A single generated asset (image, audio, etc.)."""
    id: str
    type: str  # text, image, voice, music, sound, avatar
    url: str | None = None
    content: str | None = None  # for text assets
    prompt: str = ""
    duration_seconds: float | None = None
    created_at: datetime = Field(default_factory=datetime.now)


class VideoScene(BaseModel):
    """A scene in the video project."""
    index: int
    text: str = ""
    image_url: str | None = None
    voice_url: str | None = None
    duration_seconds: float = 5.0


class VideoProject(BaseModel):
    """Full video project with all generated assets."""
    id: str
    title: str
    topic: str
    status: VideoStatus = VideoStatus.DRAFT
    style: str = "social_reel"
    scenes: list[VideoScene] = Field(default_factory=list)
    script: str | None = None
    music_url: str | None = None
    avatar_url: str | None = None
    video_url: str | None = None
    assets: list[GeneratedAsset] = Field(default_factory=list)
    error: str | None = None
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)
