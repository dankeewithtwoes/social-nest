"""Watermark — auto-apply logo/text watermarks to images (stub)."""
from __future__ import annotations

import uuid
from typing import Optional

from fastapi import APIRouter, HTTPException

from app.models.features import (
    ApplyWatermarkRequest, CreateWatermarkRequest, WatermarkPreset,
)
from app.store.store import store

router = APIRouter(prefix="/watermark", tags=["watermark"])


@router.get("/presets")
async def list_presets():
    presets = sorted(store.watermark_presets.values(), key=lambda p: p.created_at, reverse=True)
    return {"presets": [p.model_dump() for p in presets]}


@router.post("/presets")
async def create_preset(req: CreateWatermarkRequest):
    preset = WatermarkPreset(
        id=uuid.uuid4().hex[:12],
        name=req.name,
        type=req.type,
        text=req.text,
        logo_url=req.logo_url,
        position=req.position,
        opacity=req.opacity,
        scale=req.scale,
    )
    store.watermark_presets[preset.id] = preset
    store.save()
    return preset.model_dump()


@router.get("/presets/{preset_id}")
async def get_preset(preset_id: str):
    preset = store.watermark_presets.get(preset_id)
    if not preset:
        raise HTTPException(404, "Preset not found")
    return preset.model_dump()


@router.delete("/presets/{preset_id}")
async def delete_preset(preset_id: str):
    if preset_id not in store.watermark_presets:
        raise HTTPException(404, "Preset not found")
    store.watermark_presets.pop(preset_id)
    store.save()
    return {"ok": True}


@router.post("/apply")
async def apply_watermark(req: ApplyWatermarkRequest):
    """Apply watermark to an image (stub — returns original URL with note)."""
    preset = store.watermark_presets.get(req.preset_id)
    if not preset:
        raise HTTPException(404, "Watermark preset not found")

    return {
        "original_url": req.image_url,
        "watermarked_url": req.image_url,  # stub: same URL
        "preset_applied": preset.name,
        "note": "Stub: in production, Pillow/PIL will apply the watermark server-side",
    }


@router.post("/apply-batch")
async def apply_watermark_batch(image_urls: list[str], preset_id: str):
    """Apply watermark to multiple images (stub)."""
    preset = store.watermark_presets.get(preset_id)
    if not preset:
        raise HTTPException(404, "Watermark preset not found")

    results = [
        {"original_url": url, "watermarked_url": url, "status": "stub"}
        for url in image_urls
    ]
    return {
        "results": results,
        "preset_applied": preset.name,
        "note": "Stub: batch watermark processing will use Pillow in production",
    }
