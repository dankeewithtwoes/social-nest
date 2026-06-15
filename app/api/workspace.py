from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from app.models.auth import User
from app.models.features import Project, TeamRole
from app.store.store import store

WRITE_ROLES = {TeamRole.ADMIN, TeamRole.EDITOR}


def require_team_access(user: User, team_id: str) -> Any:
    role = store.get_user_role(user.id, team_id)
    if not role:
        raise HTTPException(403, "No access to this team")
    return role


def require_team_role(user: User, team_id: str, roles: set[TeamRole]) -> Any:
    role = require_team_access(user, team_id)
    if role not in roles:
        raise HTTPException(403, "Insufficient team role")
    return role


def require_project_access(user: User, project_id: str) -> Project:
    project = store.projects.get(project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    require_team_access(user, project.team_id)
    return project


def require_project_write(user: User, project_id: str) -> Project:
    project = require_project_access(user, project_id)
    require_team_role(user, project.team_id, WRITE_ROLES)
    return project


def accessible_team_ids(user: User) -> set[str]:
    return {m.team_id for m in store.list_user_memberships(user.id)}


def ensure_post_access(user: User, post_id: str) -> Any:
    post = store.get_post(post_id)
    if not post:
        raise HTTPException(404, "Post not found")
    if post.team_id:
        require_team_access(user, post.team_id)
    return post


def ensure_post_write(user: User, post_id: str) -> Any:
    post = ensure_post_access(user, post_id)
    if post.team_id:
        require_team_role(user, post.team_id, WRITE_ROLES)
    return post
