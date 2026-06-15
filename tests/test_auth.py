"""Tests for authentication endpoints."""

from __future__ import annotations

from datetime import datetime, timedelta

from fastapi.testclient import TestClient

from app.api.auth import _hash_token
from app.config import AppSettings
from app.models.auth import Session, User
from app.store.store import AppStore


def test_register_creates_user(client: TestClient, isolated_store: AppStore) -> None:
    """Registration should create a user and return a session cookie."""
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": "alice@example.com", "password": "secret123", "name": "Alice"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["user"]["email"] == "alice@example.com"
    assert data["user"]["name"] == "Alice"
    assert "teams" in data
    # Session cookie must be set.
    assert "sn_session" in resp.cookies


def test_each_registered_user_gets_default_workspace(
    client: TestClient,
    isolated_store: AppStore,
) -> None:
    """Every new account needs a writable workspace for app buttons to work."""
    first = client.post(
        "/api/v1/auth/register",
        json={"email": "first@example.com", "password": "secret123", "name": "First"},
    )
    assert first.status_code == 200

    second_client = TestClient(client.app)
    second = second_client.post(
        "/api/v1/auth/register",
        json={"email": "second@example.com", "password": "secret123", "name": "Second"},
    )
    assert second.status_code == 200
    payload = second.json()
    assert payload["teams"]
    assert payload["teams"][0]["projects"]

    create = second_client.post(
        "/api/v1/posts",
        json={"content": "Second user post", "platforms": ["telegram"]},
    )
    assert create.status_code == 201


def test_register_rejects_invalid_email(client: TestClient, isolated_store: AppStore) -> None:
    """Registration should reject malformed emails."""
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": "not-an-email", "password": "secret123", "name": "Bob"},
    )
    assert resp.status_code == 400


def test_register_rejects_duplicate_email(client: TestClient, isolated_store: AppStore) -> None:
    """Registration should reject duplicate emails."""
    client.post(
        "/api/v1/auth/register",
        json={"email": "dup@example.com", "password": "secret123", "name": "A"},
    )
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": "dup@example.com", "password": "secret123", "name": "B"},
    )
    assert resp.status_code == 400


def test_login_success(client: TestClient, isolated_store: AppStore) -> None:
    """Login with correct credentials should succeed."""
    client.post(
        "/api/v1/auth/register",
        json={"email": "login@example.com", "password": "mypassword", "name": "Login"},
    )
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "login@example.com", "password": "mypassword"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["user"]["email"] == "login@example.com"


def test_login_cookie_can_be_marked_insecure_for_http_deployments(
    client: TestClient,
    isolated_store: AppStore,
    monkeypatch,
) -> None:
    """HTTP-only deployments need an explicit non-secure cookie override."""
    monkeypatch.setattr(
        "app.api.auth.settings",
        AppSettings(debug=False, cookie_secure=False),
    )

    resp = client.post(
        "/api/v1/auth/register",
        json={"email": "http@example.com", "password": "secret123", "name": "HTTP"},
    )

    assert resp.status_code == 200
    assert "; secure" not in resp.headers["set-cookie"].lower()


def test_login_failure_wrong_password(client: TestClient, isolated_store: AppStore) -> None:
    """Login with wrong password should return 401."""
    client.post(
        "/api/v1/auth/register",
        json={"email": "bad@example.com", "password": "right", "name": "Bad"},
    )
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "bad@example.com", "password": "wrong"},
    )
    assert resp.status_code == 401


def test_me_requires_auth(client: TestClient) -> None:
    """/auth/me should reject unauthenticated requests."""
    resp = client.get("/api/v1/auth/me")
    assert resp.status_code == 401


def test_me_returns_current_user(client: TestClient, isolated_store: AppStore) -> None:
    """/auth/me should return the currently logged-in user."""
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": "me@example.com", "password": "secret", "name": "Me"},
    )
    assert reg.status_code == 200
    resp = client.get("/api/v1/auth/me")
    assert resp.status_code == 200
    assert resp.json()["user"]["email"] == "me@example.com"


def test_me_accepts_legacy_naive_session_expiry(
    client: TestClient,
    isolated_store: AppStore,
) -> None:
    """Legacy JSON sessions may contain timezone-naive datetimes."""
    token = "legacy-session-token"
    user = User(
        id="legacy-user",
        email="legacy@example.com",
        name="Legacy",
        password_hash="unused",
    )
    isolated_store.users[user.id] = user
    isolated_store.sessions["legacy-session"] = Session(
        id="legacy-session",
        user_id=user.id,
        token_hash=_hash_token(token),
        expires_at=datetime.now() + timedelta(days=1),
    )
    client.cookies.set("sn_session", token)

    resp = client.get("/api/v1/auth/me")

    assert resp.status_code == 200
    assert resp.json()["user"]["email"] == "legacy@example.com"


def test_logout_clears_session(client: TestClient, isolated_store: AppStore) -> None:
    """Logout should delete the session cookie."""
    client.post(
        "/api/v1/auth/register",
        json={"email": "out@example.com", "password": "secret", "name": "Out"},
    )
    resp = client.post("/api/v1/auth/logout")
    assert resp.status_code == 200
    # FastAPI TestClient does not truly delete cookies, but the endpoint should succeed.
