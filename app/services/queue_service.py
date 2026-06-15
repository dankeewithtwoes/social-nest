"""Inline JSON-store job queue used by editor and AI tasks."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from app.store.store import store


def _now() -> str:
    return datetime.now().isoformat()


async def enqueue(
    kind: str,
    params: dict[str, Any],
    *,
    workspace_id: str | None = None,
    user_id: str | None = None,
) -> str:
    """Create and execute a job, returning a polling id."""
    job_id = uuid.uuid4().hex[:24]
    store.jobs[job_id] = {
        "id": job_id,
        "kind": kind,
        "status": "queued",
        "progress": 0,
        "progress_label": "Queued",
        "workspace_id": workspace_id,
        "user_id": user_id,
        "params": params,
        "result": None,
        "error": None,
        "created_at": _now(),
        "finished_at": None,
    }
    await store.save_async()
    from app.worker import execute_job

    await execute_job(job_id, kind, params, workspace_id)
    return job_id


def update_job(
    job_id: str,
    *,
    status: str | None = None,
    progress: int | None = None,
    progress_label: str | None = None,
    result: dict[str, Any] | None = None,
    error: str | None = None,
) -> None:
    """Update a stored job snapshot."""
    job = store.jobs.get(job_id)
    if job is None:
        return
    if status is not None:
        job["status"] = status
        if status in {"done", "failed"}:
            job["finished_at"] = _now()
    if progress is not None:
        job["progress"] = progress
    if progress_label is not None:
        job["progress_label"] = progress_label
    if result is not None:
        job["result"] = result
    if error is not None:
        job["error"] = error


def get_job(job_id: str) -> dict[str, Any] | None:
    """Return a job snapshot by id."""
    job = store.jobs.get(job_id)
    return dict(job) if job is not None else None
