"""Telegram Bot API — connect bot, manage channels, publish."""
from __future__ import annotations

import contextlib
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.config import TELEGRAM_BOT_TOKEN
from app.models.enums import Platform
from app.services import telegram_service
from app.store import store

router = APIRouter(prefix="/telegram", tags=["Telegram"])


# ── Connect bot ──────────────────────────────────────────────


class TgSetTokenRequest(BaseModel):
    token: str


@router.post("/set-token")
async def tg_set_token(req: TgSetTokenRequest) -> Any:
    """Save Telegram bot token and verify it."""
    token = req.token.strip()
    if not token:
        raise HTTPException(400, "Токен пустой")

    bot_info = await telegram_service.get_me(token)
    if "error" in bot_info:
        raise HTTPException(400, f"Невалидный токен: {bot_info['error']}")

    username = bot_info.get("username", "bot")
    store.set_tg_credentials(token, username)
    await store.save_async()
    return {"ok": True, "username": f"@{username}", "bot_name": bot_info.get("first_name", "")}


@router.post("/connect-env")
async def tg_connect_from_env() -> Any:
    """Connect using TELEGRAM_BOT_TOKEN from .env."""
    if not TELEGRAM_BOT_TOKEN:
        raise HTTPException(400, "TELEGRAM_BOT_TOKEN не указан в .env")

    bot_info = await telegram_service.get_me(TELEGRAM_BOT_TOKEN.get_secret_value() if TELEGRAM_BOT_TOKEN else "")
    if "error" in bot_info:
        raise HTTPException(400, f"Токен из .env невалиден: {bot_info['error']}")

    username = bot_info.get("username", "bot")
    store.set_tg_credentials(TELEGRAM_BOT_TOKEN.get_secret_value() if TELEGRAM_BOT_TOKEN else "", username)
    await store.save_async()
    return {"ok": True, "username": f"@{username}"}


# ── Status & Disconnect ─────────────────────────────────────


@router.get("/status")
async def tg_status() -> Any:
    """Check Telegram bot connection status."""
    acc = store.get_account(Platform.TELEGRAM)
    token = store.tg_bot_token or (TELEGRAM_BOT_TOKEN.get_secret_value() if TELEGRAM_BOT_TOKEN else None)
    result = {
        "connected": acc.connected,
        "username": acc.username,
        "has_token": bool(token),
        "token_valid": False,
        "channels": store.tg_channels,
    }
    if token:
        with contextlib.suppress(Exception):
            info = await telegram_service.get_me(token)
            result["token_valid"] = "error" not in info
    return result


@router.post("/disconnect")
async def tg_disconnect() -> Any:
    """Disconnect Telegram bot and clear data."""
    store.clear_tg_credentials()
    await store.save_async()
    return {"ok": True, "message": "Telegram отключён"}


# ── Channels / Groups ───────────────────────────────────────


class TgAddChannelRequest(BaseModel):
    chat_id: str  # @username or numeric chat ID


@router.post("/add-channel")
async def tg_add_channel(req: TgAddChannelRequest) -> Any:
    """Add a channel/group where the bot is admin. Verifies access."""
    token = store.tg_bot_token or (TELEGRAM_BOT_TOKEN.get_secret_value() if TELEGRAM_BOT_TOKEN else None)
    if not token:
        raise HTTPException(401, "Telegram бот не подключён")

    chat_id = req.chat_id.strip()
    if not chat_id:
        raise HTTPException(400, "Укажите ID канала или @username")

    chat_info = await telegram_service.get_chat(token, chat_id)
    if "error" in chat_info:
        raise HTTPException(400, f"Не удалось получить информацию о чате: {chat_info['error']}")

    members = await telegram_service.get_chat_member_count(token, chat_id)

    channel = {
        "id": chat_info["id"],
        "title": chat_info.get("title", chat_id),
        "username": chat_info.get("username", ""),
        "type": chat_info.get("type", "channel"),
        "members": members,
    }
    store.add_tg_channel(channel)
    await store.save_async()
    return {"ok": True, "channel": channel}


@router.delete("/channel/{chat_id}")
async def tg_remove_channel(chat_id: str) -> Any:
    """Remove a saved channel/group."""
    store.remove_tg_channel(chat_id)
    await store.save_async()
    return {"ok": True}


@router.get("/channels")
async def tg_list_channels() -> Any:
    """Return list of saved Telegram channels/groups."""
    return store.tg_channels


# ── Publishing ───────────────────────────────────────────────


class TgPublishRequest(BaseModel):
    post_id: str
    chat_id: str  # target channel/group ID
    photo_url: str | None = None  # optional photo


@router.post("/publish")
async def tg_publish(req: TgPublishRequest) -> Any:
    """Publish a post to a Telegram channel/group."""
    token = store.tg_bot_token or (TELEGRAM_BOT_TOKEN.get_secret_value() if TELEGRAM_BOT_TOKEN else None)
    if not token:
        raise HTTPException(401, "Telegram бот не подключён")

    post = store.get_post(req.post_id)
    if not post:
        raise HTTPException(404, "Пост не найден")

    if req.photo_url:
        result = await telegram_service.send_photo(
            token,
            chat_id=req.chat_id,
            photo_url=req.photo_url,
            caption=post.content,
        )
    else:
        result = await telegram_service.send_message(
            token,
            chat_id=req.chat_id,
            text=post.content,
        )

    if "error" in result:
        raise HTTPException(400, f"Telegram API error: {result['error']}")

    # Save TG settings to post
    post.tg_chat_id = req.chat_id
    if req.photo_url:
        post.tg_photo_url = req.photo_url
    await store.save_async()

    return {"ok": True, "tg_response": result}
