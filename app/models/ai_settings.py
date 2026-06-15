"""Validated user-facing AI settings."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

AIResponseStyle = Literal["brief", "detailed", "professional", "friendly"]
AILanguage = Literal["auto", "ru", "en", "es", "de", "fr", "pt", "it"]
AICreativity = Literal["low", "balanced", "high"]
AIResponseFormat = Literal["text", "list", "json", "steps"]
AISafetyMode = Literal["privacy", "no_dangerous_instructions"]
AIDomainMode = Literal[
    "posts",
    "comments",
    "profile_analysis",
    "moderation",
    "admin_summary",
]


def _default_safety() -> list[AISafetyMode]:
    """Return default safety guards for AI requests."""
    return ["privacy", "no_dangerous_instructions"]


class AIRequestSettings(BaseModel):
    """Validated AI controls selected by the user.

    These values are intentionally narrow enums. They may influence prompt
    construction, but they cannot replace or rewrite system instructions.
    """

    model_config = ConfigDict(extra="forbid")

    response_style: AIResponseStyle = "friendly"
    language: AILanguage = "auto"
    creativity: AICreativity = "balanced"
    response_format: AIResponseFormat = "text"
    safety: list[AISafetyMode] = Field(default_factory=_default_safety)
    domain: AIDomainMode = "posts"

    @field_validator("safety")
    @classmethod
    def _dedupe_safety(cls, value: list[AISafetyMode]) -> list[AISafetyMode]:
        """Keep safety options stable and unique."""
        seen: set[AISafetyMode] = set()
        result: list[AISafetyMode] = []
        for item in value:
            if item not in seen:
                seen.add(item)
                result.append(item)
        return result
