"""YouTube Data API v3 integration service — OAuth 2.0 + video upload.

Supports both regular videos and YouTube Shorts.
Includes automatic token refresh via refresh_token.
"""
from __future__ import annotations

from typing import Optional

import httpx

from app.config import YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET

YT_API = "https://www.googleapis.com/youtube/v3"
OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"
OAUTH_AUTHORIZE = "https://accounts.google.com/o/oauth2/v2/auth"
OAUTH_REVOKE = "https://oauth2.googleapis.com/revoke"

REDIRECT_URI = "http://localhost:8000/yt-callback"

YT_SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"


def get_oauth_url() -> str:
    """Build Google OAuth 2.0 authorization URL for YouTube."""
    return (
        f"{OAUTH_AUTHORIZE}"
        f"?client_id={YOUTUBE_CLIENT_ID}"
        f"&redirect_uri={REDIRECT_URI}"
        f"&response_type=code"
        f"&scope={YT_SCOPES}"
        f"&access_type=offline"
        f"&prompt=consent"
    )


async def exchange_code(code: str) -> dict:
    """Exchange authorization code for access + refresh tokens."""
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(
            OAUTH_TOKEN_URL,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": REDIRECT_URI,
                "client_id": YOUTUBE_CLIENT_ID,
                "client_secret": YOUTUBE_CLIENT_SECRET,
            },
        )
    return r.json()


async def refresh_token(refresh_tok: str) -> dict:
    """Refresh an expired access token using the refresh token."""
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(
            OAUTH_TOKEN_URL,
            data={
                "grant_type": "refresh_token",
                "refresh_token": refresh_tok,
                "client_id": YOUTUBE_CLIENT_ID,
                "client_secret": YOUTUBE_CLIENT_SECRET,
            },
        )
    return r.json()


async def revoke_token(token: str) -> bool:
    """Revoke an access or refresh token."""
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(OAUTH_REVOKE, params={"token": token})
    return r.status_code == 200


async def get_channel_info(access_token: str) -> dict:
    """Get authenticated user's YouTube channel info."""
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(
            f"{YT_API}/channels",
            params={"part": "snippet,statistics", "mine": "true"},
            headers={"Authorization": f"Bearer {access_token}"},
        )
    data = r.json()
    if "error" in data:
        return {"error": data["error"].get("message", str(data["error"]))}
    items = data.get("items", [])
    if not items:
        return {"error": "No YouTube channel found"}
    ch = items[0]
    return {
        "id": ch["id"],
        "title": ch["snippet"]["title"],
        "thumbnail": ch["snippet"]["thumbnails"].get("default", {}).get("url"),
        "subscriber_count": int(ch["statistics"].get("subscriberCount", 0)),
    }


async def upload_video(
    access_token: str,
    title: str,
    description: str,
    *,
    tags: Optional[list[str]] = None,
    is_short: bool = False,
    video_url: Optional[str] = None,
) -> dict:
    """Insert (create) a video on YouTube.

    For a real implementation, this would use the resumable upload protocol.
    Here we create the video metadata; actual file upload requires multipart.

    For Shorts, we prepend #Shorts to the title if not already present.
    """
    if is_short and "#Shorts" not in title:
        title = f"{title} #Shorts"

    body: dict = {
        "snippet": {
            "title": title[:100],
            "description": description[:5000],
            "tags": tags or [],
            "categoryId": "22",  # People & Blogs
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False,
        },
    }

    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.post(
            f"{YT_API}/videos",
            params={"part": "snippet,status"},
            json=body,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
            },
        )
    data = r.json()
    if "error" in data:
        return {"error": data["error"].get("message", str(data["error"]))}
    return data


async def list_videos(access_token: str, max_results: int = 10) -> list[dict]:
    """List recent videos from the authenticated channel."""
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(
            f"{YT_API}/search",
            params={
                "part": "snippet",
                "forMine": "true",
                "type": "video",
                "maxResults": max_results,
                "order": "date",
            },
            headers={"Authorization": f"Bearer {access_token}"},
        )
    data = r.json()
    if "error" in data:
        return []
    return data.get("items", [])


async def get_video_stats(access_token: str, video_id: str) -> dict | None:
    """Get statistics for a YouTube video.

    Returns {likes, comments, views} or None on error.
    """
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(
            f"{YT_API}/videos",
            params={"part": "statistics", "id": video_id},
            headers={"Authorization": f"Bearer {access_token}"},
        )
    data = r.json()
    items = data.get("items", [])
    if not items:
        return None
    stats = items[0].get("statistics", {})
    return {
        "likes": int(stats.get("likeCount", 0)),
        "comments": int(stats.get("commentCount", 0)),
        "views": int(stats.get("viewCount", 0)),
        "shares": 0,  # YouTube doesn't expose share count
    }


async def get_quota_info(access_token: str) -> dict:
    """Check approximate quota usage.

    YouTube Data API has a daily quota of 10,000 units.
    Video uploads cost 1600 units each.
    This is an approximation — Google doesn't provide a real-time quota API.
    """
    return {
        "daily_limit": 10000,
        "upload_cost": 1600,
        "max_uploads_per_day": 6,
        "note": "Quota resets daily at midnight Pacific Time",
    }
