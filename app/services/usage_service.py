"""Feature usage tracking for owner analytics."""

from __future__ import annotations

import secrets
from datetime import datetime

from app.models.features import UsageEvent


def feature_from_path(path: str) -> str:
    """Map an API path to a stable product feature key."""
    clean_path = path.split("?", 1)[0].strip("/")
    parts = clean_path.split("/")
    if len(parts) >= 3 and parts[0] == "api" and parts[1] == "v1":
        return parts[2].replace("-", "_") or "api"
    if len(parts) >= 2 and parts[0] == "api" and parts[1] == "internal":
        return "n8n_internal"
    return parts[0].replace("-", "_") if parts and parts[0] else "app"


def should_track_path(path: str) -> bool:
    """Return whether the request path is useful for product usage stats."""
    return path.startswith("/api/v1/") or path.startswith("/api/internal/")


async def record_usage_event(
    *,
    user_id: str,
    method: str,
    path: str,
    status_code: int,
    duration_ms: int | None = None,
    team_id: str | None = None,
    project_id: str | None = None,
) -> None:
    """Persist a compact usage event without request bodies or secrets."""
    from app.store.store import store

    event = UsageEvent(
        id=secrets.token_hex(6),
        user_id=user_id,
        method=method.upper(),
        path=path.split("?", 1)[0],
        feature=feature_from_path(path),
        status_code=status_code,
        team_id=team_id,
        project_id=project_id,
        duration_ms=duration_ms,
        created_at=datetime.now(),
    )
    store.usage_events.append(event)
    if len(store.usage_events) > 1000:
        store.usage_events = store.usage_events[-1000:]
    await store.save_async()
