from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from app.models.account import AccountSettings, ConnectAccountRequest, SocialAccount
from app.models.enums import Platform
from app.store import store

router = APIRouter(prefix="/accounts", tags=["Accounts"])


@router.get("", response_model=list[SocialAccount])
async def list_accounts() -> Any:
    """List all social media accounts and their connection status."""
    return store.list_accounts()


@router.get("/{platform}", response_model=SocialAccount)
async def get_account(platform: Platform) -> Any:
    """Get account info for a specific platform."""
    return store.get_account(platform)


@router.post("/connect", response_model=SocialAccount)
async def connect_account(req: ConnectAccountRequest) -> Any:
    """Connect a social media account (simulated OAuth).

    In production, this would redirect to the platform's OAuth flow.
    For MVP, we just save the username and mark as connected.
    """
    return store.connect_account(req.platform, req.username)


@router.post("/{platform}/disconnect", response_model=SocialAccount)
async def disconnect_account(platform: Platform) -> Any:
    """Disconnect a social media account."""
    return store.disconnect_account(platform)


@router.get("/settings/current", response_model=AccountSettings)
async def get_settings() -> Any:
    """Get current app settings."""
    return store.settings


@router.patch("/settings/current", response_model=AccountSettings)
async def update_settings(settings: AccountSettings) -> Any:
    """Update app settings."""
    store.settings = settings
    await store.save_async()
    return store.settings
