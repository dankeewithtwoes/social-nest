"""Unified inbox for comments, DMs, mentions, and reply drafts."""

from __future__ import annotations

import random
import uuid
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.models.enums import Platform
from app.models.features import InboxMessage, InboxReplyRequest
from app.store.store import store

router = APIRouter(prefix="/inbox", tags=["inbox"])

_DEMO_MESSAGES = [
    ("comment", "Great post! Very helpful content.", "@social_fan"),
    ("dm", "Hi, I'd like to discuss a collaboration.", "@brand_partner"),
    ("mention", "Check out this amazing tool by @yourapp", "@tech_reviewer"),
    ("comment", "Can you share more details about pricing?", "@curious_user"),
    ("dm", "Love your content, keep it up!", "@loyal_follower"),
    ("mention", "Best SMM tool I've used this year", "@smm_specialist"),
    ("comment", "This is exactly what I needed, thanks!", "@happy_customer"),
    ("dm", "Do you offer API access for custom integrations?", "@developer_guy"),
]

_REPLY_REQUIREMENTS = {
    Platform.INSTAGRAM: {
        "platform": Platform.INSTAGRAM.value,
        "message": (
            "Подключите Meta Graph API для Instagram Business/Creator: "
            "pages_show_list, instagram_basic, instagram_manage_comments."
        ),
        "required": ["FACEBOOK_APP_ID", "FACEBOOK_APP_SECRET", "Instagram Business/Creator"],
    },
    Platform.FACEBOOK: {
        "platform": Platform.FACEBOOK.value,
        "message": (
            "Подключите Meta Graph API для Facebook Pages: "
            "pages_manage_engagement, pages_read_engagement."
        ),
        "required": ["FACEBOOK_APP_ID", "FACEBOOK_APP_SECRET", "Page access token"],
    },
    Platform.TWITTER: {
        "platform": Platform.TWITTER.value,
        "message": "Подключите X API OAuth 2.0 с правами tweet.write и dm.write.",
        "required": ["TWITTER_CLIENT_ID", "TWITTER_CLIENT_SECRET", "tweet.write/dm.write"],
    },
    Platform.VK: {
        "platform": Platform.VK.value,
        "message": "Подключите VK token с правами wall/messages для ответа из Social Nest.",
        "required": ["VK_APP_ID or VK_SERVICE_KEY", "messages/wall scope"],
    },
    Platform.TELEGRAM: {
        "platform": Platform.TELEGRAM.value,
        "message": (
            "Подключите Telegram Bot API и добавьте бота в канал/чат "
            "с правом писать сообщения."
        ),
        "required": ["TELEGRAM_BOT_TOKEN", "chat/channel id"],
    },
}


@router.get("/")
async def list_messages(
    platform: Platform | None = None,
    type: str | None = None,
    unread_only: bool = False,
    limit: int = Query(50, le=200),
) -> dict[str, Any]:
    messages = list(store.inbox_messages.values())
    if platform:
        messages = [message for message in messages if message.platform == platform]
    if type:
        messages = [message for message in messages if message.type == type]
    if unread_only:
        messages = [message for message in messages if not message.read]
    messages.sort(key=lambda message: message.created_at, reverse=True)
    return {
        "messages": [message.model_dump() for message in messages[:limit]],
        "total": len(messages),
    }


@router.get("/stats")
async def inbox_stats() -> dict[str, Any]:
    by_type: dict[str, int] = {}
    by_platform: dict[str, int] = {}
    for message in store.inbox_messages.values():
        by_type[message.type] = by_type.get(message.type, 0) + 1
        by_platform[message.platform.value] = by_platform.get(message.platform.value, 0) + 1
    return {
        "total": len(store.inbox_messages),
        "unread": sum(1 for message in store.inbox_messages.values() if not message.read),
        "by_type": by_type,
        "by_platform": by_platform,
    }


@router.patch("/{message_id}/read")
async def mark_read(message_id: str) -> dict[str, Any]:
    message = store.inbox_messages.get(message_id)
    if not message:
        raise HTTPException(404, "Message not found")
    message.read = True
    await store.save_async()
    return {"ok": True}


@router.post("/mark-all-read")
async def mark_all_read(platform: Platform | None = None) -> dict[str, Any]:
    count = 0
    for message in store.inbox_messages.values():
        if platform and message.platform != platform:
            continue
        if not message.read:
            message.read = True
            count += 1
    await store.save_async()
    return {"marked_read": count}


@router.post("/reply")
async def reply_to_message(req: InboxReplyRequest) -> dict[str, Any]:
    """Save reply intent and report what is needed for real platform delivery."""
    message = store.inbox_messages.get(req.message_id)
    if not message:
        raise HTTPException(404, "Message not found")
    if not req.text.strip():
        raise HTTPException(400, "Reply text is required")

    message.replied = True
    message.read = True
    await store.save_async()

    return {
        "ok": True,
        "delivered": False,
        "reply_to": message.author,
        "platform": message.platform.value,
        "saved_reply": req.text,
        "requires_connection": _REPLY_REQUIREMENTS.get(
            message.platform,
            {
                "platform": message.platform.value,
                "message": (
                    "Для реальной отправки ответа нужен официальный API "
                    "этой соцсети и права на комментарии/сообщения."
                ),
                "required": ["official platform API credentials"],
            },
        ),
    }


@router.post("/fetch")
async def fetch_new_messages() -> dict[str, Any]:
    """Seed demo inbox messages until platform read APIs are connected."""
    platforms = [
        Platform.TWITTER,
        Platform.INSTAGRAM,
        Platform.VK,
        Platform.FACEBOOK,
        Platform.TELEGRAM,
    ]
    new_count = 0
    for msg_type, text, author in random.sample(_DEMO_MESSAGES, min(4, len(_DEMO_MESSAGES))):
        message = InboxMessage(
            id=uuid.uuid4().hex[:12],
            platform=random.choice(platforms),
            type=msg_type,
            author=author,
            text=text,
            created_at=datetime.now() - timedelta(minutes=random.randint(5, 300)),
        )
        store.inbox_messages[message.id] = message
        new_count += 1
    await store.save_async()
    return {
        "new_messages": new_count,
        "demo_seeded": True,
        "requires_connection": (
            "Connect platform read APIs to fetch real comments, mentions, and DMs."
        ),
    }
