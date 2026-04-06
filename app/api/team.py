"""Team Collaboration — roles, approvals, comments, activity log."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.models.enums import PostStatus
from app.models.features import (
    ActivityLog, ApprovalRequest, InviteRequest, PostComment,
    TeamMember, TeamRole,
)
from app.store.store import store

router = APIRouter(prefix="/team", tags=["team"])


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _log_activity(user_id: str, user_name: str, action: str, target_id: str | None = None, details: str | None = None):
    entry = ActivityLog(id=_new_id(), user_id=user_id, user_name=user_name, action=action, target_id=target_id, details=details)
    store.activity_log.append(entry)
    if len(store.activity_log) > 500:
        store.activity_log = store.activity_log[-200:]
    store.save()
    return entry


# ── Members ──────────────────────────────────────────────────

@router.get("/members")
async def list_members():
    return {"members": [m.model_dump() for m in store.team_members.values()]}


@router.post("/invite")
async def invite_member(req: InviteRequest):
    for m in store.team_members.values():
        if m.email == req.email:
            raise HTTPException(400, "User already invited")
    member = TeamMember(id=_new_id(), email=req.email, name=req.name, role=req.role)
    store.team_members[member.id] = member
    _log_activity("system", "System", "invited_member", member.id, f"Invited {req.name} as {req.role.value}")
    store.save()
    return member.model_dump()


@router.patch("/members/{member_id}/role")
async def change_role(member_id: str, role: TeamRole):
    member = store.team_members.get(member_id)
    if not member:
        raise HTTPException(404, "Member not found")
    member.role = role
    store.save()
    return member.model_dump()


@router.delete("/members/{member_id}")
async def remove_member(member_id: str):
    if member_id not in store.team_members:
        raise HTTPException(404, "Member not found")
    removed = store.team_members.pop(member_id)
    _log_activity("system", "System", "removed_member", member_id, f"Removed {removed.name}")
    store.save()
    return {"ok": True}


# ── Approvals ────────────────────────────────────────────────

@router.post("/approve")
async def approve_or_reject(req: ApprovalRequest):
    """Approve or reject a post (workflow: editor creates, admin approves)."""
    post = store.get_post(req.post_id)
    if not post:
        raise HTTPException(404, "Post not found")
    if req.action == "approve":
        store.update_post(req.post_id, status=PostStatus.SCHEDULED)
        _log_activity("admin", "Admin", "approved_post", req.post_id, req.comment)
        return {"ok": True, "status": "scheduled"}
    elif req.action == "reject":
        store.update_post(req.post_id, status=PostStatus.DRAFT)
        _log_activity("admin", "Admin", "rejected_post", req.post_id, req.comment)
        return {"ok": True, "status": "draft"}
    raise HTTPException(400, "action must be 'approve' or 'reject'")


# ── Comments ─────────────────────────────────────────────────

@router.get("/comments/{post_id}")
async def get_comments(post_id: str):
    comments = [c.model_dump() for c in store.post_comments.values() if c.post_id == post_id]
    comments.sort(key=lambda c: c["created_at"])
    return {"comments": comments}


@router.post("/comments/{post_id}")
async def add_comment(post_id: str, text: str = "", author_name: str = "User"):
    if not store.get_post(post_id):
        raise HTTPException(404, "Post not found")
    comment = PostComment(id=_new_id(), post_id=post_id, author_id="current_user", author_name=author_name, text=text)
    store.post_comments[comment.id] = comment
    store.save()
    return comment.model_dump()


@router.delete("/comments/{comment_id}")
async def delete_comment(comment_id: str):
    if comment_id not in store.post_comments:
        raise HTTPException(404, "Comment not found")
    store.post_comments.pop(comment_id)
    store.save()
    return {"ok": True}


# ── Activity Log ─────────────────────────────────────────────

@router.get("/activity")
async def get_activity(limit: int = Query(50, le=200)):
    entries = store.activity_log[-limit:]
    entries.reverse()
    return {"activity": [a.model_dump() for a in entries]}
