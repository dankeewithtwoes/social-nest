from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from app.config import settings
from app.models.auth import LoginRequest, RegisterRequest, Session, User, UserPublic
from app.services.owner_service import is_project_owner
from app.store.store import store

router = APIRouter(prefix="/auth", tags=["auth"])

COOKIE_NAME = "sn_session"
SESSION_DAYS = 30
PBKDF2_ITERATIONS = 260_000


def _new_id() -> str:
    return secrets.token_hex(6)


def _normalize_email(email: str) -> str:
    return email.strip().lower()


def _hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PBKDF2_ITERATIONS,
    )
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def _verify_password(password: str, password_hash: str) -> bool:
    try:
        algorithm, raw_iterations, raw_salt, raw_digest = password_hash.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(raw_salt),
            int(raw_iterations),
        )
        return hmac.compare_digest(digest.hex(), raw_digest)
    except Exception:
        return False


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _session_cookie_secure() -> bool:
    if settings.cookie_secure is not None:
        return settings.cookie_secure
    return not settings.debug


def _is_session_expired(session: Session) -> bool:
    """Handle old JSON sessions stored before timezone-aware expiries."""
    expires_at = session.expires_at
    if expires_at.tzinfo is None or expires_at.tzinfo.utcoffset(expires_at) is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    return expires_at < datetime.now(UTC)


def _public_user(user: User) -> dict[str, Any]:
    data = UserPublic(
        id=user.id,
        email=user.email,
        name=user.name,
        avatar_url=user.avatar_url,
        created_at=user.created_at,
    ).model_dump()
    data["is_owner"] = is_project_owner(user)
    return data


def _workspace_payload(user: User) -> dict[str, Any]:
    teams = []
    for membership in store.list_user_memberships(user.id):
        team = store.teams.get(membership.team_id)
        if not team:
            continue
        projects = store.list_projects_for_team(team.id)
        teams.append(
            {
                "id": team.id,
                "name": team.name,
                "owner_id": team.owner_id,
                "role": "admin" if team.owner_id == user.id else membership.role.value,
                "projects": [p.model_dump() for p in projects],
            }
        )
    pending_invites = [
        invite.model_dump()
        for invite in store.team_invites.values()
        if invite.email.lower() == user.email.lower() and invite.accepted_at is None
    ]
    return {"teams": teams, "pending_invites": pending_invites}


async def _set_session_cookie(response: Response, user: User) -> None:
    token = secrets.token_urlsafe(48)
    expires_at = datetime.now(UTC) + timedelta(days=SESSION_DAYS)
    session = Session(
        id=_new_id(),
        user_id=user.id,
        token_hash=_hash_token(token),
        expires_at=expires_at,
    )
    store.sessions[session.id] = session
    await store.save_async()
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=SESSION_DAYS * 24 * 60 * 60,
        httponly=True,
        secure=_session_cookie_secure(),
        samesite="lax",
        path="/",
    )


async def get_user_by_session_token(token: str | None) -> User | None:
    """Resolve a session cookie token to an active user, if possible."""
    if not token:
        return None
    session = store.get_session_by_hash(_hash_token(token))
    if not session or _is_session_expired(session):
        return None
    user = store.users.get(session.user_id)
    return user if user and user.active else None


async def get_current_user(request: Request) -> User:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    session = store.get_session_by_hash(_hash_token(token))
    if not session:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid session")
    if _is_session_expired(session):
        store.delete_session(session.id)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired")
    user = store.users.get(session.user_id)
    if not user or not user.active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User not found")
    return user


CURRENT_USER = Depends(get_current_user)


@router.post("/register")
async def register(req: RegisterRequest, response: Response) -> Any:
    email = _normalize_email(req.email)
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(400, "Invalid email")
    if store.get_user_by_email(email):
        raise HTTPException(400, "Email is already registered")

    is_first_user = not store.users
    user = User(
        id=_new_id(),
        email=email,
        name=req.name.strip() or email.split("@", 1)[0],
        password_hash=_hash_password(req.password),
    )
    store.users[user.id] = user
    await store.save_async()

    store.create_default_workspace_for_user(
        user,
        migrate_orphan_posts=is_first_user,
    )

    await _set_session_cookie(response, user)
    return {"user": _public_user(user), **_workspace_payload(user)}


@router.post("/login")
async def login(req: LoginRequest, response: Response) -> Any:
    user = store.get_user_by_email(req.email)
    if not user or not _verify_password(req.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    await _set_session_cookie(response, user)
    return {"user": _public_user(user), **_workspace_payload(user)}


@router.get("/me")
async def me(user: User = CURRENT_USER) -> Any:
    return {"user": _public_user(user), **_workspace_payload(user)}


@router.post("/logout")
async def logout(request: Request, response: Response) -> Any:
    token = request.cookies.get(COOKIE_NAME)
    if token:
        session = store.get_session_by_hash(_hash_token(token))
        if session:
            store.delete_session(session.id)
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}
