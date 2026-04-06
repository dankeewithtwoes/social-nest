"""VK API integration service (VK ID OAuth 2.1 + VK API methods)."""
from __future__ import annotations

from typing import Optional
from urllib.parse import urlencode

import httpx

from app.config import VK_APP_ID, VK_APP_SECRET
from app.utils.pkce import PkceStore, generate_pkce

VK_API = "https://api.vk.com/method"
VK_VERSION = "5.199"

# VK ID OAuth 2.1 endpoints
VKID_AUTHORIZE = "https://id.vk.com/authorize"
VKID_TOKEN = "https://id.vk.com/oauth2/auth"
VKID_USER_INFO = "https://id.vk.com/oauth2/user_info"

# Redirect URI — set via NGROK_URL env var or fallback
import os
_ngrok_base = os.getenv("NGROK_URL", "https://localhost:8000")
REDIRECT_URI = f"{_ngrok_base}/vk-callback.html"

# VK ID + VK API scopes
VK_SCOPE = "vkid.personal_info wall groups video offline"

_pkce_store = PkceStore()


def get_oauth_url() -> tuple[str, str]:
    """Build VK ID OAuth 2.1 authorization URL with PKCE.

    Returns (url, state) — state is needed to retrieve code_verifier later.
    """
    code_verifier, code_challenge, state = generate_pkce()
    _pkce_store.put(state, code_verifier)

    params = urlencode({
        "response_type": "code",
        "client_id": VK_APP_ID,
        "redirect_uri": REDIRECT_URI,
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "scope": VK_SCOPE,
    })
    return f"{VKID_AUTHORIZE}?{params}", state


def get_code_verifier(state: str) -> Optional[str]:
    """Pop code_verifier for the given state (one-time use)."""
    return _pkce_store.pop(state)


async def exchange_code(code: str, device_id: str, code_verifier: str, state: str) -> dict:
    """Exchange authorization code for access token via VK ID OAuth 2.1."""
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(
            VKID_TOKEN,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "code_verifier": code_verifier,
                "redirect_uri": REDIRECT_URI,
                "client_id": VK_APP_ID,
                "device_id": device_id,
                "state": state,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
    return r.json()


async def get_vkid_user_info(access_token: str) -> dict:
    """Get user info from VK ID OAuth 2.1 endpoint."""
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(
            VKID_USER_INFO,
            data={
                "access_token": access_token,
                "client_id": VK_APP_ID,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
    return r.json()


async def check_community_token(access_token: str) -> dict:
    """Check if token is a community token. Returns group info or error."""
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(
            f"{VK_API}/groups.getById",
            params={
                "access_token": access_token,
                "v": VK_VERSION,
            },
        )
    data = r.json()
    if "error" in data:
        return data
    items = data.get("response", {}).get("groups", data.get("response", []))
    if isinstance(items, list) and items:
        return items[0]
    return data


async def get_user_info(access_token: str) -> dict:
    """Get user info via VK API (users.get)."""
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(
            f"{VK_API}/users.get",
            params={
                "access_token": access_token,
                "fields": "photo_50,screen_name",
                "v": VK_VERSION,
            },
        )
    data = r.json()
    if "error" in data:
        return data
    items = data.get("response", [])
    return items[0] if items else {}


async def get_communities(access_token: str) -> list[dict]:
    """Get communities where user is admin/editor/moderator."""
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(
            f"{VK_API}/groups.get",
            params={
                "access_token": access_token,
                "filter": "moder,editor,admin",
                "extended": 1,
                "fields": "name,photo_50,members_count",
                "v": VK_VERSION,
            },
        )
    data = r.json().get("response", {})
    return data.get("items", [])


async def post_wall(
    access_token: str,
    message: str,
    owner_id: Optional[int] = None,
) -> dict:
    """Post to wall. owner_id=None → own wall, negative int → community."""
    params: dict = {
        "message": message,
        "access_token": access_token,
        "v": VK_VERSION,
    }
    if owner_id is not None:
        params["owner_id"] = owner_id
        if owner_id < 0:
            params["from_group"] = 1
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(f"{VK_API}/wall.post", data=params)
    return r.json()


async def post_story_from_url(
    access_token: str,
    photo_url: str,
    group_id: Optional[int] = None,
    link_url: Optional[str] = None,
    link_text: str = "open",
) -> dict:
    """Upload a photo story by downloading image from URL and uploading to VK."""
    server_params: dict = {
        "add_to_news": 1,
        "access_token": access_token,
        "v": VK_VERSION,
    }
    if group_id:
        server_params["group_id"] = group_id
    if link_url:
        server_params["link_text"] = link_text
        server_params["link_url"] = link_url

    async with httpx.AsyncClient(timeout=30) as client:
        srv = await client.get(f"{VK_API}/stories.getPhotoUploadServer", params=server_params)
        srv_data = srv.json().get("response", {})
        upload_url = srv_data.get("upload_url")
        if not upload_url:
            return {"error": {"error_msg": "Не удалось получить upload_url от VK", "raw": srv.json()}}

        img = await client.get(photo_url)
        if img.status_code != 200:
            return {"error": {"error_msg": f"Не удалось скачать фото: HTTP {img.status_code}"}}

        upload = await client.post(
            upload_url,
            files={"file": ("story.jpg", img.content, "image/jpeg")},
        )
    return upload.json()


async def post_video_link(
    access_token: str,
    name: str,
    description: str,
    link: str,
    group_id: Optional[int] = None,
) -> dict:
    """Add external video link to VK Video."""
    params: dict = {
        "name": name[:100],
        "description": description[:5000],
        "link": link,
        "access_token": access_token,
        "v": VK_VERSION,
    }
    if group_id:
        params["group_id"] = group_id
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(f"{VK_API}/video.save", data=params)
    return r.json()


async def get_post_stats(access_token: str, owner_post_id: str) -> dict | None:
    """Get stats for a wall post. owner_post_id = 'owner_id_post_id' (e.g. '123_456').

    Returns {likes, comments, reposts, views} or None on error.
    """
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(
            f"{VK_API}/wall.getById",
            params={
                "posts": owner_post_id,
                "extended": 0,
                "access_token": access_token,
                "v": VK_VERSION,
            },
        )
    data = r.json()
    items = data.get("response", {}).get("items", data.get("response", []))
    if not items:
        return None
    item = items[0] if isinstance(items, list) else items
    return {
        "likes": item.get("likes", {}).get("count", 0),
        "comments": item.get("comments", {}).get("count", 0),
        "shares": item.get("reposts", {}).get("count", 0),
        "views": item.get("views", {}).get("count", 0),
    }
