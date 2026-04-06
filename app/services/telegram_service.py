"""Telegram Bot API integration service."""
from __future__ import annotations

from typing import Optional

import httpx

TG_API = "https://api.telegram.org/bot{token}"


async def get_me(bot_token: str) -> dict:
    """Verify bot token and get bot info."""
    url = f"{TG_API.format(token=bot_token)}/getMe"
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(url)
    data = r.json()
    if not data.get("ok"):
        return {"error": data.get("description", "Unknown error")}
    return data["result"]


async def get_chat(bot_token: str, chat_id: str) -> dict:
    """Get chat/channel info. chat_id can be @username or numeric ID."""
    url = f"{TG_API.format(token=bot_token)}/getChat"
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(url, params={"chat_id": chat_id})
    data = r.json()
    if not data.get("ok"):
        return {"error": data.get("description", "Unknown error")}
    return data["result"]


async def get_chat_member_count(bot_token: str, chat_id: str) -> int:
    """Get number of members in a chat/channel."""
    url = f"{TG_API.format(token=bot_token)}/getChatMemberCount"
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(url, params={"chat_id": chat_id})
    data = r.json()
    if not data.get("ok"):
        return 0
    return data["result"]


async def send_message(
    bot_token: str,
    chat_id: str,
    text: str,
    parse_mode: str = "HTML",
    disable_web_page_preview: bool = False,
) -> dict:
    """Send text message to a chat/channel."""
    url = f"{TG_API.format(token=bot_token)}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": parse_mode,
        "disable_web_page_preview": disable_web_page_preview,
    }
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(url, json=payload)
    data = r.json()
    if not data.get("ok"):
        return {"error": data.get("description", "Unknown error")}
    return data["result"]


async def send_photo(
    bot_token: str,
    chat_id: str,
    photo_url: str,
    caption: Optional[str] = None,
    parse_mode: str = "HTML",
) -> dict:
    """Send photo to a chat/channel by URL."""
    url = f"{TG_API.format(token=bot_token)}/sendPhoto"
    payload: dict = {
        "chat_id": chat_id,
        "photo": photo_url,
        "parse_mode": parse_mode,
    }
    if caption:
        payload["caption"] = caption[:1024]  # TG caption limit
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.post(url, json=payload)
    data = r.json()
    if not data.get("ok"):
        return {"error": data.get("description", "Unknown error")}
    return data["result"]
