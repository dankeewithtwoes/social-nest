from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from .enums import (
    AIRequestType,
    ContentLength,
    Platform,
    PostGoal,
    ToneOfVoice,
)


class AIGenerationRequest(BaseModel):
    type: AIRequestType = AIRequestType.GENERATE
    input: Optional[str] = None
    topic: Optional[str] = None
    platforms: list[Platform] = Field(default_factory=lambda: [Platform.INSTAGRAM])
    tone: ToneOfVoice = ToneOfVoice.FRIENDLY
    goal: PostGoal = PostGoal.INFORM
    length: ContentLength = ContentLength.MEDIUM
    add_emojis: bool = True
    add_hashtags: bool = True
    add_cta: bool = False


class AIAdaptRequest(BaseModel):
    content: str
    from_platform: Platform
    to_platform: Platform


class AIImproveRequest(BaseModel):
    content: str
    improvements: list[str]


class AIIdeasRequest(BaseModel):
    niche: str
    period: str = "week"  # week | month


class AIHashtagsRequest(BaseModel):
    content: str
    platform: Platform


class AIGenerationResponse(BaseModel):
    variants: list[str]
    hashtags: list[str] = Field(default_factory=list)
    suggested_cta: Optional[str] = None


class ContentIdea(BaseModel):
    day: int
    topic: str
    content_type: str
    description: str
    recommended_platform: Platform


class AIIdeasResponse(BaseModel):
    ideas: list[ContentIdea]
