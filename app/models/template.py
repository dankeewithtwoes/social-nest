from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field

from .enums import Platform, TemplateCategory


class Placeholder(BaseModel):
    key: str
    label: str
    default_value: Optional[str] = None
    required: bool = True


class Template(BaseModel):
    id: str
    title: str
    content: str
    category: TemplateCategory
    platforms: list[Platform]
    placeholders: list[Placeholder] = Field(default_factory=list)
    is_system: bool = False
    is_favorite: bool = False
    usage_count: int = 0
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)
    preview_image: Optional[str] = None


class CreateTemplateRequest(BaseModel):
    title: str
    content: str
    category: TemplateCategory
    platforms: list[Platform]
    placeholders: list[Placeholder] = Field(default_factory=list)


class FillTemplateRequest(BaseModel):
    template_id: str
    values: dict[str, str]
    platforms: list[Platform]
