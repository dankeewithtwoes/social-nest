"""Webhook integrations for Zapier, Make, n8n, and custom receivers."""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from datetime import datetime
from typing import Any
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException
from httpx import HTTPError

from app.models.features import CreateWebhookRequest, Webhook, WebhookEvent
from app.services.http_client import get_http_client
from app.store.store import store

router = APIRouter(prefix="/integrations", tags=["integrations"])


def _validate_webhook_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise HTTPException(400, "Webhook URL must be an http(s) URL")


def _signature(secret: str, payload: dict[str, Any]) -> str:
    body = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()


@router.get("/webhooks")
async def list_webhooks() -> dict[str, Any]:
    hooks = sorted(store.webhooks.values(), key=lambda webhook: webhook.created_at, reverse=True)
    return {"webhooks": [webhook.model_dump() for webhook in hooks]}


@router.post("/webhooks")
async def create_webhook(req: CreateWebhookRequest) -> dict[str, Any]:
    _validate_webhook_url(req.url)
    webhook = Webhook(
        id=uuid.uuid4().hex[:12],
        name=req.name,
        url=req.url,
        events=req.events,
        secret=uuid.uuid4().hex,
    )
    store.webhooks[webhook.id] = webhook
    await store.save_async()
    return webhook.model_dump()


@router.get("/webhooks/{webhook_id}")
async def get_webhook(webhook_id: str) -> dict[str, Any]:
    webhook = store.webhooks.get(webhook_id)
    if not webhook:
        raise HTTPException(404, "Webhook not found")
    return webhook.model_dump()


@router.patch("/webhooks/{webhook_id}")
async def update_webhook(
    webhook_id: str,
    name: str | None = None,
    url: str | None = None,
    events: list[WebhookEvent] | None = None,
    active: bool | None = None,
) -> dict[str, Any]:
    webhook = store.webhooks.get(webhook_id)
    if not webhook:
        raise HTTPException(404, "Webhook not found")
    if name is not None:
        webhook.name = name
    if url is not None:
        _validate_webhook_url(url)
        webhook.url = url
    if events is not None:
        webhook.events = events
    if active is not None:
        webhook.active = active
    await store.save_async()
    return webhook.model_dump()


@router.delete("/webhooks/{webhook_id}")
async def delete_webhook(webhook_id: str) -> dict[str, Any]:
    if webhook_id not in store.webhooks:
        raise HTTPException(404, "Webhook not found")
    store.webhooks.pop(webhook_id)
    await store.save_async()
    return {"ok": True}


@router.post("/webhooks/{webhook_id}/test")
async def test_webhook(webhook_id: str) -> dict[str, Any]:
    """Deliver a real signed test payload to the webhook URL."""
    webhook = store.webhooks.get(webhook_id)
    if not webhook:
        raise HTTPException(404, "Webhook not found")
    if not webhook.active:
        raise HTTPException(409, "Webhook is disabled")
    _validate_webhook_url(webhook.url)

    payload = {
        "event": "test",
        "timestamp": datetime.now().isoformat(),
        "webhook_id": webhook.id,
        "data": {
            "message": "This is a test webhook delivery from Social Nest",
            "source": "social_nest",
        },
    }
    secret = webhook.secret or ""
    headers = {
        "Content-Type": "application/json",
        "X-Social-Nest-Event": "test",
        "X-Social-Nest-Signature": _signature(secret, payload),
    }

    try:
        response = await get_http_client().post(webhook.url, json=payload, headers=headers)
    except HTTPError as exc:
        raise HTTPException(502, f"Webhook delivery failed: {exc}") from exc

    webhook.last_triggered_at = datetime.now()
    webhook.trigger_count += 1
    await store.save_async()

    return {
        "ok": 200 <= response.status_code < 300,
        "webhook_id": webhook.id,
        "url": webhook.url,
        "test_payload": payload,
        "delivery": {
            "status_code": response.status_code,
            "response_body": response.text[:500],
        },
    }


@router.get("/available")
async def list_available_integrations() -> dict[str, Any]:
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
                "name": "Make",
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
                "description": "CRM integration requires OAuth app credentials",
                "status": "requires_service_credentials",
                "setup_type": "oauth",
            },
            {
                "id": "bitrix24",
                "name": "Bitrix24",
                "description": "CRM integration requires Bitrix24 OAuth credentials",
                "status": "requires_service_credentials",
                "setup_type": "oauth",
            },
            {
                "id": "google_sheets",
                "name": "Google Sheets",
                "description": "Spreadsheet sync requires Google OAuth credentials",
                "status": "requires_service_credentials",
                "setup_type": "oauth",
            },
        ],
        "events": [event.value for event in WebhookEvent],
    }
