"""Watermark presets and server-side image watermarking."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from httpx import HTTPError

import app.api.media as media_api
from app.models.features import ApplyWatermarkRequest, CreateWatermarkRequest, WatermarkPreset
from app.services.image_processing import (
    apply_logo_watermark,
    apply_text_watermark,
    load_image,
    save_png_artifact,
)
from app.store.store import store

router = APIRouter(prefix="/watermark", tags=["watermark"])


@router.get("/presets")
async def list_presets() -> dict[str, Any]:
    presets = sorted(
        store.watermark_presets.values(),
        key=lambda preset: preset.created_at,
        reverse=True,
    )
    return {"presets": [preset.model_dump() for preset in presets]}


@router.post("/presets")
async def create_preset(req: CreateWatermarkRequest) -> dict[str, Any]:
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
    await store.save_async()
    return preset.model_dump()


@router.get("/presets/{preset_id}")
async def get_preset(preset_id: str) -> dict[str, Any]:
    preset = store.watermark_presets.get(preset_id)
    if not preset:
        raise HTTPException(404, "Preset not found")
    return preset.model_dump()


@router.delete("/presets/{preset_id}")
async def delete_preset(preset_id: str) -> dict[str, Any]:
    if preset_id not in store.watermark_presets:
        raise HTTPException(404, "Preset not found")
    store.watermark_presets.pop(preset_id)
    await store.save_async()
    return {"ok": True}


@router.post("/apply")
async def apply_watermark(req: ApplyWatermarkRequest) -> dict[str, Any]:
    """Apply a configured watermark and return a new served media URL."""
    preset = store.watermark_presets.get(req.preset_id)
    if not preset:
        raise HTTPException(404, "Watermark preset not found")

    try:
        image = await load_image(req.image_url, media_api.UPLOAD_DIR)
        if preset.type == "logo":
            if not preset.logo_url:
                raise HTTPException(400, "Logo watermark requires logo_url")
            image = await apply_logo_watermark(
                image,
                logo_url=preset.logo_url,
                upload_dir=media_api.UPLOAD_DIR,
                position=preset.position.value,
                opacity=preset.opacity,
                scale=preset.scale,
            )
        else:
            image = await apply_text_watermark(
                image,
                text=preset.text or preset.name,
                position=preset.position.value,
                opacity=preset.opacity,
                scale=preset.scale,
            )
        output_url = await save_png_artifact(
            image,
            media_api.UPLOAD_DIR,
            prefix="watermark",
        )
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except (ValueError, HTTPError) as exc:
        raise HTTPException(400, str(exc)) from exc

    return {
        "original_url": req.image_url,
        "watermarked_url": output_url,
        "preset_applied": preset.name,
        "operations_applied": ["watermark"],
    }


@router.post("/apply-batch")
async def apply_watermark_batch(image_urls: list[str], preset_id: str) -> dict[str, Any]:
    """Apply a watermark preset to multiple images."""
    preset = store.watermark_presets.get(preset_id)
    if not preset:
        raise HTTPException(404, "Watermark preset not found")

    results: list[dict[str, Any]] = []
    for image_url in image_urls:
        try:
            applied = await apply_watermark(
                ApplyWatermarkRequest(image_url=image_url, preset_id=preset_id)
            )
            results.append(
                {
                    "original_url": image_url,
                    "watermarked_url": applied["watermarked_url"],
                    "status": "ok",
                }
            )
        except HTTPException as exc:
            results.append(
                {
                    "original_url": image_url,
                    "watermarked_url": None,
                    "status": "error",
                    "error": exc.detail,
                }
            )

    return {"results": results, "preset_applied": preset.name}
