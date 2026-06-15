"""Telegram Bot API integration service."""
from __future__ import annotations

from typing import Any

from app.services.http_client import get_http_client

TG_API = "https://api.telegram.org/bot{token}"


async def get_me(bot_token: str) -> dict[str, Any]:
    """Verify bot token and get bot info."""
    url = f"{TG_API.format(token=bot_token)}/getMe"
    client = get_http_client()
    r = await client.get(url, timeout=10)
    data = r.json()
    if not data.get("ok"):
        return {"error": data.get("description", "Unknown error")}
    return data["result"]


async def get_chat(bot_token: str, chat_id: str) -> dict[str, Any]:
    """Get chat/channel info. chat_id can be @username or numeric ID."""
    url = f"{TG_API.format(token=bot_token)}/getChat"
    client = get_http_client()
    r = await client.get(url, params={"chat_id": chat_id}, timeout=10)
    data = r.json()
    if not data.get("ok"):
        return {"error": data.get("description", "Unknown error")}
    return data["result"]


async def get_chat_member_count(bot_token: str, chat_id: str) -> int:
    """Get number of members in a chat/channel."""
    url = f"{TG_API.format(token=bot_token)}/getChatMemberCount"
    client = get_http_client()
    r = await client.get(url, params={"chat_id": chat_id}, timeout=10)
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
) -> dict[str, Any]:
    """Send text message to a chat/channel."""
    url = f"{TG_API.format(token=bot_token)}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": parse_mode,
        "disable_web_page_preview": disable_web_page_preview,
    }
    client = get_http_client()
    r = await client.post(url, json=payload, timeout=15)
    data = r.json()
    if not data.get("ok"):
        return {"error": data.get("description", "Unknown error")}
    return data["result"]


async def send_photo(
    bot_token: str,
    chat_id: str,
    photo_url: str,
    caption: str | None = None,
    parse_mode: str = "HTML",
) -> dict[str, Any]:
    """Send photo to a chat/channel by URL."""
    url = f"{TG_API.format(token=bot_token)}/sendPhoto"
    payload: dict[str, Any] = {
        "chat_id": chat_id,
        "photo": photo_url,
        "parse_mode": parse_mode,
    }
    if caption:
        payload["caption"] = caption[:1024]  # TG caption limit
    client = get_http_client()
    r = await client.post(url, json=payload, timeout=30)
    data = r.json()
    if not data.get("ok"):
        return {"error": data.get("description", "Unknown error")}
    return data["result"]
