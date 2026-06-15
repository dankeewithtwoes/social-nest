"""Image loading, editing, and artifact helpers."""

from __future__ import annotations

import asyncio
import io
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageOps

from app.services.http_client import get_http_client

LOCAL_UPLOAD_PREFIX = "/api/v1/media/uploads/"


async def load_image(image_url: str, upload_dir: Path) -> Image.Image:
    """Load an image from a local media URL or an external HTTP(S) URL."""
    data = await _load_image_bytes(image_url, upload_dir)
    return await asyncio.to_thread(_open_image, data)


async def save_png_artifact(
    image: Image.Image,
    upload_dir: Path,
    *,
    prefix: str,
) -> str:
    """Persist an edited PNG into the upload directory and return its public URL."""
    await asyncio.to_thread(upload_dir.mkdir, parents=True, exist_ok=True)
    filename = f"{prefix}-{uuid.uuid4().hex[:12]}.png"
    filepath = (upload_dir / filename).resolve()
    try:
        filepath.relative_to(upload_dir.resolve())
    except (ValueError, RuntimeError):
        raise ValueError("Invalid output filename") from None

    await asyncio.to_thread(_save_png, image, filepath)
    return f"{LOCAL_UPLOAD_PREFIX}{filename}"


def apply_edit_operations(
    image: Image.Image,
    operations: list[dict[str, Any]],
) -> tuple[Image.Image, list[str]]:
    """Apply supported photo editor operations and return audit labels."""
    current = image.convert("RGBA")
    applied: list[str] = []

    for operation in operations:
        op_type = str(operation.get("type") or "").strip().lower()
        params = operation.get("params") or {}
        if op_type == "filter":
            filter_name = str(params.get("name") or "none").strip().lower()
            current = apply_filter(current, filter_name)
            if filter_name and filter_name != "none":
                applied.append(f"filter:{filter_name}")
        elif op_type == "crop":
            current = _center_crop(current)
            applied.append("crop")
        elif op_type == "resize":
            current = _resize(current, params)
            applied.append("resize")
        elif op_type == "rotate":
            angle = int(params.get("angle") or 90)
            current = current.rotate(angle, expand=True)
            applied.append(f"rotate:{angle}")
        elif op_type == "flip":
            direction = str(params.get("direction") or "horizontal")
            current = (
                ImageOps.flip(current)
                if direction == "vertical"
                else ImageOps.mirror(current)
            )
            applied.append(f"flip:{direction}")
        elif op_type == "border":
            current = _add_border(current, params)
            applied.append("border")
        elif op_type == "text":
            current = _add_text(current, params)
            applied.append("text")
        elif op_type == "sticker":
            current = _add_sticker(current, params)
            applied.append("sticker")

    return current, applied


def apply_filter(image: Image.Image, filter_name: str) -> Image.Image:
    """Apply a named color filter."""
    name = (filter_name or "none").lower()
    if name == "none":
        return image
    if name == "grayscale":
        return ImageOps.grayscale(image).convert("RGBA")
    if name == "sepia":
        return _sepia(image)
    if name == "vintage":
        return ImageEnhance.Color(_sepia(image)).enhance(0.75)
    if name == "warm":
        return _temperature(image, red=1.08, blue=0.92)
    if name == "cool":
        return _temperature(image, red=0.92, blue=1.08)
    if name == "bright":
        return ImageEnhance.Brightness(image).enhance(1.18)
    if name == "contrast":
        return ImageEnhance.Contrast(image).enhance(1.22)
    return image


async def apply_text_watermark(
    image: Image.Image,
    *,
    text: str,
    position: str,
    opacity: float,
    scale: float,
) -> Image.Image:
    """Apply a text watermark to an image."""
    return await asyncio.to_thread(
        _apply_text_watermark_sync,
        image,
        text,
        position,
        opacity,
        scale,
    )


async def apply_logo_watermark(
    image: Image.Image,
    *,
    logo_url: str,
    upload_dir: Path,
    position: str,
    opacity: float,
    scale: float,
) -> Image.Image:
    """Apply a local or remote logo watermark to an image."""
    logo = await load_image(logo_url, upload_dir)
    return await asyncio.to_thread(
        _apply_logo_watermark_sync,
        image,
        logo,
        position,
        opacity,
        scale,
    )


async def _load_image_bytes(image_url: str, upload_dir: Path) -> bytes:
    parsed = urlparse(image_url)
    if image_url.startswith(LOCAL_UPLOAD_PREFIX):
        filename = image_url.removeprefix(LOCAL_UPLOAD_PREFIX)
        if Path(filename).name != filename:
            raise ValueError("Invalid local media URL")
        filepath = (upload_dir / filename).resolve()
        try:
            filepath.relative_to(upload_dir.resolve())
        except (ValueError, RuntimeError):
            raise ValueError("Invalid local media URL") from None
        if not filepath.exists() or not filepath.is_file():
            raise FileNotFoundError("Local media file not found")
        return await asyncio.to_thread(filepath.read_bytes)

    if parsed.scheme in {"http", "https"}:
        response = await get_http_client().get(image_url, follow_redirects=True)
        response.raise_for_status()
        return response.content

    raise ValueError("Image URL must be an uploaded media URL or http(s) URL")


def _open_image(data: bytes) -> Image.Image:
    with Image.open(io.BytesIO(data)) as image:
        return image.convert("RGBA")


def _save_png(image: Image.Image, filepath: Path) -> None:
    image.convert("RGBA").save(filepath, format="PNG", optimize=True)


def _sepia(image: Image.Image) -> Image.Image:
    base = image.convert("RGB")
    grayscale = ImageOps.grayscale(base)
    sepia = ImageOps.colorize(grayscale, black="#35210f", white="#ffd9a3")
    return sepia.convert("RGBA")


def _temperature(image: Image.Image, *, red: float, blue: float) -> Image.Image:
    r, g, b, alpha = image.convert("RGBA").split()
    r = r.point(lambda value: min(255, int(value * red)))
    b = b.point(lambda value: min(255, int(value * blue)))
    return Image.merge("RGBA", (r, g, b, alpha))


def _center_crop(image: Image.Image) -> Image.Image:
    width, height = image.size
    crop_width = int(width * 0.9)
    crop_height = int(height * 0.9)
    left = max(0, (width - crop_width) // 2)
    top = max(0, (height - crop_height) // 2)
    return image.crop((left, top, left + crop_width, top + crop_height))


def _resize(image: Image.Image, params: dict[str, Any]) -> Image.Image:
    width = int(params.get("width") or min(image.width, 1280))
    height = int(params.get("height") or round(image.height * (width / image.width)))
    width = max(1, min(width, 4096))
    height = max(1, min(height, 4096))
    return image.resize((width, height), Image.Resampling.LANCZOS)


def _add_border(image: Image.Image, params: dict[str, Any]) -> Image.Image:
    width = int(params.get("width") or max(6, round(min(image.size) * 0.035)))
    color = str(params.get("color") or "#ffffff")
    return ImageOps.expand(image, border=width, fill=color)


def _font(size: int) -> ImageFont.ImageFont:
    try:
        return ImageFont.truetype("arial.ttf", size=size)  # type: ignore[return-value]
    except OSError:
        return ImageFont.load_default()  # type: ignore[return-value]


def _add_text(image: Image.Image, params: dict[str, Any]) -> Image.Image:
    text = str(params.get("text") or "Social Nest")
    font_size = int(params.get("font_size") or max(18, round(image.width * 0.05)))
    color = str(params.get("color") or "#ffffff")
    draw = ImageDraw.Draw(image)
    margin = max(12, round(image.width * 0.04))
    draw.text((margin, margin), text, fill=color, font=_font(font_size))
    return image


def _add_sticker(image: Image.Image, params: dict[str, Any]) -> Image.Image:
    draw = ImageDraw.Draw(image)
    size = int(params.get("size") or max(28, round(min(image.size) * 0.14)))
    x = int(params.get("x") or image.width - size - 20)
    y = int(params.get("y") or 20)
    draw.rounded_rectangle((x, y, x + size, y + size), radius=size // 4, fill="#4f46e5")
    draw.text((x + size * 0.28, y + size * 0.18), "SN", fill="#ffffff", font=_font(size // 4))
    return image


def _position_box(
    base_size: tuple[int, int],
    watermark_size: tuple[int, int],
    position: str,
    margin: int,
) -> tuple[int, int]:
    base_width, base_height = base_size
    wm_width, wm_height = watermark_size
    positions = {
        "top_left": (margin, margin),
        "top_right": (base_width - wm_width - margin, margin),
        "bottom_left": (margin, base_height - wm_height - margin),
        "center": ((base_width - wm_width) // 2, (base_height - wm_height) // 2),
        "bottom_right": (base_width - wm_width - margin, base_height - wm_height - margin),
    }
    return positions.get(position, positions["bottom_right"])


def _apply_text_watermark_sync(
    image: Image.Image,
    text: str,
    position: str,
    opacity: float,
    scale: float,
) -> Image.Image:
    base = image.convert("RGBA")
    overlay = Image.new("RGBA", base.size, (255, 255, 255, 0))
    draw = ImageDraw.Draw(overlay)
    font_size = max(16, round(base.width * max(0.04, min(scale, 0.5))))
    font = _font(font_size)
    bbox = draw.textbbox((0, 0), text, font=font)
    text_width = bbox[2] - bbox[0]
    text_height = bbox[3] - bbox[1]
    padding = max(8, round(font_size * 0.45))
    box_size = (text_width + padding * 2, text_height + padding * 2)
    margin = max(12, round(min(base.size) * 0.04))
    x, y = _position_box(base.size, box_size, position, margin)  # type: ignore[arg-type]
    alpha = max(0, min(255, round(255 * opacity)))
    draw.rounded_rectangle(
        (x, y, x + box_size[0], y + box_size[1]),
        radius=max(6, padding),
        fill=(15, 23, 42, round(alpha * 0.55)),
    )
    draw.text((x + padding, y + padding), text, fill=(255, 255, 255, alpha), font=font)
    return Image.alpha_composite(base, overlay)


def _apply_logo_watermark_sync(
    image: Image.Image,
    logo: Image.Image,
    position: str,
    opacity: float,
    scale: float,
) -> Image.Image:
    base = image.convert("RGBA")
    logo = logo.convert("RGBA")
    target_width = max(16, round(base.width * max(0.05, min(scale, 0.5))))
    target_height = max(1, round(logo.height * (target_width / logo.width)))
    logo = logo.resize((target_width, target_height), Image.Resampling.LANCZOS)
    alpha = logo.getchannel("A").point(lambda value: round(value * max(0, min(opacity, 1))))
    logo.putalpha(alpha)
    margin = max(12, round(min(base.size) * 0.04))
    x, y = _position_box(base.size, logo.size, position, margin)
    base.alpha_composite(logo, (x, y))
    return base
