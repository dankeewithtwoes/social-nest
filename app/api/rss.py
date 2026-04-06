"""RSS Auto-posting — subscribe to feeds and auto-create posts."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, HTTPException

from app.models.features import CreateRSSFeedRequest, RSSEntry, RSSFeed
from app.store.store import store

router = APIRouter(prefix="/rss", tags=["rss"])


@router.get("/feeds")
async def list_feeds():
    feeds = sorted(store.rss_feeds.values(), key=lambda f: f.created_at, reverse=True)
    return {"feeds": [f.model_dump() for f in feeds]}


@router.post("/feeds")
async def create_feed(req: CreateRSSFeedRequest):
    feed = RSSFeed(
        id=uuid.uuid4().hex[:12],
        url=req.url,
        platforms=req.platforms,
        check_interval=req.check_interval,
        post_template=req.post_template,
        keyword_filters=req.keyword_filters,
    )
    # Try to fetch title (mock)
    feed.title = f"RSS Feed: {req.url.split('//')[-1].split('/')[0]}"
    store.rss_feeds[feed.id] = feed
    store.save()
    return feed.model_dump()


@router.get("/feeds/{feed_id}")
async def get_feed(feed_id: str):
    feed = store.rss_feeds.get(feed_id)
    if not feed:
        raise HTTPException(404, "Feed not found")
    return feed.model_dump()


@router.patch("/feeds/{feed_id}")
async def update_feed(
    feed_id: str,
    active: Optional[bool] = None,
    post_template: Optional[str] = None,
    keyword_filters: Optional[list[str]] = None,
):
    feed = store.rss_feeds.get(feed_id)
    if not feed:
        raise HTTPException(404, "Feed not found")
    if active is not None:
        feed.active = active
    if post_template is not None:
        feed.post_template = post_template
    if keyword_filters is not None:
        feed.keyword_filters = keyword_filters
    store.save()
    return feed.model_dump()


@router.delete("/feeds/{feed_id}")
async def delete_feed(feed_id: str):
    if feed_id not in store.rss_feeds:
        raise HTTPException(404, "Feed not found")
    store.rss_feeds.pop(feed_id)
    store.save()
    return {"ok": True}


@router.post("/feeds/{feed_id}/check")
async def check_feed_now(feed_id: str):
    """Manually trigger a feed check (mock — returns sample entries)."""
    feed = store.rss_feeds.get(feed_id)
    if not feed:
        raise HTTPException(404, "Feed not found")

    # Mock: return sample RSS entries
    mock_entries = [
        RSSEntry(
            title="How to Grow Your Social Media Presence in 2026",
            link="https://example.com/article-1",
            excerpt="Learn the latest strategies for growing your audience across platforms...",
            published="2026-03-28T10:00:00",
        ),
        RSSEntry(
            title="Top 10 Content Marketing Trends",
            link="https://example.com/article-2",
            excerpt="Discover what content marketing trends are shaping the industry this year...",
            published="2026-03-27T14:30:00",
        ),
        RSSEntry(
            title="AI in Social Media: A Complete Guide",
            link="https://example.com/article-3",
            excerpt="Artificial intelligence is transforming how we create and distribute content...",
            published="2026-03-26T09:15:00",
        ),
    ]

    feed.last_checked_at = datetime.now()
    store.save()

    return {
        "entries": [e.model_dump() for e in mock_entries],
        "feed_title": feed.title,
        "note": "Mock: in production, entries will be fetched from the actual RSS feed URL",
    }


@router.post("/feeds/{feed_id}/create-posts")
async def create_posts_from_entries(feed_id: str, entries: list[RSSEntry]):
    """Create posts from RSS entries using the feed template."""
    feed = store.rss_feeds.get(feed_id)
    if not feed:
        raise HTTPException(404, "Feed not found")

    created = 0
    for entry in entries:
        content = feed.post_template
        content = content.replace("{{title}}", entry.title)
        content = content.replace("{{link}}", entry.link)
        content = content.replace("{{excerpt}}", entry.excerpt)

        # Check keyword filters
        if feed.keyword_filters:
            text_lower = (entry.title + " " + entry.excerpt).lower()
            if not any(kw.lower() in text_lower for kw in feed.keyword_filters):
                continue

        store.create_post(content, feed.platforms)
        created += 1

    feed.posts_created += created
    store.save()
    return {"created": created, "total_entries": len(entries)}
