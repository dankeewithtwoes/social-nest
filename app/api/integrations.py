"""Integrations (Zapier/Make/n8n) — webhook management."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, HTTPException

from app.models.features import CreateWebhookRequest, Webhook, WebhookEvent, WebhookLog
from app.store.store import store

router = APIRouter(prefix="/integrations", tags=["integrations"])


@router.get("/webhooks")
async def list_webhooks():
    hooks = sorted(store.webhooks.values(), key=lambda w: w.created_at, reverse=True)
    return {"webhooks": [w.model_dump() for w in hooks]}


@router.post("/webhooks")
async def create_webhook(req: CreateWebhookRequest):
    webhook = Webhook(
        id=uuid.uuid4().hex[:12],
        name=req.name,
        url=req.url,
        events=req.events,
        secret=uuid.uuid4().hex,
    )
    store.webhooks[webhook.id] = webhook
    store.save()
    return webhook.model_dump()


@router.get("/webhooks/{webhook_id}")
async def get_webhook(webhook_id: str):
    wh = store.webhooks.get(webhook_id)
    if not wh:
        raise HTTPException(404, "Webhook not found")
    return wh.model_dump()


@router.patch("/webhooks/{webhook_id}")
async def update_webhook(
    webhook_id: str,
    name: Optional[str] = None,
    url: Optional[str] = None,
    events: Optional[list[WebhookEvent]] = None,
    active: Optional[bool] = None,
):
    wh = store.webhooks.get(webhook_id)
    if not wh:
        raise HTTPException(404, "Webhook not found")
    if name is not None:
        wh.name = name
    if url is not None:
        wh.url = url
    if events is not None:
        wh.events = events
    if active is not None:
        wh.active = active
    store.save()
    return wh.model_dump()


@router.delete("/webhooks/{webhook_id}")
async def delete_webhook(webhook_id: str):
    if webhook_id not in store.webhooks:
        raise HTTPException(404, "Webhook not found")
    store.webhooks.pop(webhook_id)
    store.save()
    return {"ok": True}


@router.post("/webhooks/{webhook_id}/test")
async def test_webhook(webhook_id: str):
    """Send a test payload to the webhook URL (mock)."""
    wh = store.webhooks.get(webhook_id)
    if not wh:
        raise HTTPException(404, "Webhook not found")

    wh.last_triggered_at = datetime.now()
    wh.trigger_count += 1
    store.save()

    return {
        "ok": True,
        "webhook_id": wh.id,
        "url": wh.url,
        "test_payload": {
            "event": "test",
            "timestamp": datetime.now().isoformat(),
            "data": {"message": "This is a test webhook delivery from Social Post Manager"},
        },
        "note": "Stub: in production, this will make a real HTTP POST to the webhook URL",
    }


@router.get("/available")
async def list_available_integrations():
    """List available integration platforms."""
    return {
        "integrations": [
            {
                "id": "zapier",
                "name": "Zapier",
                "description": "Connect with 6,000+ apps",
                "status": "available",
                "setup_type": "webhook",
            },
            {
                "id": "make",
                "name": "Make (Integromat)",
                "description": "Visual automation platform",
                "status": "available",
                "setup_type": "webhook",
            },
            {
                "id": "n8n",
                "name": "n8n",
                "description": "Self-hosted workflow automation",
                "status": "available",
                "setup_type": "webhook",
            },
            {
                "id": "amocrm",
                "name": "AmoCRM",
                "description": "CRM integration",
                "status": "planned",
                "setup_type": "oauth",
            },
            {
                "id": "bitrix24",
                "name": "Bitrix24",
                "description": "CRM & project management",
                "status": "planned",
                "setup_type": "oauth",
            },
            {
                "id": "google_sheets",
                "name": "Google Sheets",
                "description": "Sync posts with spreadsheets",
                "status": "planned",
                "setup_type": "oauth",
            },
        ],
        "events": [e.value for e in WebhookEvent],
    }
