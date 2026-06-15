"""MAX Messenger — connect bot, manage channels, publish."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.models.enums import Platform
from app.services import max_service
from app.store import store

router = APIRouter(prefix="/max", tags=["MAX"])


# ── Connect bot ──────────────────────────────────────────────


class MaxSetTokenRequest(BaseModel):
    token: str


@router.post("/set-token")
async def max_set_token(req: MaxSetTokenRequest) -> Any:
    """Save MAX bot token and verify it."""
    token = req.token.strip()
    if not token:
        raise HTTPException(400, "Токен пустой")

    bot_info = await max_service.get_me(token)
    if "error" in bot_info:
        raise HTTPException(400, f"Невалидный токен: {bot_info['error']}")

    username = bot_info.get("username", bot_info.get("name", "bot"))
    store.set_max_credentials(token, username)
    return {"ok": True, "username": username, "bot_name": bot_info.get("name", "")}


# ── Status & Disconnect ─────────────────────────────────────


@router.get("/status")
async def max_status() -> Any:
    """Check MAX bot connection status."""
    acc = store.get_account(Platform.MAX)
    token = store.max_bot_token
    return {
        "connected": acc.connected,
        "username": acc.username,
        "has_token": bool(token),
        "channels": store.max_channels,
    }


@router.post("/disconnect")
async def max_disconnect() -> Any:
    """Disconnect MAX bot and clear data."""
    store.clear_max_credentials()
    return {"ok": True, "message": "MAX отключён"}


# ── Channels ─────────────────────────────────────────────────


class MaxAddChannelRequest(BaseModel):
    channel_id: str


@router.post("/add-channel")
async def max_add_channel(req: MaxAddChannelRequest) -> Any:
    """Add a channel/chat where the bot has access."""
    token = store.max_bot_token
    if not token:
        raise HTTPException(401, "MAX бот не подключён")

    channel_id = req.channel_id.strip()
    if not channel_id:
        raise HTTPException(400, "Укажите ID канала")

    info = await max_service.get_channel_info(token, channel_id)
    if "error" in info:
        raise HTTPException(400, f"Не удалось получить информацию о канале: {info['error']}")

    channel = {
        "id": info.get("id", channel_id),
        "title": info.get("title", channel_id),
        "type": info.get("type", "channel"),
    }
    store.add_max_channel(channel)
    return {"ok": True, "channel": channel}


@router.delete("/channel/{channel_id}")
async def max_remove_channel(channel_id: str) -> Any:
    """Remove a saved channel."""
    store.remove_max_channel(channel_id)
    return {"ok": True}


@router.get("/channels")
async def max_list_channels() -> Any:
    """Return list of saved MAX channels."""
    return store.max_channels


# ── Publishing ───────────────────────────────────────────────


class MaxPublishRequest(BaseModel):
    post_id: str
    channel_id: str
    photo_url: str | None = None


@router.post("/publish")
async def max_publish(req: MaxPublishRequest) -> Any:
    """Publish a post to a MAX channel/chat."""
    token = store.max_bot_token
    if not token:
        raise HTTPException(401, "MAX бот не подключён")

    post = store.get_post(req.post_id)
    if not post:
        raise HTTPException(404, "Пост не найден")

    if req.photo_url:
        result = await max_service.send_photo(
            token, chat_id=req.channel_id, photo_url=req.photo_url, caption=post.content,
        )
    else:
        result = await max_service.send_message(
            token, chat_id=req.channel_id, text=post.content,
        )

    if "error" in result:
        raise HTTPException(400, f"MAX API error: {result['error']}")

    post.max_channel_id = req.channel_id
    if req.photo_url:
        post.max_photo_url = req.photo_url
    await store.save_async()

    return {"ok": True, "max_response": result}
