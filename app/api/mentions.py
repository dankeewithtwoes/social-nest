"""Mention monitoring with honest demo seeding until listening APIs are connected."""

from __future__ import annotations

import random
import uuid
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.models.enums import Platform
from app.models.features import CreateKeywordRequest, Mention, MentionSentiment, MonitorKeyword
from app.store.store import store

router = APIRouter(prefix="/mentions", tags=["mentions"])

_DEMO_AUTHORS = [
    ("alice_digital", "Alice D."),
    ("marketing_pro", "Marketing Pro"),
    ("tech_reviewer", "Tech Reviewer"),
    ("content_queen", "Content Queen"),
    ("smm_expert", "SMM Expert"),
    ("digital_nomad", "Digital Nomad"),
    ("brand_analyst", "Brand Analyst"),
    ("social_guru", "Social Guru"),
]

_MENTION_REQUIREMENTS = {
    Platform.TWITTER: {
        "platform": Platform.TWITTER.value,
        "message": (
            "Connect official search/listening APIs for X: recent search, "
            "mentions, tweet.read, users.read."
        ),
        "required": ["TWITTER_CLIENT_ID", "TWITTER_CLIENT_SECRET", "tweet.read/users.read"],
    },
    Platform.INSTAGRAM: {
        "platform": Platform.INSTAGRAM.value,
        "message": (
            "Connect official search/listening APIs for Instagram through "
            "Meta Graph API and Business/Creator accounts."
        ),
        "required": ["FACEBOOK_APP_ID", "FACEBOOK_APP_SECRET", "instagram_basic"],
    },
    Platform.FACEBOOK: {
        "platform": Platform.FACEBOOK.value,
        "message": "Connect official search/listening APIs for Facebook Pages and page mentions.",
        "required": ["FACEBOOK_APP_ID", "FACEBOOK_APP_SECRET", "pages_read_engagement"],
    },
    Platform.VK: {
        "platform": Platform.VK.value,
        "message": "Connect official search/listening APIs for VK wall/search monitoring.",
        "required": ["VK_SERVICE_KEY or user token", "wall/search permissions"],
    },
    Platform.TELEGRAM: {
        "platform": Platform.TELEGRAM.value,
        "message": "Connect Telegram Bot API and add the bot to monitored public channels/chats.",
        "required": ["TELEGRAM_BOT_TOKEN", "channel/chat access"],
    },
}


@router.get("/keywords")
async def list_keywords() -> dict[str, Any]:
    keywords = sorted(
        store.monitor_keywords.values(),
        key=lambda keyword: keyword.created_at,
        reverse=True,
    )
    return {"keywords": [keyword.model_dump() for keyword in keywords]}


@router.post("/keywords")
async def add_keyword(req: CreateKeywordRequest) -> dict[str, Any]:
    keyword = MonitorKeyword(
        id=uuid.uuid4().hex[:12],
        keyword=req.keyword,
        platforms=req.platforms,
    )
    store.monitor_keywords[keyword.id] = keyword
    await store.save_async()
    return keyword.model_dump()


@router.delete("/keywords/{keyword_id}")
async def remove_keyword(keyword_id: str) -> dict[str, Any]:
    if keyword_id not in store.monitor_keywords:
        raise HTTPException(404, "Keyword not found")
    keyword = store.monitor_keywords.pop(keyword_id)
    to_remove = [
        mention_id
        for mention_id, mention in store.mentions.items()
        if mention.keyword == keyword.keyword
    ]
    for mention_id in to_remove:
        store.mentions.pop(mention_id, None)
    await store.save_async()
    return {"ok": True}


@router.get("/")
async def list_mentions(
    keyword: str | None = None,
    sentiment: MentionSentiment | None = None,
    platform: Platform | None = None,
    unread_only: bool = False,
    limit: int = Query(50, le=200),
) -> dict[str, Any]:
    mentions = list(store.mentions.values())
    if keyword:
        mentions = [mention for mention in mentions if mention.keyword == keyword]
    if sentiment:
        mentions = [mention for mention in mentions if mention.sentiment == sentiment]
    if platform:
        mentions = [mention for mention in mentions if mention.platform == platform]
    if unread_only:
        mentions = [mention for mention in mentions if not mention.read]
    mentions.sort(key=lambda mention: mention.created_at, reverse=True)
    return {
        "mentions": [mention.model_dump() for mention in mentions[:limit]],
        "total": len(mentions),
    }


@router.post("/check")
async def check_mentions() -> dict[str, Any]:
    """Seed clearly marked demo mentions until real listening APIs are connected."""
    new_count = 0
    requirements: dict[str, dict[str, Any]] = {}
    for keyword in store.monitor_keywords.values():
        if not keyword.active:
            continue
        platforms = keyword.platforms or [Platform.TWITTER, Platform.VK, Platform.TELEGRAM]
        for platform in platforms:
            requirement = _MENTION_REQUIREMENTS.get(platform)
            if requirement:
                requirements[platform.value] = requirement
        demo_mentions = _generate_demo_mentions(
            keyword.keyword,
            platforms=platforms,
            count=random.randint(2, 5),
        )
        for mention in demo_mentions:
            store.mentions[mention.id] = mention
            new_count += 1
        keyword.mentions_count += len(demo_mentions)

    await store.save_async()
    return {
        "new_mentions": new_count,
        "demo_seeded": True,
        "requires_connection": list(requirements.values()),
    }


@router.patch("/{mention_id}/read")
async def mark_read(mention_id: str) -> dict[str, Any]:
    mention = store.mentions.get(mention_id)
    if not mention:
        raise HTTPException(404, "Mention not found")
    mention.read = True
    await store.save_async()
    return {"ok": True}


@router.get("/dashboard")
async def mentions_dashboard() -> dict[str, Any]:
    """Overview dashboard for mention monitoring."""
    by_sentiment = {sentiment.value: 0 for sentiment in MentionSentiment}
    by_platform: dict[str, int] = {}
    for mention in store.mentions.values():
        by_sentiment[mention.sentiment.value] += 1
        platform = mention.platform.value
        by_platform[platform] = by_platform.get(platform, 0) + 1

    return {
        "total_mentions": len(store.mentions),
        "unread": sum(1 for mention in store.mentions.values() if not mention.read),
        "by_sentiment": by_sentiment,
        "by_platform": by_platform,
        "keywords_count": len(store.monitor_keywords),
    }


def _generate_demo_mentions(
    keyword: str,
    *,
    platforms: list[Platform],
    count: int = 5,
) -> list[Mention]:
    texts = [
        f"Really impressed with {keyword} - great tool for SMM!",
        f"Has anyone tried {keyword}? Looking for reviews.",
        f"Just switched to {keyword} from Buffer, loving it so far.",
        f"The new update of {keyword} is a bit buggy...",
        f"Comparing {keyword} with other SMM tools in our agency.",
        f"{keyword} saves me hours every week on content planning.",
        f"Not sure about {keyword} pricing, seems expensive.",
        f"Tutorial: How to use {keyword} for maximum efficiency.",
    ]
    mentions: list[Mention] = []
    safe_platforms = platforms or [Platform.TWITTER]
    for text in texts[: min(count, len(texts))]:
        author_handle, _ = random.choice(_DEMO_AUTHORS)
        mentions.append(
            Mention(
                id=uuid.uuid4().hex[:12],
                platform=random.choice(safe_platforms),
                author=f"@{author_handle}",
                author_avatar=None,
                text=text,
                url=f"https://example.com/post/{uuid.uuid4().hex[:8]}",
                sentiment=_local_sentiment(text),
                keyword=keyword,
                created_at=datetime.now() - timedelta(hours=random.randint(1, 72)),
            )
        )
    return mentions


def _local_sentiment(text: str) -> MentionSentiment:
    lowered = text.lower()
    if any(word in lowered for word in ("great", "loving", "saves", "impressed")):
        return MentionSentiment.POSITIVE
    if any(word in lowered for word in ("buggy", "expensive", "not sure")):
        return MentionSentiment.NEGATIVE
    return MentionSentiment.NEUTRAL
