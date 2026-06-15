"""Real analytics collector — fetches stats from platform APIs for published posts.

Runs periodically via the scheduler. Updates PostAnalytics on each post.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from app.models.enums import Platform, PostStatus
from app.models.post import PostAnalytics
from app.services import facebook_service, twitter_service, vk_service, youtube_service
from app.store import store
from app.utils.vk_utils import extract_vk_token

logger = logging.getLogger(__name__)


async def _fetch_vk_stats(ext_id: str) -> dict[str, Any] | None:
    """Fetch VK wall post stats."""
    from app.config import VK_SERVICE_KEY
    raw_token = store.vk_token or (VK_SERVICE_KEY.get_secret_value() if VK_SERVICE_KEY else None)
    if not raw_token:
        return None
    token = extract_vk_token(raw_token)
    return await vk_service.get_post_stats(token, ext_id)


async def _fetch_twitter_stats(ext_id: str) -> dict[str, Any] | None:
    """Fetch X/Twitter tweet stats."""
    token = store.twitter_access_token
    if not token:
        return None
    tweet = await twitter_service.get_tweet(token, ext_id)
    if not tweet or "error" in tweet:
        # Try refresh
        if store.twitter_refresh_token:
            refreshed = await twitter_service.refresh_token(store.twitter_refresh_token)
            if "access_token" in refreshed:
                store.twitter_access_token = refreshed["access_token"]
                store.twitter_refresh_token = refreshed.get(
                    "refresh_token", store.twitter_refresh_token
                )
                await store.save_async()
                tweet = await twitter_service.get_tweet(refreshed["access_token"], ext_id)
        if not tweet or "error" in tweet:
            return None
    metrics = tweet.get("public_metrics", {})
    return {
        "likes": metrics.get("like_count", 0),
        "comments": metrics.get("reply_count", 0),
        "shares": metrics.get("retweet_count", 0) + metrics.get("quote_count", 0),
        "views": metrics.get("impression_count", 0),
    }


async def _fetch_facebook_stats(ext_id: str) -> dict[str, Any] | None:
    """Fetch Facebook post stats."""
    # Need to find the page token for this post
    # ext_id format: "pageId_postId"
    page_id = ext_id.split("_")[0] if "_" in ext_id else ""
    page_token = None
    for p in store.fb_pages:
        if p["id"] == page_id:
            page_token = p.get("access_token")
            break
    if not page_token:
        page_token = store.fb_user_token
    if not page_token:
        return None
    return await facebook_service.get_post_stats(page_token, ext_id)


async def _fetch_youtube_stats(ext_id: str) -> dict[str, Any] | None:
    """Fetch YouTube video stats."""
    token = store.yt_access_token
    if not token:
        return None
    stats = await youtube_service.get_video_stats(token, ext_id)
    if stats is None and store.yt_refresh_token:
        refreshed = await youtube_service.refresh_token(store.yt_refresh_token)
        if "access_token" in refreshed:
            store.yt_access_token = refreshed["access_token"]
            await store.save_async()
            stats = await youtube_service.get_video_stats(refreshed["access_token"], ext_id)
    return stats


_FETCHERS = {
    Platform.VK.value: _fetch_vk_stats,
    Platform.TWITTER.value: _fetch_twitter_stats,
    Platform.FACEBOOK.value: _fetch_facebook_stats,
    Platform.YOUTUBE.value: _fetch_youtube_stats,
    # Telegram, LinkedIn, MAX — no public stats API available
}


async def collect_stats_for_post(post_id: str) -> bool:
    """Fetch real stats for all platforms of a published post. Returns True if any updated."""
    post = store.get_post(post_id)
    if not post or not post.platform_post_ids:
        return False

    updated = False
    now = datetime.now()

    for platform_str, ext_id in post.platform_post_ids.items():
        if not ext_id:
            continue

        fetcher = _FETCHERS.get(platform_str)
        if not fetcher:
            continue

        try:
            stats = await fetcher(ext_id)
        except Exception as e:
            logger.error("Stats fetch error for %s/%s: %s", platform_str, ext_id, e)
            continue

        if not stats:
            continue

        # Find or create analytics entry for this platform
        platform_enum = Platform(platform_str)
        existing = next((a for a in post.analytics if a.platform == platform_enum), None)

        likes = stats.get("likes", 0)
        comments = stats.get("comments", 0)
        shares = stats.get("shares", 0)
        views = stats.get("views", 0)
        total = likes + comments + shares
        er = round(total / max(views, 1) * 100, 2) if views else 0.0

        if existing:
            existing.likes = likes
            existing.comments = comments
            existing.shares = shares
            existing.views = views
            existing.engagement_rate = er
            existing.reached_audience = views
            existing.fetched_at = now
        else:
            post.analytics.append(PostAnalytics(
                platform=platform_enum,
                likes=likes,
                comments=comments,
                shares=shares,
                views=views,
                engagement_rate=er,
                reached_audience=views,
                fetched_at=now,
            ))

        updated = True

    if updated:
        post.analytics_updated_at = now
        await store.save_async()

    return updated


async def collect_all_published_stats() -> int:
    """Collect stats for all published posts that have platform IDs.

    Returns number of posts updated.
    """
    count = 0
    for post in store.list_posts():
        if post.status != PostStatus.PUBLISHED:
            continue
        if not post.platform_post_ids:
            continue
        try:
            if await collect_stats_for_post(post.id):
                count += 1
        except Exception as e:
            logger.error("Stats collection error for post %s: %s", post.id, e)
    return count
