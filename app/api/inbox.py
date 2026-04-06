"""Unified Inbox — read and reply to comments, DMs, mentions (mock/stub)."""
from __future__ import annotations

import random
import uuid
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.models.enums import Platform
from app.models.features import InboxMessage, InboxReplyRequest
from app.store.store import store

router = APIRouter(prefix="/inbox", tags=["inbox"])

_MOCK_MESSAGES = [
    ("comment", "Great post! Very helpful content.", "@social_fan"),
    ("dm", "Hi, I'd like to discuss a collaboration.", "@brand_partner"),
    ("mention", "Check out this amazing tool by @yourapp", "@tech_reviewer"),
    ("comment", "Can you share more details about pricing?", "@curious_user"),
    ("dm", "Love your content, keep it up!", "@loyal_follower"),
    ("mention", "Best SMM tool I've used this year", "@smm_specialist"),
    ("comment", "This is exactly what I needed, thanks!", "@happy_customer"),
    ("dm", "Do you offer API access for custom integrations?", "@developer_guy"),
]


@router.get("/")
async def list_messages(
    platform: Optional[Platform] = None,
    type: Optional[str] = None,
    unread_only: bool = False,
    limit: int = Query(50, le=200),
):
    messages = list(store.inbox_messages.values())
    if platform:
        messages = [m for m in messages if m.platform == platform]
    if type:
        messages = [m for m in messages if m.type == type]
    if unread_only:
        messages = [m for m in messages if not m.read]
    messages.sort(key=lambda m: m.created_at, reverse=True)
    return {"messages": [m.model_dump() for m in messages[:limit]], "total": len(messages)}


@router.get("/stats")
async def inbox_stats():
    total = len(store.inbox_messages)
    unread = sum(1 for m in store.inbox_messages.values() if not m.read)
    by_type = {}
    by_platform = {}
    for m in store.inbox_messages.values():
        by_type[m.type] = by_type.get(m.type, 0) + 1
        by_platform[m.platform.value] = by_platform.get(m.platform.value, 0) + 1
    return {
        "total": total,
        "unread": unread,
        "by_type": by_type,
        "by_platform": by_platform,
    }


@router.patch("/{message_id}/read")
async def mark_read(message_id: str):
    msg = store.inbox_messages.get(message_id)
    if not msg:
        raise HTTPException(404, "Message not found")
    msg.read = True
    store.save()
    return {"ok": True}


@router.post("/mark-all-read")
async def mark_all_read(platform: Optional[Platform] = None):
    count = 0
    for msg in store.inbox_messages.values():
        if platform and msg.platform != platform:
            continue
        if not msg.read:
            msg.read = True
            count += 1
    store.save()
    return {"marked_read": count}


@router.post("/reply")
async def reply_to_message(req: InboxReplyRequest):
    """Reply to a message (stub — logs the reply but doesn't actually send)."""
    msg = store.inbox_messages.get(req.message_id)
    if not msg:
        raise HTTPException(404, "Message not found")
    msg.replied = True
    msg.read = True
    store.save()
    return {
        "ok": True,
        "reply_to": msg.author,
        "platform": msg.platform.value,
        "note": "Stub: in production, the reply will be sent via the platform API",
    }


@router.post("/fetch")
async def fetch_new_messages():
    """Fetch new messages from all platforms (mock — generates random messages)."""
    platforms = [Platform.TWITTER, Platform.INSTAGRAM, Platform.VK, Platform.FACEBOOK, Platform.TELEGRAM]
    new_count = 0
    for msg_type, text, author in random.sample(_MOCK_MESSAGES, min(4, len(_MOCK_MESSAGES))):
        msg = InboxMessage(
            id=uuid.uuid4().hex[:12],
            platform=random.choice(platforms),
            type=msg_type,
            author=author,
            text=text,
            created_at=datetime.now() - timedelta(minutes=random.randint(5, 300)),
        )
        store.inbox_messages[msg.id] = msg
        new_count += 1
    store.save()
    return {"new_messages": new_count, "note": "Mock data generated"}
