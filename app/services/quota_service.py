"""JSON-store usage metering and plan limit enforcement."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import HTTPException

from app.models.billing import METRIC_FIELDS, UNLIMITED, limits_for, next_plan
from app.store.store import store


def current_period() -> str:
    """Return the current billing period key."""
    return datetime.now().strftime("%Y-%m")


def get_workspace_plan(workspace_id: str) -> str:
    """Return a workspace plan, defaulting to the free tier."""
    team = store.teams.get(workspace_id)
    return team.plan if team else "free"


def _keys(workspace_id: str, metric: str, period: str) -> tuple[Any, ...]:
    return (
        (workspace_id, metric, period),
        (workspace_id, metric),
        f"{workspace_id}:{metric}:{period}",
    )


def _get_used(workspace_id: str, metric: str, period: str | None = None) -> int:
    period = period or current_period()
    counters = getattr(store, "usage_counters", {})
    for key in _keys(workspace_id, metric, period):
        if key in counters:
            return int(counters[key])
    return 0


def _set_used(workspace_id: str, metric: str, used: int, period: str | None = None) -> None:
    period = period or current_period()
    counters = getattr(store, "usage_counters", {})
    counters[f"{workspace_id}:{metric}:{period}"] = int(used)
    legacy_key = (workspace_id, metric)
    if legacy_key in counters:
        counters[legacy_key] = int(used)
    store.usage_counters = counters


def quota_state(workspace_id: str, metric: str) -> dict[str, Any]:
    """Return current usage and limit for one metric."""
    plan = get_workspace_plan(workspace_id)
    limit = getattr(limits_for(plan), METRIC_FIELDS[metric])
    used = _get_used(workspace_id, metric)
    return {
        "metric": metric,
        "used": used,
        "limit": limit,
        "unlimited": limit == UNLIMITED,
        "remaining": max(limit - used, 0) if limit != UNLIMITED else None,
        "plan": plan,
    }


def usage_summary(workspace_id: str) -> dict[str, Any]:
    """Return usage for all metered metrics in the current period."""
    return {
        "period": current_period(),
        "plan": get_workspace_plan(workspace_id),
        "metrics": {metric: quota_state(workspace_id, metric) for metric in METRIC_FIELDS},
    }


def _quota_error(metric: str, state: dict[str, Any]) -> HTTPException:
    upgrade = next_plan(state["plan"])
    return HTTPException(
        status_code=402,
        detail={
            "code": "quota_exceeded",
            "metric": metric,
            "used": state["used"],
            "limit": state["limit"],
            "plan": state["plan"],
            "upgrade_to": upgrade.value if upgrade else None,
            "message": f"Plan limit for {metric} is exhausted.",
        },
    )


async def require_quota(workspace_id: str, metric: str, amount: int = 1) -> None:
    """Validate that the workspace has enough quota for a metric."""
    if metric not in METRIC_FIELDS:
        return
    state = quota_state(workspace_id, metric)
    if state["unlimited"]:
        return
    if state["used"] + amount > state["limit"]:
        raise _quota_error(metric, state)


async def charge_usage(workspace_id: str, metric: str, amount: int = 1) -> int:
    """Increment usage for a metric and persist the store."""
    if metric not in METRIC_FIELDS:
        return 0
    used = _get_used(workspace_id, metric) + amount
    _set_used(workspace_id, metric, used)
    await store.save_async()
    return used
