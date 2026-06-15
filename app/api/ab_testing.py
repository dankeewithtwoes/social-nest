"""A/B Testing — create variants and pick winners (mock)."""
from __future__ import annotations

import random
import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException

from app.models.features import ABTest, ABTestStatus, ABVariant, CreateABTestRequest
from app.store.store import store

router = APIRouter(prefix="/ab-tests", tags=["ab-tests"])

_LABELS = ["A", "B", "C", "D"]


@router.get("/")
async def list_tests(status: ABTestStatus | None = None) -> Any:
    tests = list(store.ab_tests.values())
    if status:
        tests = [t for t in tests if t.status == status]
    tests.sort(key=lambda t: t.created_at, reverse=True)
    return {"tests": [t.model_dump() for t in tests]}


@router.post("/")
async def create_test(req: CreateABTestRequest) -> Any:
    if len(req.variants) < 2:
        raise HTTPException(400, "At least 2 variants required")
    if len(req.variants) > 4:
        raise HTTPException(400, "Maximum 4 variants allowed")

    variants = []
    for i, v in enumerate(req.variants):
        variants.append(ABVariant(
            id=uuid.uuid4().hex[:8],
            label=_LABELS[i],
            content=v.get("content", ""),
            media_url=v.get("media_url"),
        ))

    test = ABTest(
        id=uuid.uuid4().hex[:12],
        name=req.name,
        platform=req.platform,
        variants=variants,
    )
    store.ab_tests[test.id] = test
    await store.save_async()
    return test.model_dump()


@router.get("/{test_id}")
async def get_test(test_id: str) -> Any:
    test = store.ab_tests.get(test_id)
    if not test:
        raise HTTPException(404, "Test not found")
    return test.model_dump()


@router.post("/{test_id}/results")
async def generate_results(test_id: str) -> Any:
    """Generate mock results for the A/B test variants."""
    test = store.ab_tests.get(test_id)
    if not test:
        raise HTTPException(404, "Test not found")

    best_score = 0
    winner_id = None
    for variant in test.variants:
        metrics: dict[str, Any] = {
            "likes": random.randint(10, 200),
            "comments": random.randint(2, 50),
            "shares": random.randint(1, 30),
            "views": random.randint(500, 5000),
        }
        metrics["engagement_rate"] = round(
            (metrics["likes"] + metrics["comments"] + metrics["shares"]) / max(metrics["views"], 1) * 100, 2
        )
        variant.metrics = metrics
        score = metrics["engagement_rate"]
        if score > best_score:
            best_score = score
            winner_id = variant.id

    test.winner_id = winner_id
    test.status = ABTestStatus.COMPLETED
    test.completed_at = datetime.now()
    await store.save_async()

    return {
        "test": test.model_dump(),
        "winner": winner_id,
        "note": "Mock: results are randomly generated. In production, real engagement data will be used.",
    }


@router.post("/{test_id}/cancel")
async def cancel_test(test_id: str) -> Any:
    test = store.ab_tests.get(test_id)
    if not test:
        raise HTTPException(404, "Test not found")
    test.status = ABTestStatus.CANCELLED
    await store.save_async()
    return {"ok": True}


@router.delete("/{test_id}")
async def delete_test(test_id: str) -> Any:
    if test_id not in store.ab_tests:
        raise HTTPException(404, "Test not found")
    store.ab_tests.pop(test_id)
    await store.save_async()
    return {"ok": True}
