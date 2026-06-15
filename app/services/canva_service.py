"""Canva Connect API integration service.

Supports two modes:
- CANVA_MOCK=true  → mock designs via placeholder.com (default for dev)
- CANVA_MOCK=false → real Canva Connect API with OAuth 2.0
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime
from typing import Any
from urllib.parse import urlencode

from app.config import (
    CANVA_API_BASE,
    CANVA_AUTH_URL,
    CANVA_CLIENT_ID,
    CANVA_CLIENT_SECRET,
    CANVA_MOCK,
    CANVA_REDIRECT_URI,
    CANVA_SCOPES,
    CANVA_TOKEN_URL,
)
from app.constants.canva_presets import CANVA_PRESETS
from app.models.canva import (
    CanvaCreateRequest,
    CanvaDesign,
    CanvaExportRequest,
    CanvaPreset,
    CanvaToken,
    CanvaUserProfile,
)
from app.models.enums import Platform
from app.services.http_client import get_http_client
from app.store import store
from app.utils.pkce import generate_pkce

logger = logging.getLogger(__name__)


# ── OAuth 2.0 ────────────────────────────────────────────────


def get_auth_url() -> dict[str, Any]:
    """Generate Canva OAuth 2.0 authorization URL with PKCE."""
    code_verifier, code_challenge, state = generate_pkce()
    store.canva_state = f"{state}:{code_verifier}"
    store.save()

    params = {
        "response_type": "code",
        "client_id": CANVA_CLIENT_ID,
        "redirect_uri": CANVA_REDIRECT_URI,
        "scope": CANVA_SCOPES,
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    url = f"{CANVA_AUTH_URL}?{urlencode(params)}"
    return {"auth_url": url, "state": state}


async def exchange_code(code: str, state: str) -> dict[str, Any]:
    """Exchange authorization code for access + refresh tokens."""
    saved = store.canva_state
    if not saved or not saved.startswith(state + ":"):
        return {"ok": False, "detail": "Invalid state parameter"}

    code_verifier = saved.split(":", 1)[1]

    client = get_http_client()
    resp = await client.post(
        CANVA_TOKEN_URL,
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": CANVA_REDIRECT_URI,
            "client_id": CANVA_CLIENT_ID,
            "client_secret": CANVA_CLIENT_SECRET.get_secret_value(),  # type: ignore[union-attr]
            "code_verifier": code_verifier,
        },
    )
    if resp.status_code != 200:
        logger.error("Canva token exchange failed: %s %s", resp.status_code, resp.text)
        return {"ok": False, "detail": f"Token exchange failed: {resp.text}"}

    data = resp.json()
    token = CanvaToken(
        access_token=data["access_token"],
        refresh_token=data.get("refresh_token", ""),
        token_type=data.get("token_type", "Bearer"),
        expires_in=data.get("expires_in", 3600),
        scope=data.get("scope", ""),
    )

    # Get user profile
    profile = await _fetch_user_profile(token.access_token)
    if not profile:
        return {"ok": False, "detail": "Failed to fetch user profile"}

    store.set_canva_credentials(token, profile)
    store.canva_state = ""
    await store.save_async()

    return {
        "ok": True,
        "display_name": profile.display_name,
        "email": profile.email,
    }


async def refresh_token() -> bool:
    """Refresh the access token using the refresh token."""
    if not store.canva_token or not store.canva_token.refresh_token:
        return False

    client = get_http_client()
    resp = await client.post(
        CANVA_TOKEN_URL,
        data={
            "grant_type": "refresh_token",
            "refresh_token": store.canva_token.refresh_token,
            "client_id": CANVA_CLIENT_ID,
            "client_secret": CANVA_CLIENT_SECRET.get_secret_value(),  # type: ignore[union-attr]
        },
    )
    if resp.status_code != 200:
        logger.error("Canva token refresh failed: %s", resp.text)
        return False

    data = resp.json()
    store.canva_token = CanvaToken(
        access_token=data["access_token"],
        refresh_token=data.get("refresh_token", store.canva_token.refresh_token),
        token_type=data.get("token_type", "Bearer"),
        expires_in=data.get("expires_in", 3600),
        scope=data.get("scope", store.canva_token.scope),
    )
    await store.save_async()
    return True


async def _get_access_token() -> str | None:
    """Get a valid access token, refreshing if needed."""
    if not store.canva_token:
        return None
    if store.canva_token.is_expired:
        success = await refresh_token()
        if not success:
            return None
    return store.canva_token.access_token


async def _api_request(
    method: str,
    path: str,
    *,
    json_data: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Make an authenticated request to the Canva Connect API."""
    token = await _get_access_token()
    if not token:
        return None

    url = f"{CANVA_API_BASE}{path}"
    headers = {"Authorization": f"Bearer {token}"}

    client = get_http_client()
    resp = await client.request(
        method, url, headers=headers, json=json_data, params=params
    )
    if resp.status_code == 401:
        # Token might be expired, try refresh
        if await refresh_token() and store.canva_token:
            token = store.canva_token.access_token
            headers["Authorization"] = f"Bearer {token}"
            resp = await client.request(
                method, url, headers=headers, json=json_data, params=params
            )
    if resp.status_code >= 400:
        logger.error("Canva API %s %s → %s: %s", method, path, resp.status_code, resp.text)
        return None
    return resp.json() if resp.content else {}


async def _fetch_user_profile(access_token: str) -> CanvaUserProfile | None:
    """Fetch the authenticated user's profile."""
    client = get_http_client()
    resp = await client.get(
        f"{CANVA_API_BASE}/users/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    if resp.status_code != 200:
        logger.error("Failed to fetch Canva user: %s", resp.text)
        return None
    data = resp.json()
    user = data.get("user", data)
    return CanvaUserProfile(
        user_id=user.get("id", ""),
        display_name=user.get("display_name", user.get("name", "Canva User")),
        email=user.get("email"),
        avatar_url=user.get("avatar", {}).get("url") if isinstance(user.get("avatar"), dict) else None,
        team_id=user.get("team_id"),
        team_name=user.get("team_display_name"),
    )


def disconnect() -> None:
    """Disconnect Canva account."""
    store.clear_canva_credentials()
    store.save()


def get_status() -> dict[str, Any]:
    """Get Canva connection status."""
    if CANVA_MOCK:
        return {"connected": False, "mock": True, "message": "Canva в mock-режиме"}
    connected = store.is_canva_connected()
    result: dict[str, Any] = {"connected": connected, "mock": False}
    if connected and store.canva_user:
        result["display_name"] = store.canva_user.display_name
        result["email"] = store.canva_user.email
        result["avatar_url"] = store.canva_user.avatar_url
    return result


# ── Presets ───────────────────────────────────────────────────


def get_presets() -> list[CanvaPreset]:
    """Return available Canva size presets."""
    return CANVA_PRESETS


def get_preset_for_platform(platform: Platform) -> list[CanvaPreset]:
    """Return presets for a specific platform."""
    return [p for p in CANVA_PRESETS if p.platform == platform]


# ── Designs (real API or mock) ────────────────────────────────


async def create_design(request: CanvaCreateRequest) -> CanvaDesign:
    """Create a new Canva design."""
    # Determine dimensions from preset
    width, height = 1080, 1080
    if request.preset_name:
        for preset in CANVA_PRESETS:
            if preset.name == request.preset_name:
                width, height = preset.width, preset.height
                break
    elif request.platform:
        matching = get_preset_for_platform(request.platform)
        if matching:
            width, height = matching[0].width, matching[0].height

    if not CANVA_MOCK and store.is_canva_connected():
        # Real Canva API — create design
        body = {
            "design_type": {"type": "custom", "width": width, "height": height},
            "title": request.title or f"Дизайн {datetime.now().strftime('%d.%m %H:%M')}",
        }
        data = await _api_request("POST", "/designs", json_data=body)
        if data and data.get("design"):
            d = data["design"]
            design = CanvaDesign(
                id=d["id"],
                title=d.get("title", request.title or "Untitled"),
                thumbnail_url=d.get("thumbnail", {}).get("url", ""),
                edit_url=d.get("urls", {}).get("edit_url", f"https://www.canva.com/design/{d['id']}/edit"),
                export_url="",
                width=width,
                height=height,
                created_at=datetime.now(),
                updated_at=datetime.now(),
            )
            store.add_canva_design(design)
            await store.save_async()
            return design

    # Mock fallback
    design_id = uuid.uuid4().hex[:12]
    design = CanvaDesign(
        id=design_id,
        title=request.title or f"Design {design_id}",
        thumbnail_url=f"https://via.placeholder.com/{width}x{height}",
        edit_url=f"https://www.canva.com/design/{design_id}/edit",
        export_url=f"https://via.placeholder.com/{width}x{height}.png",
        width=width,
        height=height,
    )
    store.add_canva_design(design)
    await store.save_async()
    return design


async def list_designs(limit: int = 50) -> list[CanvaDesign]:
    """List user's Canva designs."""
    if not CANVA_MOCK and store.is_canva_connected():
        data = await _api_request("GET", "/designs", params={"limit": limit})
        if data and data.get("items"):
            designs = []
            for item in data["items"]:
                d = item if "id" in item else item.get("design", item)
                design = CanvaDesign(
                    id=d["id"],
                    title=d.get("title", "Untitled"),
                    thumbnail_url=d.get("thumbnail", {}).get("url", ""),
                    edit_url=d.get("urls", {}).get("edit_url", f"https://www.canva.com/design/{d['id']}/edit"),
                    export_url="",
                    width=d.get("width", 0),
                    height=d.get("height", 0),
                    created_at=datetime.fromisoformat(d["created_at"]) if d.get("created_at") else datetime.now(),
                    updated_at=datetime.fromisoformat(d["updated_at"]) if d.get("updated_at") else datetime.now(),
                )
                designs.append(design)
                store.canva_designs[design.id] = design
            await store.save_async()
            return designs

    return store.list_canva_designs()


async def get_design(design_id: str) -> CanvaDesign | None:
    """Get a specific Canva design."""
    if not CANVA_MOCK and store.is_canva_connected():
        data = await _api_request("GET", f"/designs/{design_id}")
        if data and data.get("design"):
            d = data["design"]
            design = CanvaDesign(
                id=d["id"],
                title=d.get("title", "Untitled"),
                thumbnail_url=d.get("thumbnail", {}).get("url", ""),
                edit_url=d.get("urls", {}).get("edit_url", f"https://www.canva.com/design/{d['id']}/edit"),
                export_url="",
                width=d.get("width", 0),
                height=d.get("height", 0),
            )
            store.canva_designs[design.id] = design
            await store.save_async()
            return design

    return store.get_canva_design(design_id)


async def export_design(request: CanvaExportRequest) -> dict[str, Any] | None:
    """Export a Canva design to PNG/JPG/PDF."""
    if not CANVA_MOCK and store.is_canva_connected():
        # Start export job
        body: dict[str, Any] = {
            "design_id": request.design_id,
            "format": {"type": request.format},
        }
        if request.format in ("png", "jpg"):
            body["format"]["quality"] = request.quality

        data = await _api_request("POST", "/exports", json_data=body)
        if data and data.get("job"):
            job = data["job"]
            job_id = job.get("id")

            # Poll for completion (up to 30s)
            for _ in range(15):
                await asyncio.sleep(2)
                status = await _api_request("GET", f"/exports/{job_id}")
                if status and status.get("job", {}).get("status") == "success":
                    urls = status["job"].get("urls", [])
                    export_url = urls[0] if urls else ""
                    # Update the stored design with export URL
                    design = store.get_canva_design(request.design_id)
                    if design and export_url:
                        design.export_url = export_url
                        design.format = request.format
                        await store.save_async()
                    return {
                        "ok": True,
                        "export_url": export_url,
                        "format": request.format,
                        "urls": urls,
                    }
                elif status and status.get("job", {}).get("status") == "failed":
                    return {"ok": False, "detail": "Export failed"}

            return {"ok": False, "detail": "Export timed out"}

    # Mock fallback
    design = store.get_canva_design(request.design_id)
    if not design:
        return None
    export_url = f"https://via.placeholder.com/{design.width}x{design.height}.{request.format}"
    design.export_url = export_url
    design.format = request.format
    await store.save_async()
    return {
        "ok": True,
        "export_url": export_url,
        "format": request.format,
        "urls": [export_url],
    }


async def delete_design(design_id: str) -> bool:
    """Delete a design from the local store (Canva API doesn't support delete)."""
    deleted = store.delete_canva_design(design_id)
    if deleted:
        await store.save_async()
    return deleted


def import_design_to_post(design_id: str, post_id: str) -> bool:
    """Attach a Canva design to a post."""
    design = store.get_canva_design(design_id)
    post = store.get_post(post_id)
    if not design or not post:
        return False
    post.canva_design_id = design_id
    store.save()
    return True


def generate_mock_designs(count: int = 5) -> list[CanvaDesign]:
    """Generate sample Canva designs for demo."""
    designs = []
    titles = [
        "Промо баннер", "Instagram сторис", "Обложка поста",
        "LinkedIn баннер", "Карточка товара", "Акция выходного дня",
        "Новогодний баннер", "Презентация продукта",
    ]
    for i in range(min(count, len(titles))):
        preset = CANVA_PRESETS[i % len(CANVA_PRESETS)]
        design = CanvaDesign(
            id=uuid.uuid4().hex[:12],
            title=titles[i],
            thumbnail_url=f"https://via.placeholder.com/{preset.width}x{preset.height}",
            edit_url=f"https://www.canva.com/design/mock-{i}/edit",
            export_url=f"https://via.placeholder.com/{preset.width}x{preset.height}.png",
            width=preset.width,
            height=preset.height,
        )
        store.add_canva_design(design)
        designs.append(design)
    store.save()
    return designs
