from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field

from .enums import Platform


class CanvaDesign(BaseModel):
    id: str
    title: str
    thumbnail_url: str
    edit_url: str
    export_url: str
    width: int
    height: int
    format: str = "png"
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)


class CanvaPreset(BaseModel):
    name: str
    platform: Platform
    width: int
    height: int
    aspect_ratio: str


class CanvaCreateRequest(BaseModel):
    preset_name: Optional[str] = None
    platform: Optional[Platform] = None
    title: Optional[str] = None
    template_id: Optional[str] = None


class CanvaImportRequest(BaseModel):
    design_id: str
    post_id: Optional[str] = None


class CanvaExportRequest(BaseModel):
    design_id: str
    format: str = "png"
    quality: int = 80


class CanvaToken(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "Bearer"
    expires_in: int = 3600
    scope: str = ""
    obtained_at: datetime = Field(default_factory=datetime.now)

    @property
    def is_expired(self) -> bool:
        elapsed = (datetime.now() - self.obtained_at).total_seconds()
        return elapsed >= (self.expires_in - 60)


class CanvaUserProfile(BaseModel):
    user_id: str
    display_name: str
    email: Optional[str] = None
    avatar_url: Optional[str] = None
    team_id: Optional[str] = None
    team_name: Optional[str] = None
