"""RSS auto-posting: subscribe to feeds and create review-ready posts."""

from __future__ import annotations

import html
import re
import uuid
from datetime import datetime
from typing import Any
from urllib.parse import urlparse
from xml.etree import ElementTree

from fastapi import APIRouter, HTTPException
from httpx import HTTPError

from app.models.features import CreateRSSFeedRequest, RSSEntry, RSSFeed
from app.services.http_client import get_http_client
from app.store.store import store

router = APIRouter(prefix="/rss", tags=["rss"])
MAX_RSS_ENTRIES = 25


def _validate_feed_url(url: str) -> None:
    """Reject non-network feed URLs before the HTTP client is used."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise HTTPException(400, "RSS URL must be an http(s) URL")


def _clean_text(value: str | None) -> str:
    """Convert common RSS HTML payloads into plain preview text."""
    if not value:
        return ""
    unescaped = html.unescape(value)
    return re.sub(r"<[^>]+>", "", unescaped).strip()


def _child_text(element: ElementTree.Element, *names: str) -> str:
    for name in names:
        child = element.find(name)
        if child is None:
            child = element.find(f"{{*}}{name}")
        if child is not None and child.text:
            return _clean_text(child.text)
    return ""


def _entry_link(element: ElementTree.Element) -> str:
    link = _child_text(element, "link")
    if link:
        return link
    atom_link = element.find("{*}link")
    if atom_link is not None:
        return atom_link.attrib.get("href", "")
    return ""


def _parse_feed(xml_text: str) -> tuple[str, list[RSSEntry]]:
    try:
        root = ElementTree.fromstring(xml_text)  # noqa: S314
    except ElementTree.ParseError as exc:
        raise HTTPException(422, f"Could not parse RSS feed: {exc}") from exc

    channel = root.find("channel")
    if channel is None:
        channel = root.find("{*}channel")
    if channel is None:
        channel = root
    feed_title = _child_text(channel, "title") or "RSS Feed"
    raw_items = channel.findall("item") or channel.findall("{*}entry")
    entries: list[RSSEntry] = []
    seen_links: set[str] = set()

    for item in raw_items[:MAX_RSS_ENTRIES]:
        title = _child_text(item, "title")
        link = _entry_link(item)
        if not title and not link:
            continue
        dedupe_key = (link or title).strip().lower()
        if dedupe_key in seen_links:
            continue
        seen_links.add(dedupe_key)
        entries.append(
            RSSEntry(
                title=title or link,
                link=link,
                excerpt=_child_text(item, "description", "summary", "content"),
                published=_child_text(item, "pubDate", "published", "updated") or None,
            )
        )

    return feed_title, entries


@router.get("/feeds")
async def list_feeds() -> dict[str, Any]:
    feeds = sorted(store.rss_feeds.values(), key=lambda feed: feed.created_at, reverse=True)
    return {"feeds": [feed.model_dump() for feed in feeds]}


@router.post("/feeds")
async def create_feed(req: CreateRSSFeedRequest) -> dict[str, Any]:
    _validate_feed_url(req.url)
    feed = RSSFeed(
        id=uuid.uuid4().hex[:12],
        url=req.url,
        platforms=req.platforms,
        check_interval=req.check_interval,
        post_template=req.post_template,
        keyword_filters=req.keyword_filters,
        title=f"RSS Feed: {req.url.split('//')[-1].split('/')[0]}",
    )
    store.rss_feeds[feed.id] = feed
    await store.save_async()
    return feed.model_dump()


@router.get("/feeds/{feed_id}")
async def get_feed(feed_id: str) -> dict[str, Any]:
    feed = store.rss_feeds.get(feed_id)
    if not feed:
        raise HTTPException(404, "Feed not found")
    return feed.model_dump()


@router.patch("/feeds/{feed_id}")
async def update_feed(
    feed_id: str,
    active: bool | None = None,
    post_template: str | None = None,
    keyword_filters: list[str] | None = None,
) -> dict[str, Any]:
    feed = store.rss_feeds.get(feed_id)
    if not feed:
        raise HTTPException(404, "Feed not found")
    if active is not None:
        feed.active = active
    if post_template is not None:
        feed.post_template = post_template
    if keyword_filters is not None:
        feed.keyword_filters = keyword_filters
    await store.save_async()
    return feed.model_dump()


@router.delete("/feeds/{feed_id}")
async def delete_feed(feed_id: str) -> dict[str, Any]:
    if feed_id not in store.rss_feeds:
        raise HTTPException(404, "Feed not found")
    store.rss_feeds.pop(feed_id)
    await store.save_async()
    return {"ok": True}


@router.post("/feeds/{feed_id}/check")
async def check_feed_now(feed_id: str) -> dict[str, Any]:
    """Fetch and parse the configured RSS feed now."""
    feed = store.rss_feeds.get(feed_id)
    if not feed:
        raise HTTPException(404, "Feed not found")

    _validate_feed_url(feed.url)
    try:
        response = await get_http_client().get(feed.url, follow_redirects=True)
        response.raise_for_status()
    except HTTPError as exc:
        raise HTTPException(502, f"Could not fetch RSS feed: {exc}") from exc

    feed_title, entries = _parse_feed(response.text)
    if feed.keyword_filters:
        filters = [item.lower() for item in feed.keyword_filters]
        entries = [
            entry
            for entry in entries
            if any(
                keyword in f"{entry.title} {entry.excerpt}".lower()
                for keyword in filters
            )
        ]

    feed.title = feed_title
    feed.last_checked_at = datetime.now()
    await store.save_async()

    return {
        "entries": [entry.model_dump() for entry in entries],
        "feed_title": feed.title,
    }


@router.post("/feeds/{feed_id}/create-posts")
async def create_posts_from_entries(feed_id: str, entries: list[RSSEntry]) -> dict[str, Any]:
    """Create draft posts from RSS entries using the feed template."""
    feed = store.rss_feeds.get(feed_id)
    if not feed:
        raise HTTPException(404, "Feed not found")

    created = 0
    for entry in entries:
        if feed.keyword_filters:
            text_lower = f"{entry.title} {entry.excerpt}".lower()
            if not any(keyword.lower() in text_lower for keyword in feed.keyword_filters):
                continue

        content = (
            feed.post_template
            .replace("{{title}}", entry.title)
            .replace("{{link}}", entry.link)
            .replace("{{excerpt}}", entry.excerpt)
        )
        store.create_post(content, feed.platforms)
        created += 1

    feed.posts_created += created
    await store.save_async()
    return {"created": created, "total_entries": len(entries)}
