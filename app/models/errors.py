"""Structured error models for API responses and admin diagnostics."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

ErrorCode = Literal[
    "validation_error",
    "auth_error",
    "permission_error",
    "ai_api_error",
    "rate_limit_error",
    "quota_exceeded",
    "network_error",
    "store_error",
    "not_found",
    "server_error",
    "unknown_error",
]


class APIErrorBody(BaseModel):
    """Stable error body returned by API exception handlers."""

    code: ErrorCode
    message: str
    details: dict[str, Any] = Field(default_factory=dict)
    request_id: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ErrorEvent(BaseModel):
    """Persisted backend error event for the admin error journal."""

    id: str
    code: ErrorCode
    message: str
    details: dict[str, Any] = Field(default_factory=dict)
    request_id: str
    method: str
    path: str
    status_code: int
    user_id: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
