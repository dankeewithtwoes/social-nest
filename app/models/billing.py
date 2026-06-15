"""Billing plans and usage limits."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel

UNLIMITED = -1


class Plan(str, Enum):
    """Available Social Nest billing plans."""

    FREE = "free"
    STARTER = "starter"
    PRO = "pro"
    AGENCY = "agency"


class PlanLimits(BaseModel):
    """Hard limits per billing period."""

    posts_per_month: int
    ai_credits: int
    video_minutes: int
    workspace_members: int
    price_rub: int
    watermark: bool


PLAN_LIMITS: dict[Plan, PlanLimits] = {
    Plan.FREE: PlanLimits(
        posts_per_month=30,
        ai_credits=20,
        video_minutes=10,
        workspace_members=2,
        price_rub=0,
        watermark=True,
    ),
    Plan.STARTER: PlanLimits(
        posts_per_month=150,
        ai_credits=200,
        video_minutes=60,
        workspace_members=5,
        price_rub=990,
        watermark=False,
    ),
    Plan.PRO: PlanLimits(
        posts_per_month=600,
        ai_credits=1000,
        video_minutes=300,
        workspace_members=15,
        price_rub=2990,
        watermark=False,
    ),
    Plan.AGENCY: PlanLimits(
        posts_per_month=UNLIMITED,
        ai_credits=5000,
        video_minutes=1000,
        workspace_members=UNLIMITED,
        price_rub=7990,
        watermark=False,
    ),
}

METRIC_FIELDS = {
    "posts": "posts_per_month",
    "ai_credits": "ai_credits",
    "video_minutes": "video_minutes",
}

PLAN_ORDER = [Plan.FREE, Plan.STARTER, Plan.PRO, Plan.AGENCY]


def limits_for(plan: str | Plan) -> PlanLimits:
    """Return plan limits, falling back to the free tier."""
    try:
        return PLAN_LIMITS[Plan(plan)]
    except ValueError:
        return PLAN_LIMITS[Plan.FREE]


def next_plan(plan: str | Plan) -> Plan | None:
    """Return the next paid tier for an upsell prompt."""
    try:
        index = PLAN_ORDER.index(Plan(plan))
    except ValueError:
        return Plan.STARTER
    return PLAN_ORDER[index + 1] if index + 1 < len(PLAN_ORDER) else None
