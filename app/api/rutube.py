"""RuTube account setup API."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.models.enums import Platform
from app.services import rutube_service
from app.store.store import store

router = APIRouter(prefix="/rutube", tags=["rutube"])


class RutubeTokenRequest(BaseModel):
    """Request to connect a RuTube token."""

    token: str = Field(min_length=1)
    username: str | None = None


@router.get("/status")
async def status() -> dict[str, Any]:
    """Return RuTube connection status."""
    account = store.get_account(Platform.RUTUBE)
    return {
        "connected": account.connected,
        "username": account.username,
        "mock": rutube_service.is_mock(),
    }


@router.post("/set-token")
async def set_token(req: RutubeTokenRequest) -> dict[str, Any]:
    """Connect RuTube with a saved token."""
    info = await rutube_service.verify_token(req.token)
    account = store.set_rutube_credentials(req.token, req.username or str(info["name"]))
    await store.save_async()
    return {"ok": True, "account": account.model_dump(mode="json"), "channel": info}


@router.delete("/disconnect")
async def disconnect() -> dict[str, Any]:
    """Disconnect RuTube."""
    account = store.clear_rutube_credentials()
    await store.save_async()
    return {"ok": True, "account": account.model_dump(mode="json")}
