from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel

from .enums import Platform


class SocialAccount(BaseModel):
    platform: Platform
    connected: bool = False
    username: Optional[str] = None
    avatar_url: Optional[str] = None
    connected_at: Optional[datetime] = None
    followers_count: int = 0


class ConnectAccountRequest(BaseModel):
    platform: Platform
    username: str


class AccountSettings(BaseModel):
    default_tone: str = "friendly"
    ai_model: str = "claude"
    canva_connected: bool = False
    dark_theme: bool = False
    notification_before_post_min: int = 15
    weekly_report: bool = True
