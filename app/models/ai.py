from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.models.ai_settings import AIRequestSettings

from .enums import (
    AIRequestType,
    ContentLength,
    Platform,
    PostGoal,
    ToneOfVoice,
)


class AIGenerationRequest(BaseModel):
    type: AIRequestType = AIRequestType.GENERATE
    input: str | None = None
    topic: str | None = None
    platforms: list[Platform] = Field(default_factory=lambda: [Platform.INSTAGRAM])
    tone: ToneOfVoice = ToneOfVoice.FRIENDLY
    goal: PostGoal = PostGoal.INFORM
    post_style: str = "selling"
    length: ContentLength = ContentLength.MEDIUM
    add_emojis: bool = True
    add_hashtags: bool = True
    add_cta: bool = False
    setting_instructions: list[str] = Field(default_factory=list)
    custom_ai_wishes: str | None = Field(default=None, max_length=4000)
    settings: AIRequestSettings | None = None


class AIAdaptRequest(BaseModel):
    content: str
    from_platform: Platform
    to_platform: Platform


class AIImproveRequest(BaseModel):
    content: str
    improvements: list[str]


class AIIdeasRequest(BaseModel):
    niche: str
    period: Literal["week", "month"] = "week"


class AIHashtagsRequest(BaseModel):
    content: str
    platform: Platform


class AIGenerationResponse(BaseModel):
    variants: list[str]
    hashtags: list[str] = Field(default_factory=list)
    suggested_cta: str | None = None


class ContentIdea(BaseModel):
    day: int
    topic: str
    content_type: str
    description: str
    recommended_platform: Platform


class AIIdeasResponse(BaseModel):
    ideas: list[ContentIdea]


# ── Image Generation ──────────────────────────────────────────

class ImageGenerationRequest(BaseModel):
    prompt: str = Field(..., description="Image prompt in any language")
    width: int = Field(default=512, ge=256, le=1024, description="Image width in pixels")
    height: int = Field(default=512, ge=256, le=1024, description="Image height in pixels")
    model: Literal["flux", "stable-diffusion"] = "flux"


class ImageGenerationResponse(BaseModel):
    url: str = Field(..., description="Generated image URL")
    model: str
    prompt: str
    width: int
    height: int
    generated_at: str


# ── Text-to-Speech ────────────────────────────────────────────

class TTSRequest(BaseModel):
    text: str = Field(..., description="Text to synthesize")
    language: str = Field(default="rus", description="Language code, for example rus or eng")
    model: Literal["mms", "bark"] = "mms"


class TTSResponse(BaseModel):
    url: str = Field(..., description="Generated audio URL")
    model: str
    language: str
    text: str
    duration_seconds: int | None = None


# ── Music Generation ──────────────────────────────────────────

class MusicGenerationRequest(BaseModel):
    prompt: str = Field(..., description="Music prompt: genre, mood, instruments")
    duration: int = Field(default=10, ge=5, le=30, description="Duration in seconds")


class MusicGenerationResponse(BaseModel):
    url: str = Field(..., description="Generated music URL")
    prompt: str
    duration: int
    generated_at: str
