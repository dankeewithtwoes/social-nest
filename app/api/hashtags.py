"""Hashtag Manager — save sets, auto-suggest, analytics."""
from __future__ import annotations

import logging
import random
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.config import AI_MOCK, GROQ_API_KEY, GEMINI_API_KEY
from app.models.enums import Platform
from app.models.features import (
    CreateHashtagSetRequest, HashtagRecommendation, HashtagSet,
)
from app.store.store import store

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/hashtags", tags=["hashtags"])

# Mock hashtag recommendations by category
_MOCK_TAGS: dict[str, list[str]] = {
    "travel": ["#travel", "#wanderlust", "#adventure", "#explore", "#travelgram", "#vacation", "#trip", "#tourism", "#travelphotography", "#instatravel"],
    "food": ["#food", "#foodie", "#foodporn", "#instafood", "#yummy", "#delicious", "#cooking", "#recipe", "#homemade", "#foodstagram"],
    "business": ["#business", "#entrepreneur", "#startup", "#marketing", "#success", "#leadership", "#motivation", "#branding", "#smallbusiness", "#growth"],
    "tech": ["#technology", "#tech", "#innovation", "#ai", "#programming", "#coding", "#software", "#digital", "#data", "#automation"],
    "fitness": ["#fitness", "#gym", "#workout", "#health", "#motivation", "#training", "#fit", "#exercise", "#bodybuilding", "#lifestyle"],
}

PLATFORM_HASHTAG_LIMITS = {
    Platform.INSTAGRAM: 30,
    Platform.TWITTER: 5,
    Platform.LINKEDIN: 10,
    Platform.FACEBOOK: 10,
    Platform.VK: 15,
    Platform.TELEGRAM: 10,
}


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


@router.get("/sets")
async def list_hashtag_sets(category: Optional[str] = None):
    sets = list(store.hashtag_sets.values())
    if category:
        sets = [s for s in sets if s.category == category]
    return {"sets": [s.model_dump() for s in sets]}


@router.post("/sets")
async def create_hashtag_set(req: CreateHashtagSetRequest):
    hs = HashtagSet(
        id=_new_id(),
        name=req.name,
        category=req.category,
        tags=req.tags,
        platforms=req.platforms,
    )
    store.hashtag_sets[hs.id] = hs
    store.save()
    return hs.model_dump()


@router.get("/sets/{set_id}")
async def get_hashtag_set(set_id: str):
    hs = store.hashtag_sets.get(set_id)
    if not hs:
        raise HTTPException(404, "Hashtag set not found")
    return hs.model_dump()


@router.patch("/sets/{set_id}")
async def update_hashtag_set(set_id: str, name: Optional[str] = None, tags: Optional[list[str]] = None, category: Optional[str] = None):
    hs = store.hashtag_sets.get(set_id)
    if not hs:
        raise HTTPException(404, "Hashtag set not found")
    if name is not None:
        hs.name = name
    if tags is not None:
        hs.tags = tags
    if category is not None:
        hs.category = category
    hs.updated_at = datetime.now()
    store.save()
    return hs.model_dump()


@router.delete("/sets/{set_id}")
async def delete_hashtag_set(set_id: str):
    if set_id not in store.hashtag_sets:
        raise HTTPException(404, "Hashtag set not found")
    store.hashtag_sets.pop(set_id)
    store.save()
    return {"ok": True}


@router.post("/recommend")
async def recommend_hashtags(
    text: str,
    platform: Platform = Platform.INSTAGRAM,
    count: int = Query(10, le=30),
):
    """AI-powered hashtag recommendations based on post text."""
    limit = PLATFORM_HASHTAG_LIMITS.get(platform, 10)
    count = min(count, limit)

    if not AI_MOCK and (GROQ_API_KEY or GEMINI_API_KEY):
        try:
            from app.services.ai_service import _call_groq, _call_gemini, _parse_json
            prompt = f"""Проанализируй текст и подбери {count} релевантных хештегов для {platform.value}.

Текст: {text}

Для каждого хештега оцени релевантность от 0.5 до 1.0.
Верни JSON: {{"recommendations": [{{"tag": "#хештег", "relevance": 0.9}}]}}"""

            raw = await _call_groq(prompt) or await _call_gemini(prompt)
            parsed = _parse_json(raw) if raw else None

            if parsed and "recommendations" in parsed:
                recs = []
                for item in parsed["recommendations"][:count]:
                    tag = item.get("tag", "")
                    if not tag.startswith("#"):
                        tag = f"#{tag}"
                    recs.append(
                        HashtagRecommendation(
                            tag=tag,
                            relevance=round(float(item.get("relevance", 0.7)), 2),
                            avg_reach=random.randint(1000, 50000),
                            platform=platform,
                        ).model_dump()
                    )
                recs.sort(key=lambda r: r["relevance"], reverse=True)
                return {"recommendations": recs, "platform_limit": limit}
        except Exception as e:
            logger.error(f"AI hashtag recommend error: {e}")

    # Fallback: mock
    text_lower = text.lower()
    relevant_tags: list[str] = []
    for cat, tags in _MOCK_TAGS.items():
        if cat in text_lower or any(t.replace("#", "") in text_lower for t in tags[:3]):
            relevant_tags.extend(tags)
    if not relevant_tags:
        for tags in _MOCK_TAGS.values():
            relevant_tags.extend(random.sample(tags, min(2, len(tags))))

    selected = list(set(relevant_tags))[:count]
    recs = [
        HashtagRecommendation(
            tag=tag,
            relevance=round(random.uniform(0.5, 1.0), 2),
            avg_reach=random.randint(1000, 50000),
            platform=platform,
        ).model_dump()
        for tag in selected
    ]
    recs.sort(key=lambda r: r["relevance"], reverse=True)
    return {"recommendations": recs, "platform_limit": limit}


@router.get("/analytics")
async def hashtag_analytics():
    """Get analytics for saved hashtag sets (mock data)."""
    results = []
    for hs in store.hashtag_sets.values():
        results.append({
            "set_id": hs.id,
            "name": hs.name,
            "tags_count": len(hs.tags),
            "usage_count": hs.usage_count,
            "avg_reach": random.randint(500, 10000),
            "avg_engagement": round(random.uniform(1.0, 8.0), 2),
            "top_tag": hs.tags[0] if hs.tags else None,
        })
    return {"analytics": results}


@router.get("/categories")
async def list_categories():
    """List all available hashtag categories."""
    cats = set()
    for hs in store.hashtag_sets.values():
        cats.add(hs.category)
    for cat in _MOCK_TAGS:
        cats.add(cat)
    return {"categories": sorted(cats)}
