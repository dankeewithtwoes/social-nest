from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException

from app.models.ai import AIGenerationRequest
from app.models.enums import ContentLength, Platform, PostGoal, ToneOfVoice
from app.models.features import (
    AutoPostCampaign,
    CreateAutoPostCampaignRequest,
    UpdateAutoPostCampaignRequest,
)
from app.services import ai_service
from app.store.store import store

router = APIRouter(prefix="/autopilot", tags=["autopilot"])


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _coerce_tone(value: str) -> ToneOfVoice:
    try:
        return ToneOfVoice(value)
    except Exception:
        return ToneOfVoice.FRIENDLY


def _coerce_goal(value: str) -> PostGoal:
    try:
        return PostGoal(value)
    except Exception:
        return PostGoal.INFORM


@router.get("/campaigns")
async def list_campaigns() -> Any:
    campaigns = sorted(
        store.auto_post_campaigns.values(),
        key=lambda campaign: campaign.created_at,
        reverse=True,
    )
    return {"campaigns": [campaign.model_dump() for campaign in campaigns]}


@router.post("/campaigns")
async def create_campaign(req: CreateAutoPostCampaignRequest) -> Any:
    campaign = AutoPostCampaign(
        id=_new_id(),
        name=req.name,
        topic=req.topic,
        platforms=req.platforms,
        tone=req.tone,
        goal=req.goal,
        frequency=req.frequency,
        posts_per_run=req.posts_per_run,
        auto_publish=req.auto_publish,
        require_approval=req.require_approval,
    )
    store.auto_post_campaigns[campaign.id] = campaign
    await store.save_async()
    return campaign.model_dump()


@router.patch("/campaigns/{campaign_id}")
async def update_campaign(campaign_id: str, req: UpdateAutoPostCampaignRequest) -> Any:
    campaign = store.auto_post_campaigns.get(campaign_id)
    if not campaign:
        raise HTTPException(404, "Campaign not found")

    for key, value in req.model_dump(exclude_none=True).items():
        setattr(campaign, key, value)

    await store.save_async()
    return campaign.model_dump()


@router.delete("/campaigns/{campaign_id}")
async def delete_campaign(campaign_id: str) -> Any:
    if campaign_id not in store.auto_post_campaigns:
        raise HTTPException(404, "Campaign not found")
    store.auto_post_campaigns.pop(campaign_id)
    await store.save_async()
    return {"ok": True}


@router.post("/campaigns/{campaign_id}/run")
async def run_campaign(campaign_id: str) -> Any:
    campaign = store.auto_post_campaigns.get(campaign_id)
    if not campaign:
        raise HTTPException(404, "Campaign not found")

    if not campaign.active:
        raise HTTPException(400, "Campaign is inactive")

    generation = await ai_service.generate_post(
        AIGenerationRequest(
            topic=campaign.topic,
            platforms=campaign.platforms or [Platform.TELEGRAM],
            tone=_coerce_tone(campaign.tone),
            goal=_coerce_goal(campaign.goal),
            length=ContentLength.MEDIUM,
            add_emojis=True,
            add_hashtags=True,
            add_cta=True,
        )
    )

    created_posts = []
    variants = generation.variants[: campaign.posts_per_run]
    if not variants:
        raise HTTPException(500, "AI generation returned no variants")

    for index, variant in enumerate(variants):
        suffix = ""
        if generation.hashtags:
            suffix = "\n\n" + " ".join(generation.hashtags[:5])
        if generation.suggested_cta:
            suffix += "\n\n" + generation.suggested_cta

        scheduled_at = None
        if not campaign.auto_publish and not campaign.require_approval:
            scheduled_at = datetime.now() + timedelta(hours=index + 1)

        post = store.create_post(
            content=(variant + suffix).strip(),
            platforms=campaign.platforms,
            schedule_at=scheduled_at,
            ai_generated=True,
        )

        if campaign.auto_publish and not campaign.require_approval:
            store.publish_post(post.id)
            post = store.get_post(post.id)  # type: ignore[assignment]

        if post:
            created_posts.append(post.model_dump())

    campaign.last_run_at = datetime.now()
    campaign.posts_created += len(created_posts)
    await store.save_async()

    return {
        "ok": True,
        "campaign": campaign.model_dump(),
        "created_posts": created_posts,
        "mode": (
            "published"
            if campaign.auto_publish and not campaign.require_approval
            else "approval_queue"
            if campaign.require_approval
            else "scheduled"
        ),
    }


@router.get("/overview")
async def autopilot_overview() -> Any:
    campaigns = list(store.auto_post_campaigns.values())
    active = [campaign for campaign in campaigns if campaign.active]
    approval_queue = len([post for post in store.posts.values() if post.ai_generated and post.status.value == "draft"])
    scheduled = len([post for post in store.posts.values() if post.ai_generated and post.status.value == "scheduled"])
    published = len([post for post in store.posts.values() if post.ai_generated and post.status.value == "published"])

    return {
        "campaigns_total": len(campaigns),
        "campaigns_active": len(active),
        "posts_created": sum(campaign.posts_created for campaign in campaigns),
        "approval_queue": approval_queue,
        "scheduled_ai_posts": scheduled,
        "published_ai_posts": published,
    }
