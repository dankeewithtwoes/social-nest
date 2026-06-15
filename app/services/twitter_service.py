"""X (Twitter) API v2 integration service — OAuth 2.0 PKCE + tweet publishing."""
from __future__ import annotations

import base64
from typing import Any

from app.config import TWITTER_CLIENT_ID, TWITTER_CLIENT_SECRET
from app.services.http_client import get_http_client
from app.utils.pkce import PkceStore, generate_pkce

# X API v2 endpoints
X_API = "https://api.x.com/2"
OAUTH_AUTHORIZE = "https://x.com/i/oauth2/authorize"
OAUTH_TOKEN = "https://api.x.com/2/oauth2/token"
OAUTH_REVOKE = "https://api.x.com/2/oauth2/revoke"

REDIRECT_URI = "http://localhost:8000/x-callback"

# Scopes for posting tweets, reading profile, managing media
X_SCOPES = "tweet.read tweet.write users.read offline.access"

_pkce_store = PkceStore()


def get_oauth_url() -> tuple[str, str]:
    """Build X OAuth 2.0 authorization URL with PKCE.

    Returns (url, state).
    """
    code_verifier, code_challenge, state = generate_pkce()
    _pkce_store.put(state, code_verifier)

    url = (
        f"{OAUTH_AUTHORIZE}"
        f"?response_type=code"
        f"&client_id={TWITTER_CLIENT_ID}"
        f"&redirect_uri={REDIRECT_URI}"
        f"&scope={X_SCOPES}"
        f"&state={state}"
        f"&code_challenge={code_challenge}"
        f"&code_challenge_method=S256"
    )
    return url, state


def get_code_verifier(state: str) -> str | None:
    """Pop code_verifier for the given state (one-time use)."""
    return _pkce_store.pop(state)


async def exchange_code(code: str, code_verifier: str) -> dict[str, Any]:
    """Exchange authorization code for access + refresh tokens."""
    _secret = TWITTER_CLIENT_SECRET.get_secret_value() if TWITTER_CLIENT_SECRET else ""
    auth = base64.b64encode(
        f"{TWITTER_CLIENT_ID}:{_secret}".encode()
    ).decode()

    client = get_http_client()
    r = await client.post(
        OAUTH_TOKEN,
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": REDIRECT_URI,
            "code_verifier": code_verifier,
        },
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Authorization": f"Basic {auth}",
        },
    )
    return r.json()


async def refresh_token(refresh_tok: str) -> dict[str, Any]:
    """Refresh an expired access token using the refresh token."""
    _secret = TWITTER_CLIENT_SECRET.get_secret_value() if TWITTER_CLIENT_SECRET else ""
    auth = base64.b64encode(
        f"{TWITTER_CLIENT_ID}:{_secret}".encode()
    ).decode()

    client = get_http_client()
    r = await client.post(
        OAUTH_TOKEN,
        data={
            "grant_type": "refresh_token",
            "refresh_token": refresh_tok,
        },
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Authorization": f"Basic {auth}",
        },
    )
    return r.json()


async def revoke_token(token: str) -> bool:
    """Revoke an access or refresh token."""
    _secret = TWITTER_CLIENT_SECRET.get_secret_value() if TWITTER_CLIENT_SECRET else ""
    auth = base64.b64encode(
        f"{TWITTER_CLIENT_ID}:{_secret}".encode()
    ).decode()

    client = get_http_client()
    r = await client.post(
        OAUTH_REVOKE,
        data={"token": token},
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Authorization": f"Basic {auth}",
        },
    )
    return r.status_code == 200


async def get_me(access_token: str) -> dict[str, Any]:
    """Get authenticated user info (id, name, username, profile_image_url)."""
    client = get_http_client()
    r = await client.get(
        f"{X_API}/users/me",
        params={"user.fields": "id,name,username,profile_image_url"},
        headers={"Authorization": f"Bearer {access_token}"},
    )
    data = r.json()
    if "errors" in data:
        return {"error": data["errors"][0].get("message", str(data["errors"]))}
    return data.get("data", {})


async def post_tweet(access_token: str, text: str) -> dict[str, Any]:
    """Create a tweet (text-only).

    X API v2: POST /2/tweets
    Max 280 characters.
    """
    client = get_http_client()
    r = await client.post(
        f"{X_API}/tweets",
        json={"text": text},
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
    )
    data = r.json()
    if "errors" in data:
        return {"error": data["errors"][0].get("message", str(data["errors"]))}
    if r.status_code not in (200, 201):
        return {"error": data.get("detail", data.get("title", f"HTTP {r.status_code}"))}
    return data.get("data", data)


async def post_tweet_with_media(
    access_token: str, text: str, media_ids: list[str]
) -> dict[str, Any]:
    """Create a tweet with media attachments.

    media_ids should be obtained via the v1.1 media upload endpoint first.
    """
    payload: dict[str, Any] = {"text": text}
    if media_ids:
        payload["media"] = {"media_ids": media_ids}

    client = get_http_client()
    r = await client.post(
        f"{X_API}/tweets",
        json=payload,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
    )
    data = r.json()
    if "errors" in data:
        return {"error": data["errors"][0].get("message", str(data["errors"]))}
    if r.status_code not in (200, 201):
        return {"error": data.get("detail", data.get("title", f"HTTP {r.status_code}"))}
    return data.get("data", data)


async def delete_tweet(access_token: str, tweet_id: str) -> bool:
    """Delete a tweet by ID."""
    client = get_http_client()
    r = await client.delete(
        f"{X_API}/tweets/{tweet_id}",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    data = r.json()
    return data.get("data", {}).get("deleted", False)


async def get_tweet(access_token: str, tweet_id: str) -> dict[str, Any]:
    """Get tweet details (for analytics)."""
    client = get_http_client()
    r = await client.get(
        f"{X_API}/tweets/{tweet_id}",
        params={"tweet.fields": "public_metrics,created_at"},
        headers={"Authorization": f"Bearer {access_token}"},
    )
    data = r.json()
    if "errors" in data:
        return {"error": data["errors"][0].get("message", str(data["errors"]))}
    return data.get("data", {})
