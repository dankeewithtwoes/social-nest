from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from app.services import notification_service

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("")
async def list_notifications(unread_only: bool = False) -> Any:
    """List all notifications."""
    return notification_service.list_notifications(unread_only)


@router.post("/{notification_id}/read")
async def mark_read(notification_id: str) -> Any:
    """Mark a notification as read."""
    if not notification_service.mark_read(notification_id):
        raise HTTPException(404, "Notification not found")
    return {"status": "ok"}


@router.post("/read-all")
async def mark_all_read() -> Any:
    """Mark all notifications as read."""
    count = notification_service.mark_all_read()
    return {"marked_read": count}
