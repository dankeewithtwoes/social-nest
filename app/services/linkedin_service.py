"""LinkedIn API integration service (OAuth 2.0 + Posts API)."""
from __future__ import annotations

import asyncio
from typing import Optional

import httpx

from app.config import LINKEDIN_CLIENT_ID, LINKEDIN_CLIENT_SECRET

# LinkedIn OAuth 2.0 endpoints
LI_AUTHORIZE = "https://www.linkedin.com/oauth/v2/authorization"
LI_TOKEN = "https://www.linkedin.com/oauth/v2/accessToken"
LI_USERINFO = "https://api.linkedin.com/v2/userinfo"

# LinkedIn Posts API (Community Management)
LI_API = "https://api.linkedin.com/rest"

# Redirect to our callback page
REDIRECT_URI = "http://localhost:8000/li-callback.html"

# Scopes for posting and reading profile
LI_SCOPE = "openid profile w_member_social r_organization_social w_organization_social"


def get_oauth_url(state: str = "li_state") -> str:
    """Build LinkedIn OAuth 2.0 authorization URL."""
    return (
        f"{LI_AUTHORIZE}"
        f"?response_type=code"
        f"&client_id={LINKEDIN_CLIENT_ID}"
        f"&redirect_uri={REDIRECT_URI}"
        f"&state={state}"
        f"&scope={LI_SCOPE}"
    )


async def exchange_code(code: str) -> dict:
    """Exchange authorization code for access token."""
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(
            LI_TOKEN,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "client_id": LINKEDIN_CLIENT_ID,
                "client_secret": LINKEDIN_CLIENT_SECRET,
                "redirect_uri": REDIRECT_URI,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
    data = r.json()
    if "error" in data:
        return {"error": data.get("error_description", data.get("error", "unknown"))}
    return data  # {access_token, expires_in, scope, token_type}


async def get_user_info(access_token: str) -> dict:
    """Get user profile info via OpenID Connect userinfo endpoint."""
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(
            LI_USERINFO,
            headers={"Authorization": f"Bearer {access_token}"},
        )
    data = r.json()
    if r.status_code != 200:
        return {"error": data.get("message", str(data))}
    return data  # {sub, name, given_name, family_name, picture, email, ...}


async def get_organizations(access_token: str) -> list[dict]:
    """Get organizations where user is admin (for company page posting).

    Uses the organizationalEntityAcls endpoint.
    """
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(
            f"{LI_API}/organizationalEntityAcls",
            params={
                "q": "roleAssignee",
                "role": "ADMINISTRATOR",
                "projection": "(elements*(organizationalTarget))",
            },
            headers={
                "Authorization": f"Bearer {access_token}",
                "LinkedIn-Version": "202401",
                "X-Restli-Protocol-Version": "2.0.0",
            },
        )
    data = r.json()
    if r.status_code != 200:
        return []

    org_ids = []
    for el in data.get("elements", []):
        org_urn = el.get("organizationalTarget", "")
        if org_urn:
            org_ids.append(org_urn.split(":")[-1])

    if not org_ids:
        return []

    results = await asyncio.gather(
        *(_get_organization_info(access_token, oid) for oid in org_ids)
    )
    return [r for r in results if r is not None]


async def _get_organization_info(access_token: str, org_id: str) -> Optional[dict]:
    """Get organization details by ID."""
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(
            f"{LI_API}/organizations/{org_id}",
            headers={
                "Authorization": f"Bearer {access_token}",
                "LinkedIn-Version": "202401",
                "X-Restli-Protocol-Version": "2.0.0",
            },
        )
    if r.status_code != 200:
        return None
    data = r.json()
    name = data.get("localizedName", data.get("name", f"Org {org_id}"))
    logo = None
    logo_v2 = data.get("logoV2", {})
    if logo_v2:
        elements = logo_v2.get("original~", {}).get("elements", [])
        if elements:
            logo = elements[0].get("identifiers", [{}])[0].get("identifier")
    return {"id": org_id, "name": name, "logo": logo}


async def publish_text_post(
    access_token: str,
    author_urn: str,
    text: str,
) -> dict:
    """Publish a text-only post to LinkedIn.

    author_urn: 'urn:li:person:{id}' or 'urn:li:organization:{id}'
    """
    payload = {
        "author": author_urn,
        "commentary": text,
        "visibility": "PUBLIC",
        "distribution": {
            "feedDistribution": "MAIN_FEED",
            "targetEntities": [],
            "thirdPartyDistributionChannels": [],
        },
        "lifecycleState": "PUBLISHED",
    }
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(
            f"{LI_API}/posts",
            json=payload,
            headers={
                "Authorization": f"Bearer {access_token}",
                "LinkedIn-Version": "202401",
                "X-Restli-Protocol-Version": "2.0.0",
                "Content-Type": "application/json",
            },
        )
    if r.status_code in (200, 201):
        post_id = r.headers.get("x-restli-id", "")
        return {"id": post_id}
    data = r.json() if r.content else {}
    return {"error": data.get("message", f"HTTP {r.status_code}: {r.text[:200]}")}


async def publish_article_post(
    access_token: str,
    author_urn: str,
    text: str,
    article_url: str,
    article_title: str = "",
) -> dict:
    """Publish a post with an article link to LinkedIn."""
    payload = {
        "author": author_urn,
        "commentary": text,
        "visibility": "PUBLIC",
        "distribution": {
            "feedDistribution": "MAIN_FEED",
            "targetEntities": [],
            "thirdPartyDistributionChannels": [],
        },
        "content": {
            "article": {
                "source": article_url,
                "title": article_title or article_url,
            }
        },
        "lifecycleState": "PUBLISHED",
    }
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(
            f"{LI_API}/posts",
            json=payload,
            headers={
                "Authorization": f"Bearer {access_token}",
                "LinkedIn-Version": "202401",
                "X-Restli-Protocol-Version": "2.0.0",
                "Content-Type": "application/json",
            },
        )
    if r.status_code in (200, 201):
        post_id = r.headers.get("x-restli-id", "")
        return {"id": post_id}
    data = r.json() if r.content else {}
    return {"error": data.get("message", f"HTTP {r.status_code}: {r.text[:200]}")}


async def publish_image_post(
    access_token: str,
    author_urn: str,
    text: str,
    image_url: str,
) -> dict:
    """Publish a post with an image to LinkedIn.

    This uses the image init/upload flow:
    1. Initialize upload to get upload URL
    2. Download image from URL
    3. Upload to LinkedIn
    4. Create post with image URN
    """
    # Step 1: Initialize upload
    init_payload = {
        "initializeUploadRequest": {
            "owner": author_urn,
        }
    }
    async with httpx.AsyncClient(timeout=30) as client:
        init_r = await client.post(
            f"{LI_API}/images?action=initializeUpload",
            json=init_payload,
            headers={
                "Authorization": f"Bearer {access_token}",
                "LinkedIn-Version": "202401",
                "X-Restli-Protocol-Version": "2.0.0",
                "Content-Type": "application/json",
            },
        )
    if init_r.status_code not in (200, 201):
        data = init_r.json() if init_r.content else {}
        return {"error": f"Image init failed: {data.get('message', init_r.text[:200])}"}

    init_data = init_r.json().get("value", {})
    upload_url = init_data.get("uploadUrl")
    image_urn = init_data.get("image")
    if not upload_url or not image_urn:
        return {"error": "Failed to get upload URL from LinkedIn"}

    # Step 2: Download image
    async with httpx.AsyncClient(timeout=30) as client:
        img_r = await client.get(image_url)
        if img_r.status_code != 200:
            return {"error": f"Failed to download image: HTTP {img_r.status_code}"}

        # Step 3: Upload to LinkedIn
        up_r = await client.put(
            upload_url,
            content=img_r.content,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/octet-stream",
            },
        )
    if up_r.status_code not in (200, 201):
        return {"error": f"Image upload failed: HTTP {up_r.status_code}"}

    # Step 4: Create post with image
    payload = {
        "author": author_urn,
        "commentary": text,
        "visibility": "PUBLIC",
        "distribution": {
            "feedDistribution": "MAIN_FEED",
            "targetEntities": [],
            "thirdPartyDistributionChannels": [],
        },
        "content": {
            "media": {
                "id": image_urn,
            }
        },
        "lifecycleState": "PUBLISHED",
    }
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(
            f"{LI_API}/posts",
            json=payload,
            headers={
                "Authorization": f"Bearer {access_token}",
                "LinkedIn-Version": "202401",
                "X-Restli-Protocol-Version": "2.0.0",
                "Content-Type": "application/json",
            },
        )
    if r.status_code in (200, 201):
        post_id = r.headers.get("x-restli-id", "")
        return {"id": post_id}
    data = r.json() if r.content else {}
    return {"error": data.get("message", f"HTTP {r.status_code}: {r.text[:200]}")}
