"""AI Image Generation — create images from text prompts.

Uses HuggingFace Inference API (FLUX.1-schnell) when HF_API_TOKEN is set.
Falls back to placeholder images in mock mode.
"""
from __future__ import annotations

import logging
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.config import AI_MOCK, BASE_DIR
from app.models.features import GeneratedImage, GenerateImageRequest, ImageSize, ImageStyle
from app.store.store import get_store, store

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/ai-images", tags=["ai-images"])

# Mock image URLs by style (placeholder images)
_MOCK_IMAGES = {
    ImageStyle.PHOTO: "https://placehold.co/{w}x{h}/4F46E5/white?text=AI+Photo",
    ImageStyle.ILLUSTRATION: "https://placehold.co/{w}x{h}/E4405F/white?text=AI+Illustration",
    ImageStyle.MINIMALIST: "https://placehold.co/{w}x{h}/10B981/white?text=AI+Minimal",
    ImageStyle.ABSTRACT: "https://placehold.co/{w}x{h}/F59E0B/white?text=AI+Abstract",
    ImageStyle.CARTOON: "https://placehold.co/{w}x{h}/8B5CF6/white?text=AI+Cartoon",
}

_SIZE_PIXELS = {
    ImageSize.SQUARE: (1080, 1080),
    ImageSize.LANDSCAPE: (1920, 1080),
    ImageSize.PORTRAIT: (1080, 1920),
    ImageSize.INSTAGRAM: (1080, 1350),
}

_STYLE_PROMPTS = {
    ImageStyle.PHOTO: "realistic photography, high quality, professional photo",
    ImageStyle.ILLUSTRATION: "digital illustration, artistic, vibrant colors",
    ImageStyle.MINIMALIST: "minimalist design, clean, simple shapes, white space",
    ImageStyle.ABSTRACT: "abstract art, geometric shapes, colorful, modern",
    ImageStyle.CARTOON: "cartoon style, fun, colorful, playful illustration",
}

# Directory for generated images
_IMAGES_DIR = BASE_DIR / "data" / "ai_images"
_IMAGES_DIR.mkdir(parents=True, exist_ok=True)


async def _generate_with_hf(prompt: str, style: ImageStyle, w: int, h: int) -> str | None:
    """Generate image using HuggingFace Inference API. Returns local file path or None."""
    hf_token = get_store().get_ai_token("hf_api_token")
    if not hf_token:
        return None
    try:
        import httpx
        style_suffix = _STYLE_PROMPTS.get(style, "")
        full_prompt = f"{prompt}, {style_suffix}"

        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(
                "https://router.huggingface.co/hf-inference/models/black-forest-labs/FLUX.1-schnell",
                headers={"Authorization": f"Bearer {hf_token}"},
                json={
                    "inputs": full_prompt,
                    "parameters": {"width": min(w, 1024), "height": min(h, 1024)},
                },
            )
            if resp.status_code == 200 and resp.headers.get("content-type", "").startswith("image/"):
                filename = f"{uuid.uuid4().hex[:12]}.png"
                filepath = _IMAGES_DIR / filename
                filepath.write_bytes(resp.content)
                return f"/api/v1/ai-images/file/{filename}"
            else:
                logger.error(f"HF image API error: {resp.status_code} {resp.text[:200]}")
                return None
    except Exception as e:
        logger.error(f"HF image generation error: {e}")
        return None


@router.post("/generate")
async def generate_image(req: GenerateImageRequest) -> Any:
    """Generate an image from a text prompt."""
    w, h = _SIZE_PIXELS.get(req.size, (1080, 1080))

    url = None
    note = None

    if not AI_MOCK and get_store().get_ai_token("hf_api_token"):
        url = await _generate_with_hf(req.prompt, req.style, w, h)
        if url:
            note = "Generated with FLUX.1-schnell via HuggingFace"

    if not url:
        url_template = _MOCK_IMAGES.get(req.style, _MOCK_IMAGES[ImageStyle.PHOTO])
        url = url_template.format(w=w, h=h)
        note = "Mock placeholder — set HF_API_TOKEN for real image generation"

    img = GeneratedImage(
        id=uuid.uuid4().hex[:12],
        prompt=req.prompt,
        style=req.style,
        size=req.size,
        url=url,
    )
    store.generated_images[img.id] = img
    store.save()
    return {"image": img.model_dump(), "note": note}


@router.get("/file/{filename}")
async def serve_generated_image(filename: str) -> Any:
    """Serve a locally generated image file."""
    filepath = _IMAGES_DIR / filename
    if not filepath.exists() or not filepath.is_file():
        raise HTTPException(404, "Image file not found")
    return FileResponse(str(filepath), media_type="image/png")


@router.get("/history")
async def list_generated_images(limit: int = 20) -> Any:
    images = sorted(store.generated_images.values(), key=lambda i: i.created_at, reverse=True)
    return {"images": [i.model_dump() for i in images[:limit]]}


@router.get("/{image_id}")
async def get_image(image_id: str) -> Any:
    img = store.generated_images.get(image_id)
    if not img:
        raise HTTPException(404, "Image not found")
    return img.model_dump()


@router.delete("/{image_id}")
async def delete_image(image_id: str) -> Any:
    if image_id not in store.generated_images:
        raise HTTPException(404, "Image not found")
    store.generated_images.pop(image_id)
    store.save()
    return {"ok": True}


@router.get("/styles/list")
async def list_styles() -> Any:
    return {
        "styles": [
            {"id": s.value, "name": s.value.capitalize(), "description": f"Generate {s.value}-style images"}
            for s in ImageStyle
        ],
        "sizes": [
            {"id": s.value, "label": s.value, "pixels": f"{_SIZE_PIXELS[s][0]}x{_SIZE_PIXELS[s][1]}"}
            for s in ImageSize
        ],
    }
