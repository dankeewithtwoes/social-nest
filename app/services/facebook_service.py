"""Facebook Graph API integration service."""
from __future__ import annotations

from typing import Optional

import httpx

from app.config import FACEBOOK_APP_ID, FACEBOOK_APP_SECRET

GRAPH_API = "https://graph.facebook.com/v21.0"

# Permissions needed for page posting and stories
FB_SCOPE = "pages_manage_posts,pages_read_engagement,pages_show_list,pages_manage_metadata"

REDIRECT_URI = "http://localhost:8000/fb-callback"


def get_oauth_url() -> str:
    """Return Facebook OAuth dialog URL."""
    return (
        f"https://www.facebook.com/v21.0/dialog/oauth"
        f"?client_id={FACEBOOK_APP_ID}"
        f"&redirect_uri={REDIRECT_URI}"
        f"&scope={FB_SCOPE}"
        f"&response_type=code"
    )


async def exchange_code(code: str) -> dict:
    """Exchange authorization code for a short-lived user token."""
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.get(
            f"{GRAPH_API}/oauth/access_token",
            params={
                "client_id": FACEBOOK_APP_ID,
                "client_secret": FACEBOOK_APP_SECRET,
                "redirect_uri": REDIRECT_URI,
                "code": code,
            },
        )
    data = r.json()
    if "error" in data:
        return {"error": data["error"].get("message", str(data["error"]))}
    return data  # {access_token, token_type, expires_in}


async def get_long_lived_token(short_token: str) -> dict:
    """Exchange short-lived token for a long-lived user token (~60 days)."""
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.get(
            f"{GRAPH_API}/oauth/access_token",
            params={
                "grant_type": "fb_exchange_token",
                "client_id": FACEBOOK_APP_ID,
                "client_secret": FACEBOOK_APP_SECRET,
                "fb_exchange_token": short_token,
            },
        )
    data = r.json()
    if "error" in data:
        return {"error": data["error"].get("message", str(data["error"]))}
    return data  # {access_token, token_type, expires_in}


async def get_user_info(user_token: str) -> dict:
    """Get basic user info."""
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(
            f"{GRAPH_API}/me",
            params={"access_token": user_token, "fields": "id,name,picture"},
        )
    data = r.json()
    if "error" in data:
        return {"error": data["error"].get("message", str(data["error"]))}
    return data


async def get_pages(user_token: str) -> list[dict]:
    """Get pages the user manages (with page access tokens)."""
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(
            f"{GRAPH_API}/me/accounts",
            params={
                "access_token": user_token,
                "fields": "id,name,access_token,picture,fan_count",
            },
        )
    data = r.json()
    if "error" in data:
        return []
    return data.get("data", [])


async def publish_post(page_token: str, page_id: str, message: str) -> dict:
    """Publish a text post to a Facebook page feed."""
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(
            f"{GRAPH_API}/{page_id}/feed",
            data={"message": message, "access_token": page_token},
        )
    data = r.json()
    if "error" in data:
        return {"error": data["error"].get("message", str(data["error"]))}
    return data  # {id: "page_id_post_id"}


async def publish_photo_post(
    page_token: str,
    page_id: str,
    photo_url: str,
    caption: Optional[str] = None,
) -> dict:
    """Publish a photo post to a Facebook page."""
    payload: dict = {"url": photo_url, "access_token": page_token}
    if caption:
        payload["caption"] = caption
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.post(
            f"{GRAPH_API}/{page_id}/photos",
            data=payload,
        )
    data = r.json()
    if "error" in data:
        return {"error": data["error"].get("message", str(data["error"]))}
    return data


async def publish_story(
    page_token: str,
    page_id: str,
    photo_url: str,
) -> dict:
    """Publish a photo story to a Facebook page.

    Uses the Page Photo Stories endpoint.
    The photo must be publicly accessible via URL.
    """
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.post(
            f"{GRAPH_API}/{page_id}/photo_stories",
            data={"photo_url": photo_url, "access_token": page_token},
        )
    data = r.json()
    if "error" in data:
        return {"error": data["error"].get("message", str(data["error"]))}
    return data  # {post_id: "..."}


async def get_post_stats(page_token: str, post_id: str) -> dict | None:
    """Get engagement stats for a Facebook post.

    Returns {likes, comments, shares} or None on error.
    """
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(
            f"{GRAPH_API}/{post_id}",
            params={
                "access_token": page_token,
                "fields": "likes.summary(true),comments.summary(true),shares",
            },
        )
    data = r.json()
    if "error" in data:
        return None
    return {
        "likes": data.get("likes", {}).get("summary", {}).get("total_count", 0),
        "comments": data.get("comments", {}).get("summary", {}).get("total_count", 0),
        "shares": data.get("shares", {}).get("count", 0),
        "views": 0,
    }
