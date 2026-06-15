"""YouTube — OAuth connect, publish videos/shorts, quota info."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.models.enums import Platform, YTPostType
from app.services import youtube_service
from app.store import store

router = APIRouter(prefix="/youtube", tags=["YouTube"])


# ── OAuth ────────────────────────────────────────────────────


@router.get("/oauth-url")
async def yt_oauth_url() -> Any:
    """Get Google OAuth 2.0 URL for YouTube authorization."""
    url = youtube_service.get_oauth_url()
    return {"url": url}


class YTCallbackRequest(BaseModel):
    code: str


@router.post("/callback")
async def yt_callback(req: YTCallbackRequest) -> Any:
    """Exchange authorization code for tokens and save credentials."""
    tokens = await youtube_service.exchange_code(req.code)
    if "error" in tokens:
        raise HTTPException(400, f"OAuth ошибка: {tokens.get('error_description', tokens['error'])}")

    access_token = tokens["access_token"]
    refresh_token = tokens.get("refresh_token", "")

    channel = await youtube_service.get_channel_info(access_token)
    if "error" in channel:
        raise HTTPException(400, f"Не удалось получить канал: {channel['error']}")

    store.set_yt_credentials(
        access_token=access_token,
        refresh_token=refresh_token,
        channel_id=channel["id"],
        channel_title=channel["title"],
        thumbnail=channel.get("thumbnail"),
    )
    return {"ok": True, "channel": channel}


# ── Status & Disconnect ─────────────────────────────────────


@router.get("/status")
async def yt_status() -> Any:
    """Check YouTube connection status and quota info."""
    acc = store.get_account(Platform.YOUTUBE)
    has_token = bool(store.yt_access_token)
    result: dict[str, Any] = {
        "connected": acc.connected,
        "username": acc.username,
        "channel_id": store.yt_channel_id,
        "has_token": has_token,
        "token_valid": False,
        "quota": None,
    }
    if has_token:
        channel = await youtube_service.get_channel_info(store.yt_access_token)
        if "error" not in channel:
            result["token_valid"] = True
        elif store.yt_refresh_token:
            # Auto-refresh token
            refreshed = await youtube_service.refresh_token(store.yt_refresh_token)
            if "access_token" in refreshed:
                store.yt_access_token = refreshed["access_token"]
                await store.save_async()
                result["token_valid"] = True
        result["quota"] = await youtube_service.get_quota_info(store.yt_access_token)
    return result


@router.post("/disconnect")
async def yt_disconnect() -> Any:
    """Disconnect YouTube and clear credentials."""
    if store.yt_access_token:
        await youtube_service.revoke_token(store.yt_access_token)
    store.clear_yt_credentials()
    return {"ok": True, "message": "YouTube отключён"}


@router.post("/refresh-token")
async def yt_refresh() -> Any:
    """Manually refresh YouTube access token."""
    if not store.yt_refresh_token:
        raise HTTPException(400, "Нет refresh token — переподключите YouTube")

    refreshed = await youtube_service.refresh_token(store.yt_refresh_token)
    if "error" in refreshed:
        raise HTTPException(400, f"Ошибка обновления: {refreshed.get('error_description', refreshed['error'])}")

    store.yt_access_token = refreshed["access_token"]
    await store.save_async()
    return {"ok": True, "message": "Токен обновлён"}


# ── Quota ────────────────────────────────────────────────────


@router.get("/quota")
async def yt_quota() -> Any:
    """Get YouTube API quota information."""
    return await youtube_service.get_quota_info(store.yt_access_token)


# ── Publishing ───────────────────────────────────────────────


class YTPublishRequest(BaseModel):
    post_id: str
    title: str | None = None
    description: str | None = None
    tags: str | None = None
    video_url: str | None = None
    post_type: YTPostType = YTPostType.VIDEO


@router.post("/publish")
async def yt_publish(req: YTPublishRequest) -> Any:
    """Publish a video/short to YouTube."""
    token = store.yt_access_token
    if not token:
        raise HTTPException(401, "YouTube не подключён")

    post = store.get_post(req.post_id)
    if not post:
        raise HTTPException(404, "Пост не найден")

    title = req.title or post.yt_title or post.content[:100]
    description = req.description or post.yt_description or post.content
    tags = (req.tags or post.yt_tags or "").split(",") if (req.tags or post.yt_tags) else []
    is_short = (req.post_type or post.yt_post_type) == YTPostType.SHORT

    result = await youtube_service.upload_video(
        token, title, description, tags=tags, is_short=is_short,
        video_url=req.video_url or post.yt_video_url,
    )

    # Auto-refresh if token expired
    if "error" in result and store.yt_refresh_token:
        refreshed = await youtube_service.refresh_token(store.yt_refresh_token)
        if "access_token" in refreshed:
            store.yt_access_token = refreshed["access_token"]
            await store.save_async()
            result = await youtube_service.upload_video(
                refreshed["access_token"], title, description,
                tags=tags, is_short=is_short,
                video_url=req.video_url or post.yt_video_url,
            )

    if "error" in result:
        raise HTTPException(400, f"YouTube API error: {result['error']}")

    post.yt_post_type = req.post_type
    if req.title:
        post.yt_title = req.title
    await store.save_async()

    return {"ok": True, "youtube_response": result}
