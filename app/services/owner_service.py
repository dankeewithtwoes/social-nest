"""Project-owner authorization helpers."""

from __future__ import annotations

from fastapi import HTTPException, status

from app.config import settings
from app.models.auth import User


def is_project_owner(user: User) -> bool:
    """Return whether the user owns the Social Nest installation."""
    from app.store.store import store

    owner_email = (settings.owner_email or "").strip().lower()
    if owner_email:
        return user.email.lower() == owner_email
    active_users = [candidate for candidate in store.users.values() if candidate.active]
    if not active_users:
        return False
    first_user = min(active_users, key=lambda candidate: (candidate.created_at, candidate.id))
    return user.id == first_user.id


def require_project_owner(user: User) -> None:
    """Reject non-owner users."""
    if not is_project_owner(user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Project owner access required")
