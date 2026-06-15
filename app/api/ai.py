from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from app.constants.ai_setting_presets import get_ai_setting_presets
from app.models.ai import (
    AIAdaptRequest,
    AIGenerationRequest,
    AIGenerationResponse,
    AIHashtagsRequest,
    AIIdeasRequest,
    AIIdeasResponse,
    AIImproveRequest,
)
from app.services import ai_service

router = APIRouter(prefix="/ai", tags=["AI Generation"])


@router.get("/settings-presets")
async def list_setting_presets() -> Any:
    """Return detailed AI setting instructions for all frontend controls."""
    return {"categories": get_ai_setting_presets()}


@router.post("/generate", response_model=AIGenerationResponse)
async def generate_post(req: AIGenerationRequest) -> Any:
    """Generate post content with AI.

    Provide topic, platforms, tone, goal, and length to get 3 variants.
    """
    return await ai_service.generate_post(req)


@router.post("/adapt", response_model=AIGenerationResponse)
async def adapt_post(req: AIAdaptRequest) -> Any:
    """Adapt a post from one platform to another.

    Adjusts content length, tone, and hashtags for the target platform.
    """
    return await ai_service.adapt_post(req)


@router.post("/improve", response_model=AIGenerationResponse)
async def improve_post(req: AIImproveRequest) -> Any:
    """Improve existing post content.

    Specify improvements like: 'add emojis', 'make it catchier',
    'add storytelling', 'fix grammar'.
    """
    return await ai_service.improve_post(req)


@router.post("/ideas", response_model=AIIdeasResponse)
async def generate_ideas(req: AIIdeasRequest) -> Any:
    """Generate a content plan for a week or month.

    Provide your niche/business topic and period (week/month).
    """
    return await ai_service.generate_ideas(req)


@router.post("/hashtags")
async def generate_hashtags(req: AIHashtagsRequest) -> Any:
    """Generate relevant hashtags for a post.

    Automatically adjusts count for each platform:
    Instagram: 20-30, Twitter: 2-3, LinkedIn: 3-5.
    """
    tags = await ai_service.generate_hashtags(req)
    return {"hashtags": tags}
