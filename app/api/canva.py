from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.config import CANVA_MOCK
from app.models.canva import (
    CanvaCreateRequest,
    CanvaDesign,
    CanvaExportRequest,
    CanvaImportRequest,
    CanvaPreset,
)
from app.services import canva_service

router = APIRouter(prefix="/canva", tags=["Canva"])


# ── Connection status & OAuth ─────────────────────────────────


@router.get("/status")
async def canva_status() -> Any:
    """Get Canva connection status."""
    return canva_service.get_status()


@router.get("/auth-url")
async def get_auth_url() -> Any:
    """Generate Canva OAuth 2.0 authorization URL.

    Frontend redirects user to this URL to connect their Canva account.
    """
    if CANVA_MOCK:
        raise HTTPException(400, "Canva в mock-режиме. Установи CANVA_MOCK=false и укажи CLIENT_ID/SECRET.")
    return await asyncio.to_thread(canva_service.get_auth_url)


@router.post("/exchange-code")
async def exchange_code(payload: dict[str, Any]) -> Any:
    """Exchange OAuth authorization code for tokens."""
    code = payload.get("code")
    state = payload.get("state")
    if not code or not state:
        raise HTTPException(400, "code and state are required")
    result = await canva_service.exchange_code(code, state)
    if not result.get("ok"):
        raise HTTPException(400, result.get("detail", "Exchange failed"))
    return result


@router.post("/disconnect")
async def disconnect_canva() -> Any:
    """Disconnect Canva account."""
    await asyncio.to_thread(canva_service.disconnect)
    return {"ok": True}


# ── Presets ───────────────────────────────────────────────────


@router.get("/presets", response_model=list[CanvaPreset])
async def list_presets() -> Any:
    """List available Canva size presets for each platform."""
    return canva_service.get_presets()


# ── Designs CRUD ──────────────────────────────────────────────


@router.post("/designs", response_model=CanvaDesign, status_code=201)
async def create_design(req: CanvaCreateRequest) -> Any:
    """Create a new Canva design.

    Works in both mock and real modes.
    In real mode, creates a design via Canva Connect API.
    """
    return await canva_service.create_design(req)


@router.get("/designs", response_model=list[CanvaDesign])
async def list_designs(limit: int = Query(50, ge=1, le=100)) -> Any:
    """List user's Canva designs."""
    return await canva_service.list_designs(limit)


@router.get("/designs/{design_id}", response_model=CanvaDesign)
async def get_design(design_id: str) -> Any:
    """Get a specific Canva design."""
    design = await canva_service.get_design(design_id)
    if not design:
        raise HTTPException(404, "Design not found")
    return design


@router.delete("/designs/{design_id}")
async def delete_design(design_id: str) -> Any:
    """Delete a design from local storage."""
    if not await canva_service.delete_design(design_id):
        raise HTTPException(404, "Design not found")
    return {"ok": True}


# ── Export ────────────────────────────────────────────────────


@router.post("/export")
async def export_design(req: CanvaExportRequest) -> Any:
    """Export a Canva design to PNG/JPG/PDF.

    In real mode, triggers Canva export job and polls for result.
    In mock mode, returns a placeholder URL.
    """
    result = await canva_service.export_design(req)
    if not result:
        raise HTTPException(404, "Design not found")
    if not result.get("ok"):
        raise HTTPException(500, result.get("detail", "Export failed"))
    return result


# ── Import to post ────────────────────────────────────────────


@router.post("/import")
async def import_to_post(req: CanvaImportRequest) -> Any:
    """Attach a Canva design to a post."""
    if not req.post_id:
        raise HTTPException(400, "post_id is required")
    imported = await asyncio.to_thread(
        canva_service.import_design_to_post,
        req.design_id,
        req.post_id,
    )
    if not imported:
        raise HTTPException(404, "Design or post not found")
    return {"status": "ok"}


# ── Mock data ─────────────────────────────────────────────────


@router.post("/generate-mock")
async def generate_mock_designs(count: int = 5) -> Any:
    """Generate sample Canva designs for demo purposes."""
    designs = await asyncio.to_thread(canva_service.generate_mock_designs, count)
    return {"created": len(designs), "designs": designs}
