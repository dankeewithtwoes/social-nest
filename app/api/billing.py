"""Billing API backed by the JSON store."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.api.auth import get_current_user
from app.api.workspace import require_team_role
from app.models.auth import User
from app.models.billing import PLAN_LIMITS, Plan, limits_for
from app.models.features import TeamRole
from app.services import quota_service, yookassa_service
from app.store.store import store

router = APIRouter(prefix="/billing", tags=["billing"])


class CheckoutRequest(BaseModel):
    """Request to start a plan checkout."""

    plan: Plan
    team_id: str | None = None


def _default_team_id(user: User) -> str:
    memberships = store.list_user_memberships(user.id)
    if not memberships:
        raise HTTPException(404, "Workspace not found")
    return memberships[0].team_id


@router.get("/plans")
async def list_plans() -> dict[str, Any]:
    """Return all available billing plans."""
    return {
        "plans": [
            {"id": plan.value, **limits.model_dump()}
            for plan, limits in PLAN_LIMITS.items()
        ]
    }


@router.get("/subscription")
async def get_subscription(
    team_id: str | None = None,
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Return current workspace plan, limits, and usage."""
    workspace_id = team_id or _default_team_id(user)
    require_team_role(user, workspace_id, {TeamRole.ADMIN, TeamRole.EDITOR, TeamRole.VIEWER})
    team = store.teams.get(workspace_id)
    plan = team.plan if team else "free"
    return {
        "workspace_id": workspace_id,
        "plan": plan,
        "limits": limits_for(plan).model_dump(),
        "usage": quota_service.usage_summary(workspace_id),
    }


@router.get("/usage")
async def get_usage(
    team_id: str | None = None,
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Return current usage counters."""
    workspace_id = team_id or _default_team_id(user)
    require_team_role(user, workspace_id, {TeamRole.ADMIN, TeamRole.EDITOR, TeamRole.VIEWER})
    return quota_service.usage_summary(workspace_id)


@router.post("/checkout")
async def create_checkout(
    req: CheckoutRequest,
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Start a mock checkout for a paid plan."""
    if req.plan == Plan.FREE:
        raise HTTPException(400, "Free plan does not require payment")
    workspace_id = req.team_id or _default_team_id(user)
    require_team_role(user, workspace_id, {TeamRole.ADMIN})
    return await yookassa_service.create_checkout(
        workspace_id,
        req.plan,
        user.id,
        user.email,
    )


@router.get("/mock-confirm/{payment_id}")
async def mock_confirm(payment_id: str) -> dict[str, Any]:
    """Mock payment confirmation page endpoint."""
    result = await yookassa_service.apply_successful_payment(
        payment_id,
        payment_method_id=f"mock-method-{payment_id}",
    )
    if result is None:
        raise HTTPException(404, "Unknown payment")
    return {"ok": True, "status": "succeeded", "plan": result["plan"]}


@router.post("/webhook")
async def yookassa_webhook(event: dict[str, Any]) -> dict[str, Any]:
    """Accept a YooKassa-like webhook payload."""
    result = await yookassa_service.handle_webhook(event)
    return {"ok": True, "applied": result is not None}
