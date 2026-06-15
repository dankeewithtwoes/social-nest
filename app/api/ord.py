"""ORD creative registration and reporting API."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import PlainTextResponse

from app.api.auth import get_current_user
from app.api.workspace import ensure_post_write, require_team_access
from app.models.auth import User
from app.models.ord import OrdRegisterRequest
from app.services import ord_service
from app.store.store import store

router = APIRouter(prefix="/ord", tags=["ord"])


@router.get("/status")
async def status() -> dict[str, Any]:
    """Return ORD provider mode."""
    return {"provider": "mock", "mock": ord_service.is_mock()}


@router.post("/register")
async def register_creative(
    req: OrdRegisterRequest,
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Register a post as an advertising creative."""
    post = ensure_post_write(user, req.post_id)
    creative = await ord_service.register_creative(
        post,
        advertiser_name=req.advertiser_name,
        advertiser_inn=req.advertiser_inn,
        contract_number=req.contract_number,
        contract_date=req.contract_date,
    )
    return {"creative": creative.model_dump(mode="json"), "erid": creative.erid}


@router.get("/creatives")
async def list_creatives(
    team_id: str,
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """List ORD creatives for a workspace."""
    require_team_access(user, team_id)
    return {
        "creatives": [
            creative.model_dump(mode="json")
            for creative in ord_service.creatives_for_workspace(team_id)
        ]
    }


@router.get("/report")
async def report(
    month: str = Query(pattern=r"^\d{4}-\d{2}$"),
    fmt: str = Query(default="json", pattern="^(json|csv)$"),
    user: User = Depends(get_current_user),
) -> Any:
    """Return a monthly ERIR report for all accessible workspaces."""
    team_ids = [membership.team_id for membership in store.list_user_memberships(user.id)]
    if fmt == "csv":
        csv_text = "\n".join(
            ord_service.monthly_report_csv(team_id, month).strip()
            for team_id in team_ids
        )
        return PlainTextResponse(csv_text, media_type="text/csv")
    reports = [ord_service.monthly_report(team_id, month) for team_id in team_ids]
    creatives = [creative for item in reports for creative in item.get("creatives", [])]
    return {"month": month, "total": len(creatives), "creatives": creatives}
