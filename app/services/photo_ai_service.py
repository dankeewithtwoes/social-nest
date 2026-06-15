"""AI-assisted photo tools for background removal, alt text, and smart crops."""

from __future__ import annotations

import asyncio
import base64
import io
import logging
from typing import cast

from PIL import Image, ImageOps

from app.services.ai_service import _call_openrouter_visual_text
from app.store.store import store

logger = logging.getLogger(__name__)


class PhotoAIError(Exception):
    """Raised when an AI photo operation cannot be completed."""


def smart_crop(image: Image.Image, target_width: int, target_height: int) -> Image.Image:
    """Crop an image to a target aspect ratio and resize it to exact dimensions.

    Args:
        image: Source image.
        target_width: Output width in pixels.
        target_height: Output height in pixels.

    Returns:
        A new image at the requested size.
    """
    return ImageOps.fit(
        image.convert("RGBA"),
        (target_width, target_height),
        Image.Resampling.LANCZOS,
        centering=(0.5, 0.45),
    )


async def ai_remove_background(image: Image.Image) -> Image.Image:
    """Remove a simple background locally without non-OpenRouter AI providers.

    Args:
        image: Source image.

    Returns:
        A best-effort RGBA image with flat corner-colored backgrounds made transparent.
    """
    return await asyncio.to_thread(_remove_background_locally, image)


def _remove_background_locally(image: Image.Image) -> Image.Image:
    """Apply a conservative transparent mask for flat backgrounds."""
    rgba = image.convert("RGBA")
    width, height = rgba.size
    if width < 2 or height < 2:
        return rgba

    pixels = cast(list[tuple[int, int, int, int]], list(rgba.getdata()))
    corners = [
        pixels[0],
        pixels[width - 1],
        pixels[(height - 1) * width],
        pixels[-1],
    ]
    bg = tuple(sum(channel) // len(corners) for channel in zip(*corners, strict=True))
    threshold = 42
    adjusted: list[tuple[int, int, int, int]] = []
    for r, g, b, a in pixels:
        distance = abs(r - bg[0]) + abs(g - bg[1]) + abs(b - bg[2])
        if distance <= threshold:
            adjusted.append((r, g, b, 0))
        elif distance <= threshold * 2:
            adjusted.append((r, g, b, max(80, min(a, 180))))
        else:
            adjusted.append((r, g, b, a))
    rgba.putdata(adjusted)
    return rgba


async def ai_alt_text(image: Image.Image, language: str = "ru") -> str | None:
    """Generate short social-media alt text through OpenRouter.

    Args:
        image: Source image.
        language: Preferred response language, `ru` or any other value for English.

    Returns:
        Generated alt text, or `None` when OpenRouter is not configured or fails.
    """
    if not store.get_ai_token("openrouter_api_key"):
        return None

    width, height = image.size
    image_data_url = await asyncio.to_thread(_image_to_jpeg_data_url, image)
    prompt = (
        "Сгенерируй нейтральный alt-text для этого изображения в соцсетях. "
        "Опиши только то, что видно на изображении. Верни только описание. "
        f"Размер: {width}x{height}."
        if language == "ru"
        else "Generate neutral social media alt text for this image. "
        "Describe only what is visible in the image. "
        f"Size: {width}x{height}. Return only the description."
    )
    try:
        text = await _call_openrouter_visual_text(
            prompt,
            image_data_url=image_data_url,
            request_type="profile_analysis",
        )
        return text.strip() if text else None
    except Exception as exc:
        logger.warning("Alt text generation failed: %s", exc)
        return None


def _image_to_jpeg_data_url(image: Image.Image) -> str:
    """Encode a bounded JPEG data URL for OpenRouter vision input."""
    thumbnail = image.convert("RGB").copy()
    thumbnail.thumbnail((1024, 1024))
    buffer = io.BytesIO()
    thumbnail.save(buffer, format="JPEG", quality=85)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{encoded}"


def _open_image_bytes(data: bytes) -> Image.Image:
    try:
        with Image.open(io.BytesIO(data)) as image:
            return image.convert("RGBA")
    except Exception as exc:
        raise PhotoAIError(f"Не удалось открыть изображение: {exc}") from exc
