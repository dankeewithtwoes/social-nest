"""Tests for structured API errors and backend error journaling."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import AppSettings
from app.main import app
from app.store.store import AppStore


def test_http_exception_uses_structured_error_format(
    client: TestClient,
    isolated_store: AppStore,
) -> None:
    """HTTP errors should include code, message, request_id and be journaled."""
    response = client.get("/api/v1/admin/overview")

    assert response.status_code == 401
    body = response.json()
    assert body["code"] == "auth_error"
    assert body["message"]
    assert body["request_id"]
    assert body["timestamp"]
    assert body["detail"]["code"] == "auth_error"
    assert response.headers["x-request-id"] == body["request_id"]
    assert isolated_store.error_events
    assert isolated_store.error_events[-1].code == "auth_error"


def test_validation_error_uses_structured_error_format(
    client: TestClient,
    isolated_store: AppStore,
) -> None:
    """Request validation errors should use validation_error code."""
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "bad@example.com", "password": "x", "name": "Bad"},
    )

    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "validation_error"
    assert body["detail"]["code"] == "validation_error"
    assert isolated_store.error_events[-1].code == "validation_error"


def test_unhandled_exception_hides_details_in_production(
    isolated_store: AppStore,
    monkeypatch,
) -> None:
    """Production server errors should not expose exception messages."""
    monkeypatch.setattr("app.main.settings", AppSettings(debug=False))

    @app.get("/__test_error_handlers_boom", include_in_schema=False)
    async def _boom() -> None:
        raise RuntimeError("private stack detail")

    client = TestClient(app, raise_server_exceptions=False)
    response = client.get("/__test_error_handlers_boom")

    assert response.status_code == 500
    body = response.json()
    assert body["code"] == "server_error"
    assert body["message"] == "Internal server error"
    assert "private stack detail" not in response.text
    assert isolated_store.error_events[-1].code == "server_error"
