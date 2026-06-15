"""Business logic for owner-only administration views."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import UTC, datetime
from typing import Any

from app.constants.ai_request_instructions import (
    CREATIVITY_INSTRUCTIONS,
    DOMAIN_INSTRUCTIONS,
    FORMAT_INSTRUCTIONS,
    LANGUAGE_INSTRUCTIONS,
    SAFETY_INSTRUCTIONS,
    STYLE_INSTRUCTIONS,
)
from app.constants.ai_setting_presets import get_ai_setting_presets
from app.constants.openrouter_models import OPENROUTER_TOP_FREE_MODELS
from app.models.ai_settings import AIRequestSettings
from app.models.errors import ErrorCode
from app.models.features import UsageEvent

AI_FEATURES = {"ai", "ai_studio", "ai_images"}
AI_ERROR_CODES = {"ai_api_error", "rate_limit_error", "network_error", "auth_error"}


def _store() -> Any:
    from app.store.store import store

    return store


def _as_utc_naive(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


def _event_dump(event: Any) -> dict[str, Any]:
    if hasattr(event, "model_dump"):
        return event.model_dump(mode="json")
    return dict(event)


def build_error_journal(
    *,
    code: ErrorCode | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    """Return recent structured backend errors for the admin panel."""
    store = _store()
    events = list(store.error_events)
    counts = Counter(event.code for event in events)
    if code:
        events = [event for event in events if event.code == code]
    events.sort(key=lambda event: _as_utc_naive(event.created_at), reverse=True)
    bounded_limit = max(1, min(limit, 200))
    return {
        "errors": [_event_dump(event) for event in events[:bounded_limit]],
        "total": len(events),
        "counts": dict(counts),
        "filter": {"code": code, "limit": bounded_limit},
    }


def _usage_status_row(event: UsageEvent) -> dict[str, Any]:
    return {
        "source": "api",
        "feature": event.feature,
        "method": event.method,
        "path": event.path,
        "status_code": event.status_code,
        "duration_ms": event.duration_ms,
        "created_at": event.created_at.isoformat(),
    }


def build_ai_request_stats() -> dict[str, Any]:
    """Return AI API usage/error counters for owner diagnostics."""
    store = _store()
    usage_events = [
        event for event in store.usage_events if event.feature in AI_FEATURES
    ]
    api_errors = [event for event in usage_events if event.status_code >= 400]
    ai_error_events = [
        event for event in store.error_events if event.code in AI_ERROR_CODES
    ]
    feature_rows: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"requests": 0, "errors": 0, "rate_limits": 0, "last_status_code": None}
    )
    for event in usage_events:
        row = feature_rows[event.feature]
        row["requests"] += 1
        row["last_status_code"] = event.status_code
        if event.status_code >= 400:
            row["errors"] += 1
        if event.status_code == 429:
            row["rate_limits"] += 1

    provider_counts = Counter(
        str(event.details.get("provider") or "unknown")
        for event in ai_error_events
    )
    error_counts = Counter(event.code for event in ai_error_events)
    latest_statuses = sorted(
        [_usage_status_row(event) for event in usage_events],
        key=lambda row: str(row["created_at"]),
        reverse=True,
    )[:20]
    return {
        "requests": len(usage_events),
        "errors": len(api_errors) + len(ai_error_events),
        "rate_limits": len(
            [event for event in usage_events if event.status_code == 429]
        )
        + error_counts.get("rate_limit_error", 0),
        "by_feature": dict(feature_rows),
        "errors_by_code": dict(error_counts),
        "provider_errors": dict(provider_counts),
        "last_statuses": latest_statuses,
    }


def build_admin_ai_settings_payload() -> dict[str, Any]:
    """Return managed AI defaults and server-owned instruction templates."""
    store = _store()
    return {
        "default_settings": store.ai_default_settings.model_dump(),
        "presets": get_ai_setting_presets(),
        "openrouter_free_models": list(OPENROUTER_TOP_FREE_MODELS),
        "controlled_templates": {
            "response_style": STYLE_INSTRUCTIONS,
            "language": LANGUAGE_INSTRUCTIONS,
            "creativity": {
                key: instruction for key, (instruction, _) in CREATIVITY_INSTRUCTIONS.items()
            },
            "response_format": FORMAT_INSTRUCTIONS,
            "safety": SAFETY_INSTRUCTIONS,
            "domain": DOMAIN_INSTRUCTIONS,
        },
    }


async def update_admin_ai_settings(default_settings: AIRequestSettings) -> dict[str, Any]:
    """Persist validated default AI settings managed by the project owner."""
    store = _store()
    store.ai_default_settings = default_settings
    await store.save_async()
    return build_admin_ai_settings_payload()
