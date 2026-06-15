"""MAX Messenger API integration service.

MAX — российский мессенджер (ранее VK Teams / Mail.ru Agent).
API: https://max.im/botapi/
"""
from __future__ import annotations

from typing import Any

from app.services.http_client import get_http_client

MAX_API = "https://api.max.im/bot/v1"


async def get_me(bot_token: str) -> dict[str, Any]:
    """Verify bot token and get bot info."""
    url = f"{MAX_API}/me"
    client = get_http_client()
    r = await client.get(url, params={"token": bot_token}, timeout=10)
    data = r.json()
    if not data.get("ok"):
        return {"error": data.get("description", "Unknown error")}
    return data.get("result", data)


async def get_channel_info(bot_token: str, channel_id: str) -> dict[str, Any]:
    """Get channel/chat info by ID."""
    url = f"{MAX_API}/chats/{channel_id}"
    client = get_http_client()
    r = await client.get(url, params={"token": bot_token}, timeout=10)
    data = r.json()
    if not data.get("ok"):
        return {"error": data.get("description", "Unknown error")}
    return data.get("result", data)


async def get_channels(bot_token: str) -> list[dict[str, Any]]:
    """List channels/chats the bot has access to."""
    url = f"{MAX_API}/chats"
    client = get_http_client()
    r = await client.get(url, params={"token": bot_token}, timeout=10)
    data = r.json()
    if not data.get("ok"):
        return []
    return data.get("result", [])


async def send_message(
    bot_token: str,
    chat_id: str,
    text: str,
) -> dict[str, Any]:
    """Send text message to a channel/chat."""
    url = f"{MAX_API}/messages"
    payload = {
        "token": bot_token,
        "chat_id": chat_id,
        "text": text,
    }
    client = get_http_client()
    r = await client.post(url, json=payload, timeout=15)
    data = r.json()
    if not data.get("ok"):
        return {"error": data.get("description", "Unknown error")}
    return data.get("result", data)


async def send_photo(
    bot_token: str,
    chat_id: str,
    photo_url: str,
    caption: str | None = None,
) -> dict[str, Any]:
    """Send photo to a channel/chat by URL."""
    url = f"{MAX_API}/messages"
    payload: dict[str, Any] = {
        "token": bot_token,
        "chat_id": chat_id,
        "attachments": [{"type": "image", "url": photo_url}],
    }
    if caption:
        payload["text"] = caption[:4096]
    client = get_http_client()
    r = await client.post(url, json=payload, timeout=30)
    data = r.json()
    if not data.get("ok"):
        return {"error": data.get("description", "Unknown error")}
    return data.get("result", data)
