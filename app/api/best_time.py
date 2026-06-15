"""Best Time Recommendation — AI-powered optimal posting time analysis."""
from __future__ import annotations

import random
from typing import Any

from fastapi import APIRouter

from app.models.enums import Platform
from app.models.features import BestTimeRecommendation, TimeSlot
from app.store.store import store

router = APIRouter(prefix="/best-time", tags=["best-time"])

# Mock "known best times" per platform (day_of_week, hour)
_KNOWN_BEST_TIMES: dict[str, list[tuple[int, int]]] = {
    "twitter": [(1, 9), (2, 12), (3, 9), (4, 14), (0, 10)],
    "instagram": [(0, 11), (1, 10), (2, 11), (3, 14), (4, 10), (6, 17)],
    "linkedin": [(0, 8), (1, 10), (2, 9), (3, 8), (4, 9)],
    "facebook": [(1, 13), (2, 11), (3, 14), (4, 10), (0, 12)],
    "telegram": [(0, 9), (1, 12), (2, 18), (3, 9), (4, 20)],
    "vk": [(0, 19), (1, 20), (2, 12), (3, 19), (4, 18), (5, 11), (6, 12)],
    "max": [(0, 10), (2, 14), (4, 10)],
    "youtube": [(4, 15), (5, 11), (6, 10), (0, 17)],
}

_DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


@router.get("/recommend")
async def recommend_best_time(platform: Platform | None = None) -> Any:
    """Get best posting time recommendations for a platform (or all)."""
    platforms = [platform] if platform else list(Platform)
    results = []

    for pl in platforms:
        known = _KNOWN_BEST_TIMES.get(pl.value, [(2, 12), (4, 10)])
        # Augment with post history analysis (mock)
        published = [
            p for p in store.posts.values()
            if p.status.value == "published" and pl in p.platforms and p.published_at
        ]
        sample_size = len(published)

        slots = []
        for day, hour in known:
            score = round(random.uniform(0.6, 1.0), 2)
            eng = round(random.uniform(2.0, 8.0), 2)
            slots.append(TimeSlot(day=day, hour=hour, score=score, avg_engagement=eng))

        # Add some random "discovered" slots from history
        if sample_size > 0:
            for p in published[:3]:
                if p.published_at:
                    slots.append(TimeSlot(
                        day=p.published_at.weekday(),
                        hour=p.published_at.hour,
                        score=round(random.uniform(0.4, 0.9), 2),
                        avg_engagement=round(random.uniform(1.5, 6.0), 2),
                    ))

        slots.sort(key=lambda s: s.score, reverse=True)
        # Deduplicate by (day, hour)
        seen = set()
        unique_slots = []
        for s in slots:
            key = (s.day, s.hour)
            if key not in seen:
                seen.add(key)
                unique_slots.append(s)

        confidence = min(1.0, sample_size / 50) if sample_size > 0 else 0.3

        results.append(BestTimeRecommendation(
            platform=pl,
            best_slots=unique_slots[:5],
            sample_size=sample_size,
            confidence=round(confidence, 2),
        ).model_dump())

    return {"recommendations": results}


@router.get("/heatmap")
async def engagement_heatmap(platform: Platform | None = None) -> Any:
    """Get a 7x24 engagement heatmap (day x hour) — mock data."""
    heatmap: list[list[float]] = []
    for day in range(7):
        row = []
        for hour in range(24):
            # Higher engagement during business hours and evenings
            base = 0.1
            if 8 <= hour <= 20:
                base = 0.3
            if 10 <= hour <= 14:
                base += 0.2
            if 18 <= hour <= 21:
                base += 0.15
            if day >= 5:  # weekend
                base *= 0.8
            score = round(min(1.0, base + random.uniform(0, 0.3)), 2)
            row.append(score)
        heatmap.append(row)

    return {
        "heatmap": heatmap,
        "days": _DAY_NAMES,
        "hours": list(range(24)),
        "platform": platform.value if platform else "all",
    }


@router.get("/next-slot")
async def next_best_slot(platform: Platform) -> Any:
    """Get the next recommended posting slot from now."""
    from datetime import datetime, timedelta

    now = datetime.now()
    known = _KNOWN_BEST_TIMES.get(platform.value, [(2, 12)])

    # Find next upcoming slot
    best_dt = None
    best_score = 0.0
    for day, hour in known:
        # Calculate next occurrence of this day/hour
        days_ahead = day - now.weekday()
        if days_ahead < 0 or (days_ahead == 0 and now.hour >= hour):
            days_ahead += 7
        candidate = now.replace(hour=hour, minute=0, second=0, microsecond=0) + timedelta(days=days_ahead)
        score = round(random.uniform(0.6, 1.0), 2)
        if best_dt is None or candidate < best_dt:
            best_dt = candidate
            best_score = score

    return {
        "platform": platform.value,
        "next_slot": best_dt.isoformat() if best_dt else None,
        "day_name": _DAY_NAMES[best_dt.weekday()] if best_dt else None,
        "score": best_score,
    }
