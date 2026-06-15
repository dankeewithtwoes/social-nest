"""LinkedIn OAuth 2.0 flow, organizations, and publishing API."""
from __future__ import annotations

import contextlib
import logging
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.config import LINKEDIN_CLIENT_ID, LINKEDIN_CLIENT_SECRET
from app.models.enums import LIPostType, Platform
from app.services import linkedin_service
from app.store import store

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/linkedin", tags=["LinkedIn"])


# ── OAuth ────────────────────────────────────────────────────


@router.get("/auth")
async def li_auth() -> Any:
    """Return LinkedIn OAuth 2.0 authorization URL."""
    if not LINKEDIN_CLIENT_ID:
        raise HTTPException(400, "LINKEDIN_CLIENT_ID не указан в .env")
    url = linkedin_service.get_oauth_url()
    return {"url": url}


class LiCodeRequest(BaseModel):
    code: str


@router.post("/exchange-code")
async def li_exchange_code(req: LiCodeRequest) -> Any:
    """Exchange authorization code for access token."""
    if not LINKEDIN_CLIENT_ID or not LINKEDIN_CLIENT_SECRET:
        raise HTTPException(400, "LINKEDIN_CLIENT_ID и LINKEDIN_CLIENT_SECRET должны быть указаны в .env")

    code = req.code.strip()
    if not code:
        raise HTTPException(400, "Код авторизации пустой")

    token_data = await linkedin_service.exchange_code(code)
    if "error" in token_data:
        raise HTTPException(400, f"Ошибка обмена кода: {token_data['error']}")

    access_token = token_data["access_token"]

    # Get user info
    user_info = await linkedin_service.get_user_info(access_token)
    if "error" in user_info:
        raise HTTPException(400, f"Ошибка получения профиля: {user_info['error']}")

    li_person_id = user_info.get("sub", "")
    username = user_info.get("name", f"id{li_person_id}")
    avatar = user_info.get("picture")

    # Get organizations
    orgs = await linkedin_service.get_organizations(access_token)

    store.set_li_credentials(access_token, li_person_id, username, avatar, orgs)
    await store.save_async()
    return {
        "ok": True,
        "username": username,
        "organizations": [{"id": o["id"], "name": o["name"]} for o in orgs],
    }


class LiSetTokenRequest(BaseModel):
    token: str


@router.post("/set-token")
async def li_set_token(req: LiSetTokenRequest) -> Any:
    """Manually set a LinkedIn access token."""
    token = req.token.strip()
    if not token:
        raise HTTPException(400, "Токен пустой")

    user_info = await linkedin_service.get_user_info(token)
    if "error" in user_info:
        raise HTTPException(400, f"Токен недействителен: {user_info['error']}")

    li_person_id = user_info.get("sub", "")
    username = user_info.get("name", f"id{li_person_id}")
    avatar = user_info.get("picture")

    orgs = await linkedin_service.get_organizations(token)

    store.set_li_credentials(token, li_person_id, username, avatar, orgs)
    await store.save_async()
    return {
        "ok": True,
        "username": username,
        "organizations": [{"id": o["id"], "name": o["name"]} for o in orgs],
    }


# ── Status & Disconnect ─────────────────────────────────────


@router.get("/status")
async def li_status() -> Any:
    """Check LinkedIn connection status."""
    acc = store.get_account(Platform.LINKEDIN)
    token = store.li_access_token
    result = {
        "connected": acc.connected,
        "username": acc.username,
        "avatar": acc.avatar_url,
        "has_token": bool(token),
        "token_valid": False,
        "person_id": store.li_person_id,
        "organizations": store.li_organizations,
    }
    if token:
        with contextlib.suppress(Exception):
            info = await linkedin_service.get_user_info(token)
            result["token_valid"] = "error" not in info
    return result


@router.post("/disconnect")
async def li_disconnect() -> Any:
    """Disconnect LinkedIn account and clear stored data."""
    store.clear_li_credentials()
    await store.save_async()
    return {"ok": True, "message": "LinkedIn отключён"}


# ── Organizations ────────────────────────────────────────────


@router.get("/organizations")
async def li_list_organizations() -> Any:
    """Return list of LinkedIn organizations the user manages."""
    if not store.li_access_token:
        raise HTTPException(401, "LinkedIn аккаунт не подключён")
    orgs = await linkedin_service.get_organizations(store.li_access_token)
    if orgs:
        store.li_organizations = [
            {"id": o["id"], "name": o["name"], "logo": o.get("logo")}
            for o in orgs
        ]
        await store.save_async()
    return [{"id": o["id"], "name": o["name"]} for o in store.li_organizations]


# ── Publishing ───────────────────────────────────────────────


class LiPublishRequest(BaseModel):
    post_id: str
    post_type: LIPostType = LIPostType.TEXT
    organization_id: str | None = None
    image_url: str | None = None
    article_url: str | None = None
    article_title: str | None = None


@router.post("/publish")
async def li_publish(req: LiPublishRequest) -> Any:
    """Publish a post to LinkedIn (personal or organization page)."""
    if not store.li_access_token:
        raise HTTPException(401, "LinkedIn не подключён")

    post = store.get_post(req.post_id)
    if not post:
        raise HTTPException(404, "Пост не найден")

    # Determine author URN
    if req.organization_id:
        author_urn = f"urn:li:organization:{req.organization_id}"
    else:
        if not store.li_person_id:
            raise HTTPException(400, "LinkedIn person ID не найден. Переподключите аккаунт.")
        author_urn = f"urn:li:person:{store.li_person_id}"

    token = store.li_access_token

    if req.post_type == LIPostType.TEXT:
        result = await linkedin_service.publish_text_post(token, author_urn, post.content)

    elif req.post_type == LIPostType.ARTICLE:
        if not req.article_url:
            raise HTTPException(400, "Для поста со статьёй нужна ссылка (article_url)")
        result = await linkedin_service.publish_article_post(
            token, author_urn, post.content,
            article_url=req.article_url,
            article_title=req.article_title or "",
        )

    elif req.post_type == LIPostType.IMAGE:
        if not req.image_url:
            raise HTTPException(400, "Для поста с изображением нужна ссылка на фото (image_url)")
        result = await linkedin_service.publish_image_post(
            token, author_urn, post.content,
            image_url=req.image_url,
        )

    else:
        raise HTTPException(400, f"Неизвестный тип публикации: {req.post_type}")

    if "error" in result:
        raise HTTPException(400, f"LinkedIn API error: {result['error']}")

    # Save LI settings to post
    post.li_post_type = req.post_type
    post.li_organization_id = req.organization_id
    if req.image_url:
        post.li_image_url = req.image_url
    if req.article_url:
        post.li_article_url = req.article_url
        post.li_article_title = req.article_title
    await store.save_async()

    return {"ok": True, "li_response": result}
