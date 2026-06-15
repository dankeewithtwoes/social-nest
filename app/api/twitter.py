"""X (Twitter) OAuth 2.0 PKCE flow and publishing API."""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.config import TWITTER_CLIENT_ID
from app.models.enums import Platform
from app.services import twitter_service
from app.store import store

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/twitter", tags=["Twitter / X"])


# ── OAuth 2.0 PKCE ──────────────────────────────────────────

@router.get("/auth")
async def twitter_auth() -> Any:
    """Return X OAuth 2.0 authorization URL with PKCE."""
    if not TWITTER_CLIENT_ID:
        raise HTTPException(400, "TWITTER_CLIENT_ID не указан в .env файле")
    url, state = twitter_service.get_oauth_url()
    return {"url": url, "state": state}


class XCodeExchangeRequest(BaseModel):
    code: str
    state: str


@router.post("/exchange-code")
async def exchange_code(req: XCodeExchangeRequest) -> Any:
    """Exchange X authorization code for access token (PKCE flow)."""
    code_verifier = twitter_service.get_code_verifier(req.state)
    if not code_verifier:
        raise HTTPException(400, "Неверный или истёкший state. Попробуйте авторизоваться заново.")

    token_data = await twitter_service.exchange_code(
        code=req.code,
        code_verifier=code_verifier,
    )

    if "error" in token_data:
        err_desc = token_data.get("error_description", token_data.get("error", "unknown"))
        logger.error("X token exchange error: %s", token_data)
        raise HTTPException(400, f"Ошибка получения токена: {err_desc}")

    access_token = token_data.get("access_token")
    refresh_tok = token_data.get("refresh_token", "")
    if not access_token:
        raise HTTPException(400, "Токен не получен от X")

    # Get user info
    username = ""
    avatar = None
    try:
        user_info = await twitter_service.get_me(access_token)
        if "error" not in user_info:
            username = f"@{user_info.get('username', '')}"
            avatar = user_info.get("profile_image_url")
    except Exception:  # noqa: S110
        pass

    store.set_twitter_credentials(access_token, refresh_tok, username, avatar)
    return {"ok": True, "username": username}


class XTokenRequest(BaseModel):
    token: str


@router.post("/set-token")
async def set_token(req: XTokenRequest) -> Any:
    """Save a manually provided X Bearer token."""
    token = req.token.strip()
    if not token:
        raise HTTPException(400, "Токен пустой")

    user_info = await twitter_service.get_me(token)
    if "error" in user_info:
        raise HTTPException(400, f"Токен недействителен: {user_info['error']}")

    username = f"@{user_info.get('username', '')}"
    avatar = user_info.get("profile_image_url")

    store.set_twitter_credentials(token, "", username, avatar)
    return {"ok": True, "username": username}


# ── Status & Disconnect ─────────────────────────────────────

@router.get("/status")
async def twitter_status() -> Any:
    """Check X connection status and token validity."""
    acc = store.get_account(Platform.TWITTER)
    token = store.twitter_access_token
    result = {
        "connected": acc.connected,
        "username": acc.username,
        "avatar": acc.avatar_url,
        "has_token": bool(token),
        "token_valid": False,
    }
    if token:
        try:
            info = await twitter_service.get_me(token)
            result["token_valid"] = "error" not in info and bool(info.get("id"))
        except Exception:  # noqa: S110
            pass
    return result


@router.post("/disconnect")
async def twitter_disconnect() -> Any:
    """Disconnect X account and revoke tokens."""
    token = store.twitter_access_token
    if token:
        try:
            await twitter_service.revoke_token(token)
        except Exception:  # noqa: S110
            pass
    store.clear_twitter_credentials()
    return {"ok": True, "message": "X (Twitter) отключён"}


@router.post("/refresh")
async def twitter_refresh() -> Any:
    """Refresh X access token using refresh token."""
    refresh_tok = store.twitter_refresh_token
    if not refresh_tok:
        raise HTTPException(400, "Нет refresh token для обновления")

    token_data = await twitter_service.refresh_token(refresh_tok)
    if "error" in token_data:
        raise HTTPException(400, f"Ошибка обновления токена: {token_data.get('error_description', token_data['error'])}")

    store.twitter_access_token = token_data["access_token"]
    store.twitter_refresh_token = token_data.get("refresh_token", refresh_tok)
    await store.save_async()
    return {"ok": True, "message": "Токен обновлён"}


# ── Publishing ────────────────────────────────────────────────

class XPublishRequest(BaseModel):
    post_id: str


@router.post("/publish")
async def twitter_publish(req: XPublishRequest) -> Any:
    """Publish a post as a tweet on X."""
    token = store.twitter_access_token
    if not token:
        raise HTTPException(401, "X не подключён. Авторизуйтесь через OAuth.")

    post = store.get_post(req.post_id)
    if not post:
        raise HTTPException(404, "Пост не найден")

    # Truncate to 280 chars (X limit)
    text = post.content[:280]

    result = await twitter_service.post_tweet(token, text)

    if "error" in result:
        # Try refreshing token once
        if store.twitter_refresh_token:
            refreshed = await twitter_service.refresh_token(store.twitter_refresh_token)
            if "access_token" in refreshed:
                store.twitter_access_token = refreshed["access_token"]
                store.twitter_refresh_token = refreshed.get("refresh_token", store.twitter_refresh_token)
                await store.save_async()
                result = await twitter_service.post_tweet(refreshed["access_token"], text)

    if "error" in result:
        raise HTTPException(400, f"X API error: {result['error']}")

    tweet_id = result.get("id", "")
    return {"ok": True, "tweet_id": tweet_id, "x_response": result}
