"""Team collaboration: teams, projects, board, proposals, roles."""
from __future__ import annotations

import secrets
import uuid
from collections import Counter, defaultdict
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.auth import get_current_user
from app.api.workspace import (
    ensure_post_access,
    ensure_post_write,
    require_project_access,
    require_project_write,
    require_team_access,
    require_team_role,
)
from app.models.auth import User
from app.models.enums import PostStatus
from app.models.features import (
    ActivityLog,
    ApprovalRequest,
    CreateInviteRequest,
    CreateProjectRequest,
    CreateProposalRequest,
    CreateTeamRequest,
    InviteRequest,
    PostComment,
    PostReviewStatus,
    Project,
    Proposal,
    ProposalStatus,
    RejectProposalRequest,
    ReviewActionRequest,
    Team,
    TeamInvite,
    TeamMembership,
    TeamRole,
    UpdateProjectRequest,
)
from app.store.store import store

router = APIRouter(prefix="/team", tags=["team"])


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _resolve_team_id(user: User, team_id: str | None) -> str:
    if team_id:
        require_team_access(user, team_id)
        return team_id
    memberships = store.list_user_memberships(user.id)
    if not memberships:
        raise HTTPException(404, "No team found")
    return memberships[0].team_id


async def _log_activity(
    user: User,
    action: str,
    target_id: str | None = None,
    details: str | None = None,
) -> ActivityLog:
    entry = ActivityLog(
        id=_new_id(),
        user_id=user.id,
        user_name=user.name,
        action=action,
        target_id=target_id,
        details=details,
    )
    store.activity_log.append(entry)
    if len(store.activity_log) > 500:
        store.activity_log = store.activity_log[-200:]
    await store.save_async()
    return entry


def _member_payload(membership: TeamMembership) -> dict[str, Any]:
    user = store.users.get(membership.user_id)
    team = store.teams.get(membership.team_id)
    role = TeamRole.ADMIN if team and team.owner_id == membership.user_id else membership.role
    return {
        "id": membership.id,
        "team_id": membership.team_id,
        "user_id": membership.user_id,
        "role": role.value,
        "created_at": membership.created_at,
        "name": user.name if user else "Unknown",
        "email": user.email if user else "",
        "avatar_url": user.avatar_url if user else None,
        "owner": bool(team and team.owner_id == membership.user_id),
    }


def _proposal_payload(proposal: Proposal) -> dict[str, Any]:
    author = store.users.get(proposal.author_user_id)
    data = proposal.model_dump()
    data["author_name"] = author.name if author else "Unknown"
    return data


def _post_payload(post: Any) -> dict[str, Any]:
    creator = store.users.get(post.created_by_user_id or "")
    assignee = store.users.get(post.assignee_id or "")
    data = post.model_dump()
    data["creator_name"] = creator.name if creator else None
    data["assignee_name"] = assignee.name if assignee else None
    return data


@router.get("/teams")
async def list_teams(user: User = Depends(get_current_user)) -> Any:
    teams = []
    for membership in store.list_user_memberships(user.id):
        team = store.teams.get(membership.team_id)
        if not team:
            continue
        projects = store.list_projects_for_team(team.id)
        role = store.get_user_role(user.id, team.id)
        teams.append(
            {
                **team.model_dump(),
                "role": role.value if role else None,
                "projects": [p.model_dump() for p in projects],
            }
        )
    return {"teams": teams}


@router.post("/teams")
async def create_team(req: CreateTeamRequest, user: User = Depends(get_current_user)) -> Any:
    team = Team(id=_new_id(), name=req.name, owner_id=user.id)
    project = Project(id=_new_id(), team_id=team.id, name="Default project")
    membership = TeamMembership(id=_new_id(), team_id=team.id, user_id=user.id, role=TeamRole.ADMIN)
    store.teams[team.id] = team
    store.projects[project.id] = project
    store.team_memberships[membership.id] = membership
    await _log_activity(user, "created_team", team.id, team.name)
    await store.save_async()
    return {"team": team.model_dump(), "project": project.model_dump()}


@router.get("/projects")
async def list_projects(
    team_id: str | None = None,
    include_archived: bool = False,
    user: User = Depends(get_current_user),
) -> Any:
    resolved_team_id = _resolve_team_id(user, team_id)
    projects = store.list_projects_for_team(resolved_team_id, include_archived=include_archived)
    return {"projects": [p.model_dump() for p in projects]}


@router.post("/projects")
async def create_project(req: CreateProjectRequest, user: User = Depends(get_current_user)) -> Any:
    require_team_role(user, req.team_id, {TeamRole.ADMIN})
    project = Project(id=_new_id(), team_id=req.team_id, name=req.name, description=req.description)
    store.projects[project.id] = project
    await _log_activity(user, "created_project", project.id, project.name)
    await store.save_async()
    return project.model_dump()


@router.patch("/projects/{project_id}")
async def update_project(
    project_id: str,
    req: UpdateProjectRequest,
    user: User = Depends(get_current_user),
) -> Any:
    project = require_project_access(user, project_id)
    require_team_role(user, project.team_id, {TeamRole.ADMIN})
    for key, value in req.model_dump(exclude_none=True).items():
        setattr(project, key, value)
    project.updated_at = datetime.now()
    await _log_activity(user, "updated_project", project.id, project.name)
    await store.save_async()
    return project.model_dump()


@router.get("/members")
async def list_members(
    team_id: str | None = None,
    user: User = Depends(get_current_user),
) -> Any:
    resolved_team_id = _resolve_team_id(user, team_id)
    members = [
        _member_payload(m)
        for m in store.team_memberships.values()
        if m.team_id == resolved_team_id
    ]
    return {"members": members}


@router.post("/invite")
async def invite_member_compat(req: InviteRequest, user: User = Depends(get_current_user)) -> Any:
    team_id = _resolve_team_id(user, None)
    return await create_invite(
        CreateInviteRequest(team_id=team_id, email=req.email, role=req.role),
        user,
    )


@router.get("/invites")
async def list_invites(
    team_id: str | None = None,
    user: User = Depends(get_current_user),
) -> Any:
    resolved_team_id = _resolve_team_id(user, team_id)
    require_team_role(user, resolved_team_id, {TeamRole.ADMIN})
    invites = [
        invite.model_dump()
        for invite in store.team_invites.values()
        if invite.team_id == resolved_team_id and invite.accepted_at is None
    ]
    return {"invites": invites}


@router.post("/invites")
async def create_invite(req: CreateInviteRequest, user: User = Depends(get_current_user)) -> Any:
    require_team_role(user, req.team_id, {TeamRole.ADMIN})
    email = req.email.strip().lower()
    existing_user = store.get_user_by_email(email)
    if existing_user and store.get_user_membership(existing_user.id, req.team_id):
        raise HTTPException(400, "User is already in this team")
    invite = TeamInvite(
        id=_new_id(),
        team_id=req.team_id,
        email=email,
        role=req.role,
        token=secrets.token_urlsafe(24),
        created_by_user_id=user.id,
    )
    store.team_invites[invite.id] = invite
    await _log_activity(user, "invited_member", invite.id, f"{email} as {req.role.value}")
    await store.save_async()
    data = invite.model_dump()
    data["accept_url"] = f"/app?invite={invite.token}"
    return data


@router.post("/invites/{token}/accept")
async def accept_invite(token: str, user: User = Depends(get_current_user)) -> Any:
    invite = next(
        (i for i in store.team_invites.values() if i.token == token and i.accepted_at is None),
        None,
    )
    if not invite:
        raise HTTPException(404, "Invite not found")
    if invite.email.lower() != user.email.lower():
        raise HTTPException(403, "Invite belongs to another email")
    membership = store.get_user_membership(user.id, invite.team_id)
    if not membership:
        membership = TeamMembership(
            id=_new_id(),
            team_id=invite.team_id,
            user_id=user.id,
            role=invite.role,
        )
        store.team_memberships[membership.id] = membership
    invite.accepted_at = datetime.now()
    await _log_activity(user, "accepted_invite", invite.id, invite.email)
    await store.save_async()
    return {"ok": True, "membership": membership.model_dump()}


@router.patch("/members/{membership_id}/role")
async def change_role(
    membership_id: str,
    role: TeamRole,
    user: User = Depends(get_current_user),
) -> Any:
    membership = store.team_memberships.get(membership_id)
    if not membership:
        raise HTTPException(404, "Member not found")
    require_team_role(user, membership.team_id, {TeamRole.ADMIN})
    team = store.teams.get(membership.team_id)
    if team and team.owner_id == membership.user_id:
        raise HTTPException(400, "Cannot change owner role")
    membership.role = role
    await _log_activity(user, "changed_role", membership.id, role.value)
    await store.save_async()
    return _member_payload(membership)


@router.delete("/members/{membership_id}")
async def remove_member(membership_id: str, user: User = Depends(get_current_user)) -> Any:
    membership = store.team_memberships.get(membership_id)
    if not membership:
        raise HTTPException(404, "Member not found")
    require_team_role(user, membership.team_id, {TeamRole.ADMIN})
    team = store.teams.get(membership.team_id)
    if team and team.owner_id == membership.user_id:
        raise HTTPException(400, "Cannot remove team owner")
    store.team_memberships.pop(membership_id)
    await _log_activity(user, "removed_member", membership_id)
    await store.save_async()
    return {"ok": True}


@router.get("/proposals")
async def list_proposals(
    team_id: str | None = None,
    project_id: str | None = None,
    status: ProposalStatus | None = None,
    user: User = Depends(get_current_user),
) -> Any:
    resolved_team_id = _resolve_team_id(user, team_id)
    if project_id:
        project = require_project_access(user, project_id)
        if project.team_id != resolved_team_id:
            raise HTTPException(400, "Project does not belong to team")
    proposals = [
        p for p in store.proposals.values()
        if p.team_id == resolved_team_id
        and (not project_id or p.project_id == project_id)
        and (not status or p.status == status)
    ]
    proposals.sort(key=lambda p: p.created_at, reverse=True)
    return {"proposals": [_proposal_payload(p) for p in proposals]}


@router.post("/proposals")
async def create_proposal(req: CreateProposalRequest, user: User = Depends(get_current_user)) -> Any:
    project = require_project_access(user, req.project_id)
    if project.team_id != req.team_id:
        raise HTTPException(400, "Project does not belong to team")
    proposal = Proposal(
        id=_new_id(),
        team_id=req.team_id,
        project_id=req.project_id,
        title=req.title,
        description=req.description,
        author_user_id=user.id,
    )
    store.proposals[proposal.id] = proposal
    await _log_activity(user, "created_proposal", proposal.id, proposal.title)
    await store.save_async()
    return _proposal_payload(proposal)


@router.post("/proposals/{proposal_id}/accept")
async def accept_proposal(proposal_id: str, user: User = Depends(get_current_user)) -> Any:
    proposal = store.proposals.get(proposal_id)
    if not proposal:
        raise HTTPException(404, "Proposal not found")
    require_project_write(user, proposal.project_id)
    post = store.create_post(
        content=proposal.description,
        platforms=[],
        team_id=proposal.team_id,
        project_id=proposal.project_id,
        created_by_user_id=proposal.author_user_id,
        review_status=PostReviewStatus.DRAFT.value,
    )
    proposal.status = ProposalStatus.ACCEPTED
    proposal.converted_post_id = post.id
    proposal.updated_at = datetime.now()
    await _log_activity(user, "accepted_proposal", proposal.id, proposal.title)
    await store.save_async()
    return {"proposal": _proposal_payload(proposal), "post": post.model_dump()}


@router.post("/proposals/{proposal_id}/reject")
async def reject_proposal(
    proposal_id: str,
    req: RejectProposalRequest | None = None,
    user: User = Depends(get_current_user),
) -> Any:
    proposal = store.proposals.get(proposal_id)
    if not proposal:
        raise HTTPException(404, "Proposal not found")
    require_project_write(user, proposal.project_id)
    proposal.status = ProposalStatus.REJECTED
    proposal.rejection_reason = req.reason if req else None
    proposal.updated_at = datetime.now()
    await _log_activity(user, "rejected_proposal", proposal.id, proposal.rejection_reason)
    await store.save_async()
    return _proposal_payload(proposal)


@router.get("/board")
async def get_board(
    team_id: str | None = None,
    project_id: str | None = None,
    user: User = Depends(get_current_user),
) -> Any:
    resolved_team_id = _resolve_team_id(user, team_id)
    if project_id:
        project = require_project_access(user, project_id)
        if project.team_id != resolved_team_id:
            raise HTTPException(400, "Project does not belong to team")
    posts = [
        p for p in store.posts.values()
        if p.team_id == resolved_team_id and (not project_id or p.project_id == project_id)
    ]
    proposals = [
        p for p in store.proposals.values()
        if p.team_id == resolved_team_id
        and p.status == ProposalStatus.NEW
        and (not project_id or p.project_id == project_id)
    ]
    return {
        "columns": {
            "ideas": [_proposal_payload(p) for p in sorted(proposals, key=lambda x: x.created_at, reverse=True)],
            "drafts": [_post_payload(p) for p in posts if p.status == PostStatus.DRAFT and p.review_status in ("draft", "rejected")],
            "review": [_post_payload(p) for p in posts if p.review_status == "review"],
            "scheduled": [_post_payload(p) for p in posts if p.status == PostStatus.SCHEDULED],
            "published": [_post_payload(p) for p in posts if p.status == PostStatus.PUBLISHED],
        }
    }


@router.get("/stats")
async def get_team_stats(
    team_id: str | None = None,
    project_id: str | None = None,
    user: User = Depends(get_current_user),
) -> Any:
    resolved_team_id = _resolve_team_id(user, team_id)
    if project_id:
        project = require_project_access(user, project_id)
        if project.team_id != resolved_team_id:
            raise HTTPException(400, "Project does not belong to team")

    posts = [
        p for p in store.posts.values()
        if p.team_id == resolved_team_id and (not project_id or p.project_id == project_id)
    ]
    proposals = [
        p for p in store.proposals.values()
        if p.team_id == resolved_team_id and (not project_id or p.project_id == project_id)
    ]
    by_status = Counter(p.status.value for p in posts)
    by_review = Counter(p.review_status for p in posts)
    proposal_statuses = Counter(p.status.value for p in proposals)
    contributions: dict[str, dict[str, Any]] = defaultdict(lambda: {"posts": 0, "proposals": 0, "name": "Unknown"})
    for post in posts:
        if post.created_by_user_id:
            creator = store.users.get(post.created_by_user_id)
            contributions[post.created_by_user_id]["posts"] += 1
            contributions[post.created_by_user_id]["name"] = creator.name if creator else "Unknown"
    for proposal in proposals:
        creator = store.users.get(proposal.author_user_id)
        contributions[proposal.author_user_id]["proposals"] += 1
        contributions[proposal.author_user_id]["name"] = creator.name if creator else "Unknown"
    return {
        "posts_total": len(posts),
        "proposals_total": len(proposals),
        "members_total": len([m for m in store.team_memberships.values() if m.team_id == resolved_team_id]),
        "by_status": dict(by_status),
        "by_review": dict(by_review),
        "proposal_statuses": dict(proposal_statuses),
        "contributions": [
            {"user_id": user_id, **data}
            for user_id, data in sorted(contributions.items(), key=lambda item: item[1]["posts"] + item[1]["proposals"], reverse=True)
        ],
    }


@router.post("/posts/{post_id}/review")
async def review_post(
    post_id: str,
    req: ReviewActionRequest,
    user: User = Depends(get_current_user),
) -> Any:
    post = ensure_post_write(user, post_id)
    action = req.action
    if action == "submit":
        post.review_status = PostReviewStatus.REVIEW.value
    elif action == "approve":
        if post.team_id:
            require_team_role(user, post.team_id, {TeamRole.ADMIN})
        post.review_status = PostReviewStatus.APPROVED.value
        if post.status == PostStatus.DRAFT:
            post.status = PostStatus.SCHEDULED
    elif action == "reject":
        if post.team_id:
            require_team_role(user, post.team_id, {TeamRole.ADMIN})
        post.review_status = PostReviewStatus.REJECTED.value
        post.status = PostStatus.DRAFT
    else:
        raise HTTPException(400, "Unknown review action")
    await _log_activity(user, f"{action}_post", post.id, req.comment)
    await store.save_async()
    return post.model_dump()


@router.post("/approve")
async def approve_or_reject(req: ApprovalRequest, user: User = Depends(get_current_user)) -> Any:
    post = ensure_post_write(user, req.post_id)
    if post.team_id:
        require_team_role(user, post.team_id, {TeamRole.ADMIN})
    if req.action == "approve":
        post.review_status = PostReviewStatus.APPROVED.value
        post.status = PostStatus.SCHEDULED
        await _log_activity(user, "approved_post", req.post_id, req.comment)
        await store.save_async()
        return {"ok": True, "status": "scheduled"}
    if req.action == "reject":
        post.review_status = PostReviewStatus.REJECTED.value
        post.status = PostStatus.DRAFT
        await _log_activity(user, "rejected_post", req.post_id, req.comment)
        await store.save_async()
        return {"ok": True, "status": "draft"}
    raise HTTPException(400, "action must be 'approve' or 'reject'")


@router.get("/comments/{post_id}")
async def get_comments(post_id: str, user: User = Depends(get_current_user)) -> Any:
    ensure_post_access(user, post_id)
    comments = [c.model_dump() for c in store.post_comments.values() if c.post_id == post_id]
    comments.sort(key=lambda c: c["created_at"])
    return {"comments": comments}


@router.post("/comments/{post_id}")
async def add_comment(
    post_id: str,
    text: str = "",
    user: User = Depends(get_current_user),
) -> Any:
    ensure_post_access(user, post_id)
    comment = PostComment(
        id=_new_id(),
        post_id=post_id,
        author_id=user.id,
        author_name=user.name,
        text=text,
    )
    store.post_comments[comment.id] = comment
    await store.save_async()
    return comment.model_dump()


@router.delete("/comments/{comment_id}")
async def delete_comment(comment_id: str, user: User = Depends(get_current_user)) -> Any:
    comment = store.post_comments.get(comment_id)
    if not comment:
        raise HTTPException(404, "Comment not found")
    ensure_post_write(user, comment.post_id)
    store.post_comments.pop(comment_id)
    await store.save_async()
    return {"ok": True}


@router.get("/activity")
async def get_activity(
    team_id: str | None = None,
    limit: int = Query(50, le=200),
    user: User = Depends(get_current_user),
) -> Any:
    resolved_team_id = _resolve_team_id(user, team_id)
    entries = []
    team_target_ids = {resolved_team_id}
    team_target_ids.update(p.id for p in store.projects.values() if p.team_id == resolved_team_id)
    team_target_ids.update(p.id for p in store.proposals.values() if p.team_id == resolved_team_id)
    team_target_ids.update(p.id for p in store.posts.values() if p.team_id == resolved_team_id)
    team_target_ids.update(m.id for m in store.team_memberships.values() if m.team_id == resolved_team_id)
    team_target_ids.update(i.id for i in store.team_invites.values() if i.team_id == resolved_team_id)
    for activity in reversed(store.activity_log):
        if activity.target_id in team_target_ids or activity.user_id == user.id:
            entries.append(activity.model_dump())
        if len(entries) >= limit:
            break
    return {"activity": entries}
