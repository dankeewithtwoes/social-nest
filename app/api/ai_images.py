"""AI image assets generated through Hugging Face or local rendering.

Hugging Face FLUX is used for real image generation when configured. OpenRouter
can still enrich fallback prompts, and local rendering keeps the endpoint usable
when external AI providers are unavailable.
"""

from __future__ import annotations

import asyncio
import html
import logging
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.config import AI_MOCK, BASE_DIR
from app.constants.ai_setting_presets import (
    build_ai_settings_prompt_block,
    build_selected_ai_setting_instructions,
)
from app.constants.huggingface_models import (
    HF_IMAGE_ENDPOINT,
    HF_IMAGE_GENERATION_MODEL,
    HF_IMAGE_PROVIDER,
)
from app.models.features import GeneratedImage, GenerateImageRequest, ImageSize, ImageStyle
from app.services.ai_http import ai_request
from app.store.store import get_store, store

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/ai-images", tags=["ai-images"])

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

_HF_MAX_DIMENSION = 1024
_HF_IMAGE_CONTENT_TYPES = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
}


def _bounded_hf_dimension(value: int) -> int:
    """Clamp requested HF dimensions to provider-friendly values."""
    return max(256, min(_HF_MAX_DIMENSION, int(value)))


def _image_extension_from_content_type(content_type: str | None) -> str:
    """Return a safe image extension for an HF response content type."""
    normalized = (content_type or "").split(";")[0].strip().lower()
    return _HF_IMAGE_CONTENT_TYPES.get(normalized, ".png")


async def _save_generated_image_bytes(image_bytes: bytes, extension: str) -> str:
    """Persist generated image bytes and return the public API URL."""
    safe_extension = extension if extension in _HF_IMAGE_CONTENT_TYPES.values() else ".png"
    filename = f"{uuid.uuid4().hex[:12]}{safe_extension}"
    filepath = _IMAGES_DIR / filename
    await asyncio.to_thread(filepath.write_bytes, image_bytes)
    return f"/api/v1/ai-images/file/{filename}"


def _wrap_svg_text(text: str, *, max_chars: int, max_lines: int) -> list[str]:
    """Split text into short SVG-safe lines."""
    words = text.strip().split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) <= max_chars:
            current = candidate
            continue
        if current:
            lines.append(current)
        current = word[:max_chars]
        if len(lines) >= max_lines:
            break
    if current and len(lines) < max_lines:
        lines.append(current)
    return lines[:max_lines] or ["Social Nest"]


def _render_local_svg_card(prompt: str, style: ImageStyle, w: int, h: int) -> str:
    """Render a deterministic local SVG card and return its API URL."""
    palette = {
        ImageStyle.PHOTO: ("#0f172a", "#38bdf8", "#f8fafc"),
        ImageStyle.ILLUSTRATION: ("#312e81", "#fb7185", "#fff7ed"),
        ImageStyle.MINIMALIST: ("#f8fafc", "#10b981", "#111827"),
        ImageStyle.ABSTRACT: ("#111827", "#f59e0b", "#fef3c7"),
        ImageStyle.CARTOON: ("#581c87", "#a78bfa", "#fdf4ff"),
    }
    bg, accent, fg = palette.get(style, palette[ImageStyle.PHOTO])
    lines = _wrap_svg_text(prompt, max_chars=42, max_lines=5)
    line_nodes = "\n".join(f'<text x="72" y="{220 + index * 64}" class="title">{html.escape(line)}</text>' for index, line in enumerate(lines))
    filename = f"{uuid.uuid4().hex[:12]}.svg"
    filepath = _IMAGES_DIR / filename
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
<style>
.kicker{{font:700 28px Arial,sans-serif;letter-spacing:0;fill:{accent}}}
.title{{font:800 52px Arial,sans-serif;letter-spacing:0;fill:{fg}}}
.meta{{font:600 26px Arial,sans-serif;letter-spacing:0;fill:{fg};opacity:.74}}
</style>
<rect width="100%" height="100%" fill="{bg}"/>
<circle cx="{int(w * 0.84)}" cy="{int(h * 0.18)}" r="{max(90, int(min(w, h) * 0.12))}" fill="{accent}" opacity=".55"/>
<rect x="56" y="{h - 180}" width="{max(120, w - 112)}" height="96" rx="18" fill="{accent}" opacity=".22"/>
<text x="72" y="112" class="kicker">SOCIAL NEST</text>
{line_nodes}
<text x="72" y="{h - 118}" class="meta">{html.escape(style.value)} / OpenRouter brief</text>
</svg>"""
    filepath.write_text(svg, encoding="utf-8")
    return f"/api/v1/ai-images/file/{filename}"


async def _generate_with_openrouter(prompt: str, style: ImageStyle, w: int, h: int) -> str | None:
    """Use OpenRouter to enrich the prompt and render a local image asset."""
    if not get_store().get_ai_token("openrouter_api_key"):
        return None
    try:
        from app.services.ai_service import _call_openrouter_visual_text

        style_suffix = _STYLE_PROMPTS.get(style, "")
        enriched = await _call_openrouter_visual_text(
            f"Create a concise visual brief for a social media image. Return plain text, no markdown.\n\nPrompt: {prompt}\nStyle: {style_suffix}",
            request_type="posts",
        )
        return await asyncio.to_thread(
            _render_local_svg_card,
            enriched or prompt,
            style,
            w,
            h,
        )
    except Exception as exc:
        logger.warning("OpenRouter image brief unavailable: %s", type(exc).__name__)
        return None


async def _generate_with_hf_flux(prompt: str, style: ImageStyle, w: int, h: int) -> str | None:
    """Generate a real image with HF FLUX.1-schnell when a token is configured."""
    hf_token = get_store().get_ai_token("hf_api_token")
    if not hf_token:
        return None

    style_suffix = _STYLE_PROMPTS.get(style, "")
    full_prompt = f"{prompt.strip()}, {style_suffix}".strip(", ")
    try:
        resp = await ai_request(
            provider=HF_IMAGE_PROVIDER,
            method="POST",
            url=HF_IMAGE_ENDPOINT,
            headers={
                "Authorization": f"Bearer {hf_token}",
                "Accept": "image/png",
            },
            json_data={
                "inputs": full_prompt,
                "parameters": {
                    "width": _bounded_hf_dimension(w),
                    "height": _bounded_hf_dimension(h),
                    "num_inference_steps": 4,
                },
            },
            request_timeout=120.0,
            max_attempts=2,
        )
        if not resp.content:
            logger.warning("Hugging Face image generation returned empty body")
            return None
        extension = _image_extension_from_content_type(resp.headers.get("content-type"))
        return await _save_generated_image_bytes(resp.content, extension)
    except Exception as exc:
        logger.warning(
            "Hugging Face image generation unavailable model=%s type=%s",
            HF_IMAGE_GENERATION_MODEL,
            type(exc).__name__,
        )
        return None


@router.post("/generate")
async def generate_image(req: GenerateImageRequest) -> Any:
    """Generate an image from a text prompt."""
    w, h = _SIZE_PIXELS.get(req.size, (1080, 1080))
    selected_instructions = build_selected_ai_setting_instructions([("image_style", req.style)])
    generation_prompt = req.prompt.strip() + build_ai_settings_prompt_block(
        [*selected_instructions, *req.setting_instructions],
        req.custom_ai_wishes,
    )

    url = None
    note = None

    if not AI_MOCK and get_store().get_ai_token("hf_api_token"):
        url = await _generate_with_hf_flux(generation_prompt, req.style, w, h)
        if url:
            note = f"Generated with {HF_IMAGE_GENERATION_MODEL} via Hugging Face"

    if not url and not AI_MOCK and get_store().get_ai_token("openrouter_api_key"):
        url = await _generate_with_openrouter(generation_prompt, req.style, w, h)
        if url:
            note = "Generated as a local image asset from an OpenRouter visual brief"

    if not url:
        url = await asyncio.to_thread(_render_local_svg_card, generation_prompt, req.style, w, h)
        note = "Local placeholder - set a Hugging Face image token for FLUX generation"

    img = GeneratedImage(
        id=uuid.uuid4().hex[:12],
        prompt=req.prompt,
        style=req.style,
        size=req.size,
        url=url,
    )
    store.generated_images[img.id] = img
    await store.save_async()
    return {"image": img.model_dump(), "note": note}


def _resolve_generated_image(filename: str) -> Path:
    """Resolve a generated image filename without allowing traversal."""
    safe_name = Path(filename).name
    if not safe_name or safe_name != filename:
        raise HTTPException(400, "Invalid filename")
    filepath = (_IMAGES_DIR / safe_name).resolve()
    try:
        filepath.relative_to(_IMAGES_DIR.resolve())
    except (ValueError, RuntimeError):
        raise HTTPException(400, "Invalid filename") from None
    if not filepath.exists() or not filepath.is_file():
        raise HTTPException(404, "Image file not found")
    return filepath


@router.get("/file/{filename}")
async def serve_generated_image(filename: str) -> Any:
    """Serve a locally generated image file."""
    filepath = _resolve_generated_image(filename)
    media_types = {
        ".svg": "image/svg+xml",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
    }
    media_type = media_types.get(filepath.suffix.lower(), "application/octet-stream")
    return FileResponse(str(filepath), media_type=media_type)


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
    await store.save_async()
    return {"ok": True}


@router.get("/styles/list")
async def list_styles() -> Any:
    return {
        "styles": [{"id": s.value, "name": s.value.capitalize(), "description": f"Generate {s.value}-style images"} for s in ImageStyle],
        "sizes": [{"id": s.value, "label": s.value, "pixels": f"{_SIZE_PIXELS[s][0]}x{_SIZE_PIXELS[s][1]}"} for s in ImageSize],
    }
