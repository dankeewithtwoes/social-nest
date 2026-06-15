from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.auth import get_current_user
from app.api.workspace import (
    WRITE_ROLES,
    ensure_post_access,
    ensure_post_write,
    require_project_access,
    require_project_write,
    require_team_access,
    require_team_role,
)
from app.models.auth import User
from app.models.enums import Platform, PostStatus
from app.models.post import (
    CreatePostRequest,
    HistoricalPostImportRequest,
    HistoricalPostImportResponse,
    Post,
    UpdatePostRequest,
)
from app.services import post_service
from app.services.quota_service import charge_usage, require_quota
from app.store import store
from app.utils.platform_limits import check_all_platforms

router = APIRouter(prefix="/posts", tags=["Posts"])


def _resolve_write_workspace(
    user: User,
    team_id: str | None,
    project_id: str | None,
) -> tuple[str, str]:
    if project_id:
        project = require_project_write(user, project_id)
        return project.team_id, project.id
    if team_id:
        require_team_role(user, team_id, WRITE_ROLES)
        projects = store.list_projects_for_team(team_id)
        if not projects:
            raise HTTPException(400, "Team has no active projects")
        return team_id, projects[0].id
    memberships = store.list_user_memberships(user.id)
    for membership in memberships:
        if store.get_user_role(user.id, membership.team_id) in WRITE_ROLES:
            projects = store.list_projects_for_team(membership.team_id)
            if projects:
                return membership.team_id, projects[0].id
    raise HTTPException(403, "No writable project found")


@router.post("", response_model=Post, status_code=201)
async def create_post(req: CreatePostRequest, user: User = Depends(get_current_user)) -> Any:
    """Create a new post (draft or scheduled)."""
    team_id, project_id = _resolve_write_workspace(user, req.team_id, req.project_id)
    await require_quota(team_id, "posts", 1)
    post = store.create_post(
        content=req.content,
        platforms=req.platforms,
        media=req.media,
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
        rutube_video_url=req.rutube_video_url,
        is_ad=req.is_ad,
        erid=req.erid,
        ad_advertiser_name=req.ad_advertiser_name,
        ad_advertiser_inn=req.ad_advertiser_inn,
        team_id=team_id,
        project_id=project_id,
        created_by_user_id=user.id,
        assignee_id=req.assignee_id,
        review_status=req.review_status,
    )
    await charge_usage(team_id, "posts", 1)
    return post


@router.get("", response_model=list[Post])
async def list_posts(
    platform: Platform | None = None,
    status: PostStatus | None = None,
    team_id: str | None = None,
    project_id: str | None = None,
    user: User = Depends(get_current_user),
) -> Any:
    """List all posts with optional filters."""
    if project_id:
        project = require_project_access(user, project_id)
        team_id = project.team_id
    if team_id:
        require_team_access(user, team_id)
        return store.list_posts(
            platform=platform,
            status=status,
            team_id=team_id,
            project_id=project_id,
        )
    allowed_teams = {m.team_id for m in store.list_user_memberships(user.id)}
    return [
        post for post in store.list_posts(platform=platform, status=status)
        if post.team_id in allowed_teams
    ]


@router.post("/import-history", response_model=HistoricalPostImportResponse)
async def import_post_history(
    req: HistoricalPostImportRequest,
    user: User = Depends(get_current_user),
) -> Any:
    """Import previous posts from connected social networks."""
    team_id, project_id = _resolve_write_workspace(user, req.team_id, req.project_id)
    return await post_service.import_historical_posts(
        req,
        user=user,
        team_id=team_id,
        project_id=project_id,
    )


@router.get("/{post_id}", response_model=Post)
async def get_post(post_id: str, user: User = Depends(get_current_user)) -> Any:
    """Get a single post by ID."""
    return ensure_post_access(user, post_id)


@router.patch("/{post_id}", response_model=Post)
async def update_post(post_id: str, req: UpdatePostRequest, user: User = Depends(get_current_user)) -> Any:
    """Update a post."""
    ensure_post_write(user, post_id)
    data = req.model_dump(exclude_none=True)
    if "schedule_at" in data:
        data["scheduled_at"] = data.pop("schedule_at")
    if "project_id" in data:
        project = require_project_write(user, data["project_id"])
        data["team_id"] = project.team_id
    elif "team_id" in data:
        require_team_role(user, data["team_id"], WRITE_ROLES)
    post = store.update_post(post_id, **data)
    if not post:
        raise HTTPException(404, "Post not found")
    return post


@router.delete("/{post_id}", status_code=204, response_model=None)
async def delete_post(post_id: str, user: User = Depends(get_current_user)) -> None:
    """Delete a post."""
    ensure_post_write(user, post_id)
    if not store.delete_post(post_id):
        raise HTTPException(404, "Post not found")
    return None


@router.post("/{post_id}/publish", response_model=Post)
async def publish_post(post_id: str, user: User = Depends(get_current_user)) -> Any:
    """Publish a post immediately (simulated 2s delay)."""
    post_before = ensure_post_write(user, post_id)
    if post_before.team_id:
        require_team_role(user, post_before.team_id, WRITE_ROLES)
    post = await post_service.publish_now(post_id)
    if not post:
        raise HTTPException(404, "Post not found")
    return post


@router.post("/{post_id}/cancel", response_model=Post)
async def cancel_scheduled_post(post_id: str, user: User = Depends(get_current_user)) -> Any:
    """Cancel a scheduled post."""
    ensure_post_write(user, post_id)
    post = await post_service.cancel_scheduled(post_id)
    if not post:
        raise HTTPException(404, "Post not found or not scheduled")
    return post


@router.post("/{post_id}/reschedule", response_model=Post)
async def reschedule_post(post_id: str, new_time: datetime, user: User = Depends(get_current_user)) -> Any:
    """Reschedule a post to a new time."""
    ensure_post_write(user, post_id)
    post = await post_service.reschedule_post(post_id, new_time)
    if not post:
        raise HTTPException(404, "Post not found")
    return post


@router.post("/{post_id}/save-as-template")
async def save_as_template(post_id: str, user: User = Depends(get_current_user)) -> Any:
    """Save a post as a reusable template."""
    ensure_post_access(user, post_id)
    template_id = post_service.save_post_as_template(post_id)
    if not template_id:
        raise HTTPException(404, "Post not found")
    return {"template_id": template_id}


@router.post("/check-length")
async def check_content_length(
    content: str = Query(...),
    platforms: list[Platform] = Query(...),
) -> Any:
    """Check content length against platform limits."""
    return check_all_platforms(content, platforms)
