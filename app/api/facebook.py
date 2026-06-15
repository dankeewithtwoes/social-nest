"""Facebook Graph API — OAuth, pages, publishing posts & stories."""
from __future__ import annotations

import contextlib
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.config import FACEBOOK_APP_ID, FACEBOOK_APP_SECRET
from app.models.enums import FBPostType, Platform
from app.services import facebook_service
from app.store import store

router = APIRouter(prefix="/facebook", tags=["Facebook"])


# ── OAuth ────────────────────────────────────────────────────


@router.get("/auth")
async def fb_auth() -> Any:
    """Return Facebook OAuth dialog URL."""
    if not FACEBOOK_APP_ID:
        raise HTTPException(400, "FACEBOOK_APP_ID не указан в .env")
    return {"url": facebook_service.get_oauth_url()}


class FbCodeRequest(BaseModel):
    code: str


@router.post("/exchange-code")
async def fb_exchange_code(req: FbCodeRequest) -> Any:
    """Exchange authorization code for access token, then get long-lived token."""
    if not FACEBOOK_APP_ID or not FACEBOOK_APP_SECRET:
        raise HTTPException(400, "FACEBOOK_APP_ID и FACEBOOK_APP_SECRET должны быть указаны в .env")

    code = req.code.strip()
    if not code:
        raise HTTPException(400, "Код авторизации пустой")

    # Get short-lived token
    token_data = await facebook_service.exchange_code(code)
    if "error" in token_data:
        raise HTTPException(400, f"Ошибка обмена кода: {token_data['error']}")

    short_token = token_data["access_token"]

    # Exchange for long-lived token
    ll_data = await facebook_service.get_long_lived_token(short_token)
    if "error" in ll_data:
        raise HTTPException(400, f"Ошибка получения долгосрочного токена: {ll_data['error']}")

    user_token = ll_data["access_token"]

    # Get user info
    user_info = await facebook_service.get_user_info(user_token)
    if "error" in user_info:
        raise HTTPException(400, f"Ошибка получения данных пользователя: {user_info['error']}")

    username = user_info.get("name", f"id{user_info.get('id', '')}")
    avatar = None
    pic = user_info.get("picture", {})
    if isinstance(pic, dict):
        avatar = pic.get("data", {}).get("url")

    # Get pages and save their tokens
    pages = await facebook_service.get_pages(user_token)

    store.set_fb_credentials(user_token, username, avatar, pages)
    await store.save_async()
    return {
        "ok": True,
        "username": username,
        "pages": [
            {"id": p["id"], "name": p["name"], "fan_count": p.get("fan_count", 0)}
            for p in pages
        ],
    }


class FbSetTokenRequest(BaseModel):
    token: str


@router.post("/set-token")
async def fb_set_token(req: FbSetTokenRequest) -> Any:
    """Manually set a Facebook user access token (for debugging / long-lived tokens)."""
    token = req.token.strip()
    if not token:
        raise HTTPException(400, "Токен пустой")

    user_info = await facebook_service.get_user_info(token)
    if "error" in user_info:
        raise HTTPException(400, f"Токен недействителен: {user_info['error']}")

    username = user_info.get("name", f"id{user_info.get('id', '')}")
    avatar = None
    pic = user_info.get("picture", {})
    if isinstance(pic, dict):
        avatar = pic.get("data", {}).get("url")

    pages = await facebook_service.get_pages(token)
    store.set_fb_credentials(token, username, avatar, pages)
    await store.save_async()
    return {
        "ok": True,
        "username": username,
        "pages": [
            {"id": p["id"], "name": p["name"], "fan_count": p.get("fan_count", 0)}
            for p in pages
        ],
    }


# ── Status & Disconnect ─────────────────────────────────────


@router.get("/status")
async def fb_status() -> Any:
    """Check Facebook connection status."""
    acc = store.get_account(Platform.FACEBOOK)
    token = store.fb_user_token
    result = {
        "connected": acc.connected,
        "username": acc.username,
        "avatar": acc.avatar_url,
        "has_token": bool(token),
        "token_valid": False,
        "pages": store.fb_pages,
    }
    if token:
        with contextlib.suppress(Exception):
            info = await facebook_service.get_user_info(token)
            result["token_valid"] = "error" not in info
    return result


@router.post("/disconnect")
async def fb_disconnect() -> Any:
    """Disconnect Facebook account and clear stored data."""
    store.clear_fb_credentials()
    await store.save_async()
    return {"ok": True, "message": "Facebook отключён"}


# ── Pages ────────────────────────────────────────────────────


@router.get("/pages")
async def fb_list_pages() -> Any:
    """Return list of Facebook pages the user manages."""
    if not store.fb_user_token:
        raise HTTPException(401, "Facebook аккаунт не подключён")
    # Refresh pages from API
    pages = await facebook_service.get_pages(store.fb_user_token)
    if pages:
        store.fb_pages = [
            {
                "id": p["id"],
                "name": p["name"],
                "access_token": p["access_token"],
                "fan_count": p.get("fan_count", 0),
            }
            for p in pages
        ]
        await store.save_async()
    return [
        {"id": p["id"], "name": p["name"], "fan_count": p.get("fan_count", 0)}
        for p in store.fb_pages
    ]


# ── Publishing ───────────────────────────────────────────────


class FbPublishRequest(BaseModel):
    post_id: str
    page_id: str
    post_type: FBPostType = FBPostType.PAGE_POST
    photo_url: str | None = None


@router.post("/publish")
async def fb_publish(req: FbPublishRequest) -> Any:
    """Publish a post or story to a Facebook page."""
    if not store.fb_user_token:
        raise HTTPException(401, "Facebook не подключён")

    post = store.get_post(req.post_id)
    if not post:
        raise HTTPException(404, "Пост не найден")

    # Find page token
    page_token = None
    for p in store.fb_pages:
        if p["id"] == req.page_id:
            page_token = p.get("access_token")
            break

    if not page_token:
        raise HTTPException(400, f"Страница {req.page_id} не найдена. Переподключите Facebook.")

    if req.post_type == FBPostType.PAGE_POST:
        if req.photo_url:
            result = await facebook_service.publish_photo_post(
                page_token, req.page_id, req.photo_url, caption=post.content,
            )
        else:
            result = await facebook_service.publish_post(
                page_token, req.page_id, post.content,
            )
    elif req.post_type == FBPostType.PAGE_STORY:
        if not req.photo_url:
            raise HTTPException(400, "Для истории нужна ссылка на фото (photo_url)")
        result = await facebook_service.publish_story(
            page_token, req.page_id, req.photo_url,
        )
    else:
        raise HTTPException(400, f"Неизвестный тип публикации: {req.post_type}")

    if "error" in result:
        raise HTTPException(400, f"Facebook API error: {result['error']}")

    # Save FB settings to post
    post.fb_post_type = req.post_type
    post.fb_page_id = req.page_id
    if req.photo_url:
        post.fb_photo_url = req.photo_url
    await store.save_async()

    return {"ok": True, "fb_response": result}
