"""Dzen account and publishing setup API."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.models.enums import Platform
from app.services import dzen_service
from app.store.store import store

router = APIRouter(prefix="/dzen", tags=["dzen"])


class DzenTokenRequest(BaseModel):
    """Request to connect a Dzen token."""

    token: str = Field(min_length=1)
    channel: str | None = None


@router.get("/status")
async def status() -> dict[str, Any]:
    """Return Dzen connection status."""
    account = store.get_account(Platform.DZEN)
    return {
        "connected": account.connected,
        "username": account.username,
        "mock": dzen_service.is_mock(),
    }


@router.post("/set-token")
async def set_token(req: DzenTokenRequest) -> dict[str, Any]:
    """Connect Dzen with a saved token."""
    info = await dzen_service.verify_token(req.token)
    account = store.set_dzen_credentials(req.token, req.channel or str(info["name"]))
    await store.save_async()
    return {"ok": True, "account": account.model_dump(mode="json"), "channel": info}


@router.delete("/disconnect")
async def disconnect() -> dict[str, Any]:
    """Disconnect Dzen."""
    account = store.clear_dzen_credentials()
    await store.save_async()
    return {"ok": True, "account": account.model_dump(mode="json")}
