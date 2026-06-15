"""Owner-only administration and product usage analytics."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

import app.api.n8n as n8n
from app.api.auth import get_current_user
from app.models.admin import AdminAISettingsUpdate
from app.models.auth import User
from app.models.enums import PostStatus
from app.models.errors import ErrorCode
from app.services.admin_service import (
    build_admin_ai_settings_payload,
    build_ai_request_stats,
    build_error_journal,
    update_admin_ai_settings,
)
from app.services.owner_service import require_project_owner
from app.services.post_stats_service import build_post_stats
from app.store.store import store

router = APIRouter(prefix="/admin", tags=["admin"])
CURRENT_USER = Depends(get_current_user)

KNOWN_FEATURES = [
    "posts",
    "analytics",
    "ai",
    "ai_studio",
    "ai_images",
    "n8n",
    "n8n_internal",
    "templates",
    "calendar",
    "team",
    "reports",
    "rss",
    "autopilot",
    "bulk",
    "accounts",
    "mentions",
    "integrations",
    "hashtags",
    "biolink",
    "watermark",
]


def _as_utc_naive(value: datetime) -> datetime:
    """Normalize datetimes for comparisons across old and new store data."""
    if value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


def _last_iso(values: list[datetime]) -> str | None:
    if not values:
        return None
    return max(_as_utc_naive(value) for value in values).isoformat()


def _duration_summary(durations: list[int]) -> dict[str, int]:
    durations = sorted(duration for duration in durations if duration is not None)
    if not durations:
        return {"avg_ms": 0, "p95_ms": 0, "max_ms": 0}
    p95_index = min(len(durations) - 1, round((len(durations) - 1) * 0.95))
    return {
        "avg_ms": round(sum(durations) / len(durations)),
        "p95_ms": durations[p95_index],
        "max_ms": max(durations),
    }


def _active_sessions_by_user() -> Counter[str]:
    now = _as_utc_naive(datetime.now(UTC))
    return Counter(
        session.user_id
        for session in store.sessions.values()
        if _as_utc_naive(session.expires_at) > now
    )


def _n8n_job_user_id(job: dict[str, Any]) -> str:
    for event in job.get("events", []):
        if not isinstance(event, dict):
            continue
        launch_payload = event.get("launchPayload")
        if isinstance(launch_payload, dict) and launch_payload.get("userId"):
            return str(launch_payload["userId"])
        if event.get("userId"):
            return str(event["userId"])
    return ""


def _build_feature_usage() -> dict[str, dict[str, Any]]:
    usage: dict[str, dict[str, Any]] = {
        feature: {
            "requests": 0,
            "errors": 0,
            "users": 0,
            "avg_ms": 0,
            "p95_ms": 0,
            "max_ms": 0,
            "error_rate": 0,
            "last_used_at": None,
        }
        for feature in KNOWN_FEATURES
    }
    users_by_feature: dict[str, set[str]] = defaultdict(set)
    durations_by_feature: dict[str, list[int]] = defaultdict(list)
    last_used_by_feature: dict[str, datetime] = {}
    for event in store.usage_events:
        feature = event.feature
        usage.setdefault(
            feature,
            {
                "requests": 0,
                "errors": 0,
                "users": 0,
                "avg_ms": 0,
                "p95_ms": 0,
                "max_ms": 0,
                "error_rate": 0,
                "last_used_at": None,
            },
        )
        usage[feature]["requests"] += 1
        users_by_feature[feature].add(event.user_id)
        if event.duration_ms is not None:
            durations_by_feature[feature].append(event.duration_ms)
        if (
            feature not in last_used_by_feature
            or _as_utc_naive(event.created_at)
            > _as_utc_naive(last_used_by_feature[feature])
        ):
            last_used_by_feature[feature] = event.created_at
        if event.status_code >= 400:
            usage[feature]["errors"] += 1

    for feature, stats in usage.items():
        requests = int(stats["requests"])
        stats["users"] = len(users_by_feature[feature])
        stats.update(_duration_summary(durations_by_feature[feature]))
        stats["error_rate"] = round((int(stats["errors"]) / requests) * 100) if requests else 0
        stats["last_used_at"] = (
            _as_utc_naive(last_used_by_feature[feature]).isoformat()
            if feature in last_used_by_feature
            else None
        )
    return dict(sorted(usage.items(), key=lambda item: item[1]["requests"], reverse=True))


def _build_api_latency() -> dict[str, Any]:
    durations = [
        event.duration_ms
        for event in store.usage_events
        if event.duration_ms is not None
    ]
    if not durations:
        return {"requests_tracked": 0, "avg_ms": 0, "p95_ms": 0, "max_ms": 0}
    return {"requests_tracked": len(durations), **_duration_summary(durations)}


def _build_usage_by_day() -> list[dict[str, Any]]:
    days: dict[str, dict[str, Any]] = {}
    for event in store.usage_events:
        day = _as_utc_naive(event.created_at).date().isoformat()
        row = days.setdefault(
            day,
            {
                "date": day,
                "requests": 0,
                "errors": 0,
                "users": set(),
                "features": Counter(),
                "durations": [],
            },
        )
        row["requests"] += 1
        row["features"][event.feature] += 1
        row["users"].add(event.user_id)
        if event.duration_ms is not None:
            row["durations"].append(event.duration_ms)
        if event.status_code >= 400:
            row["errors"] += 1
    result = []
    for day in sorted(days):
        row = days[day]
        requests = int(row["requests"])
        result.append(
            {
                "date": day,
                "requests": requests,
                "errors": int(row["errors"]),
                "error_rate": round((int(row["errors"]) / requests) * 100)
                if requests
                else 0,
                "users": len(row["users"]),
                "top_features": [
                    {"feature": feature, "requests": count}
                    for feature, count in row["features"].most_common(5)
                ],
                **_duration_summary(row["durations"]),
            }
        )
    return result[-30:]


def _build_release_health(workflows: list[dict[str, Any]]) -> dict[str, Any]:
    warnings = [
        f"{workflow['id']}: {warning}"
        for workflow in workflows
        for warning in workflow.get("releaseWarnings", [])
    ]
    ready_workflows = len(
        [workflow for workflow in workflows if workflow.get("releaseReady")]
    )
    score = 100
    if workflows:
        score = round((ready_workflows / len(workflows)) * 100)
    if warnings:
        score = min(score, 85)
    return {
        "score": score,
        "ready": not warnings,
        "ready_workflows": ready_workflows,
        "total_workflows": len(workflows),
        "warnings": warnings,
    }


def _job_workflow_id(job: dict[str, Any]) -> str:
    workflow_id = str(job.get("workflowId") or job.get("type") or "")
    if workflow_id:
        return workflow_id
    for event in job.get("events", []):
        if isinstance(event, dict) and event.get("workflowId"):
            return str(event["workflowId"])
    return "unknown"


def _job_updated_at(job: dict[str, Any]) -> str:
    return str(job.get("updatedAt") or job.get("createdAt") or "")


def _build_workflow_health(
    workflows: list[dict[str, Any]],
    jobs: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for workflow in workflows:
        workflow_jobs = [job for job in jobs if _job_workflow_id(job) == workflow["id"]]
        workflow_jobs.sort(key=_job_updated_at, reverse=True)
        failed = len(
            [
                job
                for job in workflow_jobs
                if str(job.get("status") or "").lower() in {"failed", "error"}
            ]
        )
        rows.append(
            {
                **workflow,
                "jobs": len(workflow_jobs),
                "failed_jobs": failed,
                "error_rate": round((failed / len(workflow_jobs)) * 100)
                if workflow_jobs
                else 0,
                "last_run_at": _job_updated_at(workflow_jobs[0])
                if workflow_jobs
                else None,
                "last_status": workflow_jobs[0].get("status")
                if workflow_jobs
                else None,
            }
        )
    return rows


def _build_user_rows(n8n_jobs_by_user: Counter[str]) -> list[dict[str, Any]]:
    memberships_by_user = Counter(m.user_id for m in store.team_memberships.values())
    proposals_by_user = Counter(p.author_user_id for p in store.proposals.values())
    sessions_by_user = _active_sessions_by_user()
    posts_by_user: Counter[str] = Counter()
    ai_posts_by_user: Counter[str] = Counter()
    platforms_by_user: dict[str, Counter[str]] = defaultdict(Counter)
    feature_usage_by_user: dict[str, Counter[str]] = defaultdict(Counter)
    feature_detail_by_user: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    activity_by_user: dict[str, list[datetime]] = defaultdict(list)
    errors_by_user: Counter[str] = Counter()
    durations_by_user: dict[str, list[int]] = defaultdict(list)
    last_error_by_user: dict[str, list[datetime]] = defaultdict(list)

    for post in store.posts.values():
        user_id = post.created_by_user_id or ""
        if not user_id:
            continue
        posts_by_user[user_id] += 1
        if post.ai_generated:
            ai_posts_by_user[user_id] += 1
        for platform in post.platforms:
            platforms_by_user[user_id][platform.value] += 1

    for event in store.usage_events:
        feature_usage_by_user[event.user_id][event.feature] += 1
        activity_by_user[event.user_id].append(event.created_at)
        if event.duration_ms is not None:
            durations_by_user[event.user_id].append(event.duration_ms)
        if event.status_code >= 400:
            errors_by_user[event.user_id] += 1
            last_error_by_user[event.user_id].append(event.created_at)
        feature_stats = feature_detail_by_user[event.user_id].setdefault(
            event.feature,
            {
                "requests": 0,
                "errors": 0,
                "durations": [],
                "last_used_at": None,
            },
        )
        feature_stats["requests"] += 1
        if event.duration_ms is not None:
            feature_stats["durations"].append(event.duration_ms)
        if event.status_code >= 400:
            feature_stats["errors"] += 1
        if (
            feature_stats["last_used_at"] is None
            or _as_utc_naive(event.created_at)
            > _as_utc_naive(feature_stats["last_used_at"])
        ):
            feature_stats["last_used_at"] = event.created_at

    rows = []
    for user in sorted(store.users.values(), key=lambda item: item.created_at):
        requests = sum(feature_usage_by_user[user.id].values())
        latency = _duration_summary(durations_by_user[user.id])
        feature_detail = {}
        for feature, stats in feature_detail_by_user[user.id].items():
            feature_requests = int(stats["requests"])
            feature_detail[feature] = {
                "requests": feature_requests,
                "errors": int(stats["errors"]),
                "error_rate": round((int(stats["errors"]) / feature_requests) * 100)
                if feature_requests
                else 0,
                "last_used_at": _as_utc_naive(stats["last_used_at"]).isoformat()
                if stats["last_used_at"]
                else None,
                **_duration_summary(stats["durations"]),
            }
        rows.append(
            {
                "id": user.id,
                "email": user.email,
                "name": user.name,
                "active": user.active,
                "created_at": user.created_at.isoformat(),
                "teams": memberships_by_user[user.id],
                "posts": posts_by_user[user.id],
                "ai_generated_posts": ai_posts_by_user[user.id],
                "proposals": proposals_by_user[user.id],
                "n8n_jobs": n8n_jobs_by_user[user.id],
                "active_sessions": sessions_by_user[user.id],
                "last_activity_at": _last_iso(activity_by_user[user.id]),
                "last_error_at": _last_iso(last_error_by_user[user.id]),
                "requests": requests,
                "errors": errors_by_user[user.id],
                "error_rate": round((errors_by_user[user.id] / requests) * 100)
                if requests
                else 0,
                "avg_latency_ms": latency["avg_ms"],
                "p95_latency_ms": latency["p95_ms"],
                "platforms": dict(platforms_by_user[user.id]),
                "feature_usage": dict(feature_usage_by_user[user.id]),
                "feature_usage_detail": feature_detail,
                "top_features": [
                    {"feature": feature, "requests": count}
                    for feature, count in feature_usage_by_user[user.id].most_common(5)
                ],
            }
        )
    return rows


@router.get("/overview")
async def get_owner_admin_overview(user: User = CURRENT_USER) -> dict[str, Any]:
    """Return global product usage stats for the Social Nest owner."""
    require_project_owner(user)

    posts_by_status = Counter(post.status.value for post in store.posts.values())
    posts_by_platform: Counter[str] = Counter()
    posts_by_team = Counter(post.team_id or "unassigned" for post in store.posts.values())
    for post in store.posts.values():
        for platform in post.platforms:
            posts_by_platform[platform.value] += 1

    n8n_jobs = list(n8n.get_n8n_job_records())
    n8n_workflows = n8n.get_n8n_workflow_records()
    n8n_workflow_health = _build_workflow_health(n8n_workflows, n8n_jobs)
    release_health = _build_release_health(n8n_workflow_health)
    n8n_jobs_by_user = Counter(_n8n_job_user_id(job) for job in n8n_jobs)
    n8n_jobs_by_user.pop("", None)
    active_sessions_by_user = _active_sessions_by_user()
    post_stats = build_post_stats().model_dump(mode="json")
    recent_errors = [
        event.model_dump()
        for event in sorted(
            [event for event in store.usage_events if event.status_code >= 400],
            key=lambda item: item.created_at,
            reverse=True,
        )[:20]
    ]

    return {
        "owner": {"id": user.id, "email": user.email, "name": user.name},
        "totals": {
            "users": len(store.users),
            "active_users": len(
                [candidate for candidate in store.users.values() if candidate.active]
            ),
            "active_sessions": sum(active_sessions_by_user.values()),
            "teams": len(store.teams),
            "projects": len(store.projects),
            "posts": len(store.posts),
            "published_posts": posts_by_status.get(PostStatus.PUBLISHED.value, 0),
            "scheduled_posts": posts_by_status.get(PostStatus.SCHEDULED.value, 0),
            "ai_generated_posts": len([post for post in store.posts.values() if post.ai_generated]),
            "templates": len(store.templates),
            "rss_feeds": len(store.rss_feeds),
            "generated_images": len(store.generated_images),
            "n8n_jobs": len(n8n_jobs),
            "usage_events": len(store.usage_events),
        },
        "post_stats": post_stats,
        "posts_by_status": dict(posts_by_status),
        "posts_by_platform": dict(posts_by_platform),
        "posts_by_team": dict(posts_by_team),
        "feature_usage": _build_feature_usage(),
        "users": _build_user_rows(n8n_jobs_by_user),
        "api_latency": _build_api_latency(),
        "usage_by_day": _build_usage_by_day(),
        "recent_errors": recent_errors,
        "recent_usage": [
            event.model_dump()
            for event in sorted(
                store.usage_events,
                key=lambda item: item.created_at,
                reverse=True,
            )[:30]
        ],
        "release": release_health,
        "n8n": {
            "workflows": n8n_workflow_health,
            "jobs_by_status": dict(
                Counter(str(job.get("status") or "unknown") for job in n8n_jobs)
            ),
            "jobs_by_workflow": dict(
                Counter(
                    _job_workflow_id(job) for job in n8n_jobs
                )
            ),
        },
    }


class AITokensResponse(BaseModel):
    scope: str
    hf_api_token: str
    hf_api_token_set: bool
    openrouter_api_key: str
    openrouter_api_key_set: bool


class UpdateAITokensRequest(BaseModel):
    hf_api_token: str | None = None
    openrouter_api_key: str | None = None


def _mask_token(token: str | None) -> str:
    if not token:
        return ""
    if len(token) <= 8:
        return "****"
    return "****" + token[-4:]


def _ai_tokens_payload() -> dict[str, Any]:
    hf_token = store.get_ai_token("hf_api_token")
    openrouter_key = store.get_ai_token("openrouter_api_key")
    return {
        "scope": "global",
        "hf_api_token": _mask_token(hf_token),
        "hf_api_token_set": bool(hf_token),
        "openrouter_api_key": _mask_token(openrouter_key),
        "openrouter_api_key_set": bool(openrouter_key),
    }


@router.get("/ai-tokens", response_model=AITokensResponse)
async def get_ai_tokens(user: User = Depends(get_current_user)) -> Any:
    """Get masked AI API tokens (owner only)."""
    require_project_owner(user)
    return _ai_tokens_payload()


@router.post("/ai-tokens")
async def update_ai_tokens(
    req: UpdateAITokensRequest,
    user: User = Depends(get_current_user),
) -> Any:
    """Update AI API tokens (owner only)."""
    require_project_owner(user)
    data = req.model_dump(exclude_none=True)
    for key, value in data.items():
        store.ai_tokens[key] = value.strip() or None
    await store.save_async()
    return _ai_tokens_payload()


@router.get("/errors")
async def get_error_journal(
    code: ErrorCode | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Return recent backend errors for the owner admin panel."""
    require_project_owner(user)
    return build_error_journal(code=code, limit=limit)


@router.get("/ai-stats")
async def get_ai_request_stats(user: User = Depends(get_current_user)) -> dict[str, Any]:
    """Return AI request usage, errors, rate limits, and latest statuses."""
    require_project_owner(user)
    return build_ai_request_stats()


@router.get("/ai-settings")
async def get_admin_ai_settings(user: User = Depends(get_current_user)) -> dict[str, Any]:
    """Return owner-managed AI defaults and server-owned preset templates."""
    require_project_owner(user)
    return build_admin_ai_settings_payload()


@router.post("/ai-settings")
async def update_admin_ai_settings_endpoint(
    req: AdminAISettingsUpdate,
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Update owner-managed default AI settings using validated controls."""
    require_project_owner(user)
    return await update_admin_ai_settings(req.default_settings)
