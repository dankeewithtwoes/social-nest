"""Helpers for structured API errors and persisted error events."""

from __future__ import annotations

import logging
import secrets
from datetime import UTC, datetime
from typing import Any, cast

from app.models.errors import APIErrorBody, ErrorCode, ErrorEvent

logger = logging.getLogger(__name__)

ERROR_EVENT_LIMIT = 500


def error_code_for_status(status_code: int) -> ErrorCode:
    """Map HTTP status codes to public Social Nest error codes."""
    if status_code == 401:
        return "auth_error"
    if status_code == 403:
        return "permission_error"
    if status_code == 404:
        return "not_found"
    if status_code == 422:
        return "validation_error"
    if status_code == 429:
        return "rate_limit_error"
    if status_code == 402:
        return "quota_exceeded"
    if status_code >= 500:
        return "server_error"
    return "validation_error"


def normalize_error_code(code: str | None, *, status_code: int) -> ErrorCode:
    """Return a supported public error code for arbitrary exception codes."""
    if code == "permission_denied":
        return "permission_error"
    supported = set(ErrorCode.__args__)  # type: ignore[attr-defined]
    if code in supported:
        return cast(ErrorCode, code)
    return error_code_for_status(status_code)


def status_code_for_error_code(code: ErrorCode) -> int:
    """Return the default HTTP status for a public Social Nest error code."""
    return {
        "validation_error": 400,
        "auth_error": 401,
        "permission_error": 403,
        "not_found": 404,
        "rate_limit_error": 429,
        "quota_exceeded": 402,
        "network_error": 503,
        "ai_api_error": 502,
        "store_error": 500,
        "server_error": 500,
        "unknown_error": 500,
    }[code]


def build_error_body(
    *,
    code: ErrorCode,
    message: str,
    request_id: str,
    details: dict[str, Any] | None = None,
) -> APIErrorBody:
    """Build a validated public API error body."""
    return APIErrorBody(
        code=code,
        message=message,
        details=details or {},
        request_id=request_id,
        timestamp=datetime.now(UTC),
    )


async def record_error_event(
    *,
    code: ErrorCode,
    message: str,
    request_id: str,
    method: str,
    path: str,
    status_code: int,
    details: dict[str, Any] | None = None,
    user_id: str | None = None,
) -> None:
    """Persist an error event without leaking secrets or stack traces."""
    try:
        from app.store.store import store

        store.error_events.append(
            ErrorEvent(
                id=secrets.token_hex(6),
                code=code,
                message=message,
                details=details or {},
                request_id=request_id,
                method=method,
                path=path,
                status_code=status_code,
                user_id=user_id,
            )
        )
        if len(store.error_events) > ERROR_EVENT_LIMIT:
            store.error_events = store.error_events[-ERROR_EVENT_LIMIT:]
        await store.save_async()
    except Exception as exc:
        logger.warning("Could not record error event %s: %s", request_id, exc)
