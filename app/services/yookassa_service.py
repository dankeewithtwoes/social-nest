"""Mock-friendly YooKassa checkout service."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from app.models.billing import Plan
from app.store.store import store


def is_mock() -> bool:
    """Return whether local mock checkout is enabled."""
    return True


async def create_checkout(
    workspace_id: str,
    plan: Plan,
    user_id: str,
    email: str,
) -> dict[str, Any]:
    """Create a mock checkout session for a paid plan."""
    payment_id = f"pay_{uuid.uuid4().hex[:16]}"
    store.billing_payments[payment_id] = {
        "id": payment_id,
        "workspace_id": workspace_id,
        "plan": plan.value,
        "user_id": user_id,
        "email": email,
        "status": "pending",
        "created_at": datetime.now().isoformat(),
    }
    await store.save_async()
    return {
        "payment_id": payment_id,
        "status": "pending",
        "confirmation_url": f"/api/v1/billing/mock-confirm/{payment_id}",
    }


async def apply_successful_payment(
    payment_id: str,
    *,
    payment_method_id: str | None = None,
) -> dict[str, Any] | None:
    """Mark a mock payment as succeeded and upgrade the workspace."""
    payment = store.billing_payments.get(payment_id)
    if payment is None:
        return None
    payment["status"] = "succeeded"
    payment["payment_method_id"] = payment_method_id
    payment["succeeded_at"] = datetime.now().isoformat()
    workspace_id = str(payment["workspace_id"])
    team = store.teams.get(workspace_id)
    if team is not None:
        team.plan = str(payment["plan"])
        team.updated_at = datetime.now()
    await store.save_async()
    return payment


async def handle_webhook(event: dict[str, Any]) -> dict[str, Any] | None:
    """Handle a YooKassa-like webhook payload."""
    obj = event.get("object") if isinstance(event, dict) else None
    payment_id = obj.get("id") if isinstance(obj, dict) else event.get("payment_id")
    if not payment_id:
        return None
    return await apply_successful_payment(str(payment_id))
