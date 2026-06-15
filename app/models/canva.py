from __future__ import annotations

from datetime import datetime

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
    preset_name: str | None = None
    platform: Platform | None = None
    title: str | None = None
    template_id: str | None = None


class CanvaImportRequest(BaseModel):
    design_id: str
    post_id: str | None = None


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
    email: str | None = None
    avatar_url: str | None = None
    team_id: str | None = None
    team_name: str | None = None
