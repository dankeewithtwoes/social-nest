from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.models.enums import Platform, PostStatus
from app.models.post import CreatePostRequest, Post, UpdatePostRequest
from app.services import post_service
from app.store import store
from app.utils.platform_limits import check_all_platforms

router = APIRouter(prefix="/posts", tags=["Posts"])


@router.post("", response_model=Post, status_code=201)
async def create_post(req: CreatePostRequest):
    """Create a new post (draft or scheduled)."""
    post = store.create_post(
        content=req.content,
        platforms=req.platforms,
        schedule_at=req.schedule_at,
        template_id=req.template_id,
        ai_generated=req.ai_generated,
        canva_design_id=req.canva_design_id,
        vk_post_type=req.vk_post_type,
        vk_community_id=req.vk_community_id,
        vk_photo_url=req.vk_photo_url,
        vk_video_link=req.vk_video_link,
        tg_post_type=req.tg_post_type,
        tg_chat_id=req.tg_chat_id,
        tg_photo_url=req.tg_photo_url,
        fb_post_type=req.fb_post_type,
        fb_page_id=req.fb_page_id,
        fb_photo_url=req.fb_photo_url,
        li_post_type=req.li_post_type,
        li_image_url=req.li_image_url,
        li_article_url=req.li_article_url,
        li_article_title=req.li_article_title,
        li_organization_id=req.li_organization_id,
        max_post_type=req.max_post_type,
        max_channel_id=req.max_channel_id,
        max_photo_url=req.max_photo_url,
        yt_post_type=req.yt_post_type,
        yt_video_url=req.yt_video_url,
        yt_title=req.yt_title,
        yt_description=req.yt_description,
        yt_tags=req.yt_tags,
    )
    return post


@router.get("", response_model=list[Post])
async def list_posts(
    platform: Optional[Platform] = None,
    status: Optional[PostStatus] = None,
):
    """List all posts with optional filters."""
    return store.list_posts(platform=platform, status=status)


@router.get("/{post_id}", response_model=Post)
async def get_post(post_id: str):
    """Get a single post by ID."""
    post = store.get_post(post_id)
    if not post:
        raise HTTPException(404, "Post not found")
    return post


@router.patch("/{post_id}", response_model=Post)
async def update_post(post_id: str, req: UpdatePostRequest):
    """Update a post."""
    data = req.model_dump(exclude_none=True)
    if "schedule_at" in data:
        data["scheduled_at"] = data.pop("schedule_at")
    post = store.update_post(post_id, **data)
    if not post:
        raise HTTPException(404, "Post not found")
    return post


@router.delete("/{post_id}", status_code=204)
async def delete_post(post_id: str):
    """Delete a post."""
    if not store.delete_post(post_id):
        raise HTTPException(404, "Post not found")


@router.post("/{post_id}/publish", response_model=Post)
async def publish_post(post_id: str):
    """Publish a post immediately (simulated 2s delay)."""
    post = await post_service.publish_now(post_id)
    if not post:
        raise HTTPException(404, "Post not found")
    return post


@router.post("/{post_id}/cancel", response_model=Post)
async def cancel_scheduled_post(post_id: str):
    """Cancel a scheduled post."""
    post = await post_service.cancel_scheduled(post_id)
    if not post:
        raise HTTPException(404, "Post not found or not scheduled")
    return post


@router.post("/{post_id}/reschedule", response_model=Post)
async def reschedule_post(post_id: str, new_time: datetime):
    """Reschedule a post to a new time."""
    post = await post_service.reschedule_post(post_id, new_time)
    if not post:
        raise HTTPException(404, "Post not found")
    return post


@router.post("/{post_id}/save-as-template")
async def save_as_template(post_id: str):
    """Save a post as a reusable template."""
    template_id = post_service.save_post_as_template(post_id)
    if not template_id:
        raise HTTPException(404, "Post not found")
    return {"template_id": template_id}


@router.post("/check-length")
async def check_content_length(
    content: str = Query(...),
    platforms: list[Platform] = Query(...),
):
    """Check content length against platform limits."""
    return check_all_platforms(content, platforms)
