"""VK OAuth flow (VK ID OAuth 2.1) and publishing API."""
from __future__ import annotations

import contextlib
import logging
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.config import VK_APP_ID, VK_SERVICE_KEY
from app.models.enums import Platform, VKPostType
from app.services import vk_service
from app.store import store
from app.utils.vk_utils import extract_vk_token

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/vk", tags=["VK"])


# ── OAuth (VK ID 2.1 with PKCE) ──────────────────────────────

@router.get("/auth")
async def vk_auth() -> Any:
    """Return VK ID OAuth 2.1 authorization URL with PKCE."""
    if not VK_APP_ID:
        raise HTTPException(400, "VK_APP_ID не указан в .env файле")
    url, state = vk_service.get_oauth_url()
    return {"url": url, "state": state}


@router.get("/token-url")
async def get_token_url() -> Any:
    """Return VK ID OAuth URL (same as /auth)."""
    if not VK_APP_ID:
        raise HTTPException(400, "VK_APP_ID не указан в .env")
    url, state = vk_service.get_oauth_url()
    return {"url": url, "state": state}


class VkCodeExchangeRequest(BaseModel):
    code: str
    device_id: str
    state: str


@router.post("/exchange-code")
async def exchange_code(req: VkCodeExchangeRequest) -> Any:
    """Exchange VK ID authorization code for access token (PKCE flow)."""
    code_verifier = vk_service.get_code_verifier(req.state)
    if not code_verifier:
        raise HTTPException(400, "Неверный или истёкший state. Попробуйте авторизоваться заново.")

    token_data = await vk_service.exchange_code(
        code=req.code,
        device_id=req.device_id,
        code_verifier=code_verifier,
        state=req.state,
    )

    if "error" in token_data:
        err_desc = token_data.get("error_description", token_data.get("error", "unknown"))
        logger.error("VK ID token exchange error: %s", token_data)
        raise HTTPException(400, f"Ошибка получения токена: {err_desc}")

    access_token = token_data.get("access_token")
    if not access_token:
        raise HTTPException(400, "Токен не получен от VK ID")

    vk_user_id = int(token_data.get("user_id", 0))

    # Get user info via VK ID endpoint (works without VK API permissions)
    username = f"id{vk_user_id}"
    avatar = None
    with contextlib.suppress(Exception):
        vkid_info = await vk_service.get_vkid_user_info(access_token)
        user = vkid_info.get("user", {})
        if user:
            first = user.get("first_name", "")
            last = user.get("last_name", "")
            username = f"{first} {last}".strip() or username
            avatar = user.get("avatar", "")
    # Fallback to VK API if VK ID didn't return info
    if username == f"id{vk_user_id}":
        with contextlib.suppress(Exception):
            user_info = await vk_service.get_user_info(access_token)
            if "error" not in user_info and user_info.get("id"):
                first = user_info.get("first_name", "")
                last = user_info.get("last_name", "")
                username = f"{first} {last}".strip() or username
                avatar = user_info.get("photo_50") or avatar

    store.set_vk_credentials(access_token, vk_user_id, username, avatar)
    await store.save_async()
    return {"ok": True, "username": username}


class VkTokenRequest(BaseModel):
    token: str


@router.post("/set-token")
async def set_token(req: VkTokenRequest) -> Any:
    """Save user-provided VK access token (user or community token)."""
    token = extract_vk_token(req.token.strip())
    if not token:
        raise HTTPException(400, "Токен пустой")

    # Try as user token first
    user_info = await vk_service.get_user_info(token)
    if "error" not in user_info and user_info.get("id"):
        vk_user_id = user_info["id"]
        first = user_info.get("first_name", "")
        last = user_info.get("last_name", "")
        username = f"{first} {last}".strip() or f"id{vk_user_id}"
        avatar = user_info.get("photo_50")
        store.set_vk_credentials(token, vk_user_id, username, avatar)
        await store.save_async()
        return {"ok": True, "username": username}

    # Try as community token
    group_info = await vk_service.check_community_token(token)
    if "error" not in group_info and group_info.get("id"):
        group_id = group_info["id"]
        group_name = group_info.get("name", f"club{group_id}")
        avatar = group_info.get("photo_50") or group_info.get("photo_200")
        store.set_vk_credentials(token, -group_id, f"Сообщество: {group_name}", avatar)
        await store.save_async()
        return {"ok": True, "username": group_name}

    raise HTTPException(400, "Токен недействителен — не удалось определить пользователя или сообщество")


# ── Service key connect (без OAuth) ──────────────────────────

@router.post("/connect-service")
async def connect_with_service_key() -> Any:
    """Connect VK using the service key from .env (no OAuth needed)."""
    if not VK_SERVICE_KEY:
        raise HTTPException(400, "VK_SERVICE_KEY не указан в .env")
    store.set_vk_credentials(VK_SERVICE_KEY.get_secret_value() if VK_SERVICE_KEY else "", 0, "Сервисный аккаунт")
    await store.save_async()
    return {"ok": True, "message": "VK подключён через сервисный ключ"}


# ── Status & Disconnect ─────────────────────────────────────

@router.get("/status")
async def vk_status() -> Any:
    """Check VK connection status and token validity."""
    acc = store.get_account(Platform.VK)
    token = store.vk_token or (VK_SERVICE_KEY.get_secret_value() if VK_SERVICE_KEY else None)
    result = {
        "connected": acc.connected,
        "username": acc.username,
        "avatar": acc.avatar_url,
        "has_token": bool(token),
        "user_id": store.vk_user_id,
        "token_valid": False,
    }
    if token:
        with contextlib.suppress(Exception):
            info = await vk_service.get_user_info(token)
            result["token_valid"] = "error" not in info and bool(info.get("id"))
    return result


@router.post("/disconnect")
async def vk_disconnect() -> Any:
    """Disconnect VK account and clear stored token."""
    store.clear_vk_credentials()
    await store.save_async()
    return {"ok": True, "message": "VK отключён"}


# ── Communities ───────────────────────────────────────────────

@router.get("/communities")
async def get_communities() -> Any:
    """Return list of VK communities where user can post."""
    token = store.vk_token or (VK_SERVICE_KEY.get_secret_value() if VK_SERVICE_KEY else None)
    if not token:
        raise HTTPException(401, "VK аккаунт не подключён или токен не найден")
    communities = await vk_service.get_communities(token)
    return [
        {
            "id": g["id"],
            "name": g["name"],
            "photo": g.get("photo_50"),
            "members": g.get("members_count", 0),
        }
        for g in communities
    ]


# ── Publishing ────────────────────────────────────────────────

class VkPublishRequest(BaseModel):
    post_id: str
    post_type: VKPostType = VKPostType.WALL_OWN
    community_id: int | None = None
    photo_url: str | None = None
    video_link: str | None = None
    link_url: str | None = None


@router.post("/publish")
async def vk_publish(req: VkPublishRequest) -> Any:
    """Publish a post to VK with the specified type."""
    token = store.vk_token or (VK_SERVICE_KEY.get_secret_value() if VK_SERVICE_KEY else None)
    if not token:
        raise HTTPException(401, "VK не подключён. Нажмите 'Подключить через сервисный ключ'.")

    post = store.get_post(req.post_id)
    if not post:
        raise HTTPException(404, "Пост не найден")

    result: dict[str, Any] = {}

    if req.post_type == VKPostType.WALL_OWN:
        result = await vk_service.post_wall(token, post.content)

    elif req.post_type == VKPostType.WALL_COMMUNITY:
        if not req.community_id:
            raise HTTPException(400, "Укажите community_id для публикации в сообществе")
        result = await vk_service.post_wall(token, post.content, owner_id=-req.community_id)

    elif req.post_type == VKPostType.STORY:
        if not req.photo_url:
            raise HTTPException(400, "Для истории нужна ссылка на фото (photo_url)")
        result = await vk_service.post_story_from_url(
            token,
            photo_url=req.photo_url,
            group_id=req.community_id,
            link_url=req.link_url,
        )

    elif req.post_type == VKPostType.VIDEO:
        if not req.video_link:
            raise HTTPException(400, "Для видео нужна ссылка на видео (video_link)")
        result = await vk_service.post_video_link(
            token,
            name=post.content[:100],
            description=post.content,
            link=req.video_link,
            group_id=req.community_id,
        )

    if "error" in result:
        err = result["error"]
        msg = err.get("error_msg", str(err)) if isinstance(err, dict) else str(err)
        raise HTTPException(400, f"VK API error: {msg}")

    post.vk_post_type = req.post_type
    post.vk_community_id = req.community_id
    if req.photo_url:
        post.vk_photo_url = req.photo_url
    if req.video_link:
        post.vk_video_link = req.video_link
    await store.save_async()

    return {"ok": True, "vk_response": result.get("response", result)}
