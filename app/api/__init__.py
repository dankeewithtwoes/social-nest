"""API router registry."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from . import (
    ab_testing,
    accounts,
    admin,
    ai,
    ai_images,
    ai_studio,
    analytics,
    auth,
    autopilot,
    best_time,
    billing,
    biolink,
    bulk,
    calendar,
    canva,
    dzen,
    facebook,
    growth_tools,
    hashtags,
    inbox,
    integrations,
    jobs,
    linkedin,
    max,
    media,
    mentions,
    n8n,
    notifications,
    ord,
    photo_editor,
    posts,
    reels,
    reports,
    rss,
    rutube,
    scheduler,
    team,
    telegram,
    templates,
    twitter,
    video_editor,
    vk,
    watermark,
    youtube,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(n8n.callback_router)
api_router.include_router(n8n.public_router)
protected_router = APIRouter(dependencies=[Depends(auth.get_current_user)])

for router in (
    posts.router,
    templates.router,
    ai.router,
    media.router,
    analytics.router,
    admin.router,
    canva.router,
    billing.router,
    accounts.router,
    scheduler.router,
    calendar.router,
    notifications.router,
    vk.router,
    telegram.router,
    facebook.router,
    twitter.router,
    linkedin.router,
    max.router,
    youtube.router,
    dzen.router,
    rutube.router,
    ord.router,
    jobs.router,
    reels.router,
    inbox.router,
    ab_testing.router,
    best_time.router,
    photo_editor.router,
    video_editor.router,
    growth_tools.router,
    reports.router,
    team.router,
    rss.router,
    mentions.router,
    integrations.router,
    hashtags.router,
    biolink.router,
    bulk.router,
    watermark.router,
    ai_images.router,
    ai_studio.router,
    n8n.router,
    autopilot.router,
):
    protected_router.include_router(router)

api_router.include_router(protected_router)

__all__ = ["api_router"]
