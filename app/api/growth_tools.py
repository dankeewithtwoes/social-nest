"""Growth tools API: brand voice, risk checks, and evergreen recycling."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services import growth_tools_service as service
from app.store.store import store

router = APIRouter(tags=["growth-tools"])


class BrandVoiceAnalyzeRequest(BaseModel):
    """Additional samples for brand voice analysis."""

    samples: list[str] = Field(default_factory=list, max_length=50)


class BrandVoiceGenerateRequest(BaseModel):
    """Request to generate content using the stored brand voice."""

    topic: str = Field(min_length=1, max_length=500)
    platform: str | None = None
    variants: int = Field(default=2, ge=1, le=5)


class RiskCheckRequest(BaseModel):
    """Request to check or fix post publication risks."""

    content: str = Field(min_length=1, max_length=10000)
    platforms: list[str] = Field(default_factory=list, max_length=10)
    is_ad: bool = False


class EvergreenRecycleRequest(BaseModel):
    """Request to refresh an existing evergreen post."""

    post_id: str = Field(min_length=1)
    create_draft: bool = True


@router.get("/brand-voice/profile")
async def get_brand_voice_profile() -> dict[str, Any]:
    """Return the current persisted brand voice profile."""
    return {"profile": getattr(store, "brand_voice_profile", {}) or {}}


@router.post("/brand-voice/analyze")
async def analyze_brand_voice(req: BrandVoiceAnalyzeRequest) -> dict[str, Any]:
    """Analyze brand voice from stored posts and optional samples."""
    profile = await service.analyze_brand_voice(req.samples)
    return {"profile": profile}


@router.post("/brand-voice/generate")
async def generate_brand_voice_post(req: BrandVoiceGenerateRequest) -> dict[str, Any]:
    """Generate content variants using the stored brand voice."""
    return await service.generate_in_brand_voice(
        topic=req.topic,
        platform=req.platform,
        variants=req.variants,
    )


@router.post("/risk-check")
async def check_risk(req: RiskCheckRequest) -> dict[str, Any]:
    """Check content for publishing and compliance risks."""
    return service.risk_check(req.content, req.platforms, is_ad=req.is_ad)


@router.post("/risk-check/fix")
async def fix_risk(req: RiskCheckRequest) -> dict[str, Any]:
    """Return a safer rewrite for risky content."""
    return await service.risk_fix(req.content, req.platforms, is_ad=req.is_ad)


@router.get("/evergreen/candidates")
async def get_evergreen_candidates(
    min_age_days: int = 30,
    limit: int = 10,
) -> dict[str, Any]:
    """Return older posts that can be recycled into fresh drafts."""
    return {
        "candidates": service.evergreen_candidates(
            min_age_days=min_age_days,
            limit=limit,
        )
    }


@router.post("/evergreen/recycle")
async def recycle_evergreen_post(req: EvergreenRecycleRequest) -> dict[str, Any]:
    """Refresh a stored post and optionally create a new draft."""
    try:
        return await service.recycle_post(req.post_id, req.create_draft)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Post not found") from exc
