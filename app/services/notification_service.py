from __future__ import annotations

"""Notification service — logs notifications for MVP.

In production, this would send push notifications via Expo/FCM/APNs.
For MVP, we just log and store them in memory.
"""

import logging
import uuid
from collections import deque
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.models.enums import NotificationType

logger = logging.getLogger(__name__)

MAX_NOTIFICATIONS = 500


class Notification(BaseModel):
    id: str
    title: str
    body: str
    type: NotificationType
    post_id: str | None = None
    read: bool = False
    created_at: datetime = Field(default_factory=datetime.now)


# Bounded in-memory storage — oldest notifications evicted automatically
_notifications: deque[Notification] = deque(maxlen=MAX_NOTIFICATIONS)


def _send(
    title: str, body: str, ntype: NotificationType, post_id: str | None = None
) -> Notification:
    n = Notification(
        id=f"notif-{uuid.uuid4().hex[:8]}",
        title=title,
        body=body,
        type=ntype,
        post_id=post_id,
    )
    _notifications.append(n)
    logger.info("NOTIFICATION: %s — %s", n.title, n.body)
    return n


def send_scheduled_reminder(post_id: str, minutes_before: int = 15) -> Notification:
    return _send(
        "Напоминание о публикации",
        f"Пост {post_id} будет опубликован через {minutes_before} мин.",
        NotificationType.SCHEDULED_REMINDER,
        post_id,
    )


def send_publish_success(post_id: str, platforms: list[str]) -> Notification:
    return _send(
        "Пост опубликован!",
        f"Пост {post_id} успешно опубликован в {', '.join(platforms)}",
        NotificationType.PUBLISH_SUCCESS,
        post_id,
    )


def send_publish_error(post_id: str, error: str) -> Notification:
    return _send(
        "Ошибка публикации",
        f"Не удалось опубликовать пост {post_id}: {error}",
        NotificationType.PUBLISH_ERROR,
        post_id,
    )


def send_weekly_report(stats: dict[str, Any]) -> Notification:
    return _send(
        "Еженедельный отчёт",
        f"На этой неделе: {stats.get('total_posts', 0)} постов, "
        f"{stats.get('total_likes', 0)} лайков",
        NotificationType.WEEKLY_REPORT,
    )


def list_notifications(unread_only: bool = False) -> list[Notification]:
    """List all notifications."""
    if unread_only:
        return [n for n in _notifications if not n.read]
    return list(reversed(_notifications))


def mark_read(notification_id: str) -> bool:
    """Mark a notification as read."""
    for n in _notifications:
        if n.id == notification_id:
            n.read = True
            return True
    return False


def mark_all_read() -> int:
    """Mark all notifications as read. Returns count."""
    count = 0
    for n in _notifications:
        if not n.read:
            n.read = True
            count += 1
    return count
