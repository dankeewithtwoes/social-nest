"""AI Image Generation — create images from text prompts (mock/stub)."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException

from app.models.features import GenerateImageRequest, GeneratedImage, ImageSize, ImageStyle
from app.store.store import store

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


@router.post("/generate")
async def generate_image(req: GenerateImageRequest):
    """Generate an image from a text prompt (mock — returns placeholder)."""
    w, h = _SIZE_PIXELS.get(req.size, (1080, 1080))
    url_template = _MOCK_IMAGES.get(req.style, _MOCK_IMAGES[ImageStyle.PHOTO])
    url = url_template.format(w=w, h=h)

    img = GeneratedImage(
        id=uuid.uuid4().hex[:12],
        prompt=req.prompt,
        style=req.style,
        size=req.size,
        url=url,
    )
    store.generated_images[img.id] = img
    store.save()
    return {
        "image": img.model_dump(),
        "note": "Mock: in production, this will use DALL-E 3 or Kandinsky API",
    }


@router.get("/history")
async def list_generated_images(limit: int = 20):
    images = sorted(store.generated_images.values(), key=lambda i: i.created_at, reverse=True)
    return {"images": [i.model_dump() for i in images[:limit]]}


@router.get("/{image_id}")
async def get_image(image_id: str):
    img = store.generated_images.get(image_id)
    if not img:
        raise HTTPException(404, "Image not found")
    return img.model_dump()


@router.delete("/{image_id}")
async def delete_image(image_id: str):
    if image_id not in store.generated_images:
        raise HTTPException(404, "Image not found")
    store.generated_images.pop(image_id)
    store.save()
    return {"ok": True}


@router.get("/styles/list")
async def list_styles():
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
