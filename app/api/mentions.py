"""Mention Monitoring — track brand mentions across platforms (mock)."""
from __future__ import annotations

import random
import uuid
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.models.enums import Platform
from app.models.features import (
    CreateKeywordRequest, Mention, MentionSentiment, MonitorKeyword,
)
from app.store.store import store

router = APIRouter(prefix="/mentions", tags=["mentions"])

_MOCK_AUTHORS = [
    ("alice_digital", "Alice D."), ("marketing_pro", "Marketing Pro"),
    ("tech_reviewer", "Tech Reviewer"), ("content_queen", "Content Queen"),
    ("smm_expert", "SMM Expert"), ("digital_nomad", "Digital Nomad"),
    ("brand_analyst", "Brand Analyst"), ("social_guru", "Social Guru"),
]


def _generate_mock_mentions(keyword: str, count: int = 5) -> list[Mention]:
    """Generate mock mentions for a keyword."""
    sentiments = [MentionSentiment.POSITIVE, MentionSentiment.NEUTRAL, MentionSentiment.NEGATIVE]
    platforms = [Platform.TWITTER, Platform.VK, Platform.TELEGRAM]
    texts = [
        f"Really impressed with {keyword} — great tool for SMM!",
        f"Has anyone tried {keyword}? Looking for reviews.",
        f"Just switched to {keyword} from Buffer, loving it so far.",
        f"The new update of {keyword} is a bit buggy...",
        f"Comparing {keyword} with other SMM tools in our agency.",
        f"{keyword} saves me hours every week on content planning.",
        f"Not sure about {keyword} pricing, seems expensive.",
        f"Tutorial: How to use {keyword} for maximum efficiency.",
    ]
    mentions = []
    for i in range(min(count, len(texts))):
        author_handle, author_name = random.choice(_MOCK_AUTHORS)
        mentions.append(Mention(
            id=uuid.uuid4().hex[:12],
            platform=random.choice(platforms),
            author=f"@{author_handle}",
            author_avatar=None,
            text=texts[i],
            url=f"https://example.com/post/{uuid.uuid4().hex[:8]}",
            sentiment=random.choice(sentiments),
            keyword=keyword,
            created_at=datetime.now() - timedelta(hours=random.randint(1, 72)),
        ))
    return mentions


# ── Keywords ─────────────────────────────────────────────────

@router.get("/keywords")
async def list_keywords():
    kws = sorted(store.monitor_keywords.values(), key=lambda k: k.created_at, reverse=True)
    return {"keywords": [k.model_dump() for k in kws]}


@router.post("/keywords")
async def add_keyword(req: CreateKeywordRequest):
    kw = MonitorKeyword(
        id=uuid.uuid4().hex[:12],
        keyword=req.keyword,
        platforms=req.platforms,
    )
    store.monitor_keywords[kw.id] = kw
    store.save()
    return kw.model_dump()


@router.delete("/keywords/{keyword_id}")
async def remove_keyword(keyword_id: str):
    if keyword_id not in store.monitor_keywords:
        raise HTTPException(404, "Keyword not found")
    store.monitor_keywords.pop(keyword_id)
    # Remove associated mentions
    to_remove = [mid for mid, m in store.mentions.items() if m.keyword == keyword_id]
    for mid in to_remove:
        store.mentions.pop(mid, None)
    store.save()
    return {"ok": True}


# ── Mentions ─────────────────────────────────────────────────

@router.get("/")
async def list_mentions(
    keyword: Optional[str] = None,
    sentiment: Optional[MentionSentiment] = None,
    platform: Optional[Platform] = None,
    unread_only: bool = False,
    limit: int = Query(50, le=200),
):
    mentions = list(store.mentions.values())
    if keyword:
        mentions = [m for m in mentions if m.keyword == keyword]
    if sentiment:
        mentions = [m for m in mentions if m.sentiment == sentiment]
    if platform:
        mentions = [m for m in mentions if m.platform == platform]
    if unread_only:
        mentions = [m for m in mentions if not m.read]
    mentions.sort(key=lambda m: m.created_at, reverse=True)
    return {"mentions": [m.model_dump() for m in mentions[:limit]], "total": len(mentions)}


@router.post("/check")
async def check_mentions():
    """Manually trigger a check for all keywords (mock — generates random mentions)."""
    new_count = 0
    for kw in store.monitor_keywords.values():
        if not kw.active:
            continue
        mock_mentions = _generate_mock_mentions(kw.keyword, count=random.randint(2, 5))
        for m in mock_mentions:
            store.mentions[m.id] = m
            new_count += 1
        kw.mentions_count += len(mock_mentions)
    store.save()
    return {"new_mentions": new_count, "note": "Mock data generated"}


@router.patch("/{mention_id}/read")
async def mark_read(mention_id: str):
    m = store.mentions.get(mention_id)
    if not m:
        raise HTTPException(404, "Mention not found")
    m.read = True
    store.save()
    return {"ok": True}


@router.get("/dashboard")
async def mentions_dashboard():
    """Overview dashboard for mention monitoring."""
    total = len(store.mentions)
    by_sentiment = {s.value: 0 for s in MentionSentiment}
    by_platform = {}
    for m in store.mentions.values():
        by_sentiment[m.sentiment.value] += 1
        pl = m.platform.value
        by_platform[pl] = by_platform.get(pl, 0) + 1

    return {
        "total_mentions": total,
        "unread": sum(1 for m in store.mentions.values() if not m.read),
        "by_sentiment": by_sentiment,
        "by_platform": by_platform,
        "keywords_count": len(store.monitor_keywords),
    }
