from fastapi import APIRouter

from . import accounts, ai, analytics, canva, facebook, linkedin, max, notifications, posts, scheduler, telegram, templates, twitter, vk, youtube
from . import (
    ab_testing,
    ai_images,
    ai_studio,
    autopilot,
    best_time,
    biolink,
    bulk,
    hashtags,
    inbox,
    integrations,
    mentions,
    photo_editor,
    reports,
    rss,
    team,
    watermark,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(posts.router)
api_router.include_router(templates.router)
api_router.include_router(ai.router)
api_router.include_router(analytics.router)
api_router.include_router(canva.router)
api_router.include_router(accounts.router)
api_router.include_router(scheduler.router)
api_router.include_router(notifications.router)
api_router.include_router(vk.router)
api_router.include_router(telegram.router)
api_router.include_router(facebook.router)
api_router.include_router(twitter.router)
api_router.include_router(linkedin.router)
api_router.include_router(max.router)
api_router.include_router(youtube.router)
# Competitive features
api_router.include_router(inbox.router)
api_router.include_router(ab_testing.router)
api_router.include_router(best_time.router)
api_router.include_router(photo_editor.router)
api_router.include_router(reports.router)
api_router.include_router(team.router)
api_router.include_router(rss.router)
api_router.include_router(mentions.router)
api_router.include_router(integrations.router)
api_router.include_router(hashtags.router)
api_router.include_router(biolink.router)
api_router.include_router(bulk.router)
api_router.include_router(watermark.router)
api_router.include_router(ai_images.router)
api_router.include_router(ai_studio.router)
api_router.include_router(autopilot.router)
