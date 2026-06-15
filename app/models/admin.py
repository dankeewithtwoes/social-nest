"""Admin-facing request and response models."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from app.models.ai_settings import AIRequestSettings


class AdminAISettingsUpdate(BaseModel):
    """Validated default AI settings managed by the project owner."""

    model_config = ConfigDict(extra="forbid")

    default_settings: AIRequestSettings
