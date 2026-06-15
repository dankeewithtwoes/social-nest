"""Serve generated media files."""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse

from app.config import BASE_DIR
from app.models.enums import MediaType
from app.models.post import MediaItem
from app.store.store import store

router = APIRouter(prefix="/media", tags=["Media"])

MEDIA_DIR = BASE_DIR / "data" / "generated_media"
UPLOAD_DIR = BASE_DIR / "data" / "uploads"
MEDIA_TYPES = {
    "images": "image/png",
    "audio": "audio/wav",
    "music": "audio/wav",
}
UPLOAD_MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
}
MAX_UPLOAD_BYTES = 25 * 1024 * 1024


def _resolve_media_path(kind: str, filename: str) -> Path:
    if Path(filename).name != filename:
        raise HTTPException(status_code=400, detail="Invalid filename")

    base_dir = (MEDIA_DIR / kind).resolve()
    filepath = (base_dir / filename).resolve()
    try:
        filepath.relative_to(base_dir)
    except (ValueError, RuntimeError):
        raise HTTPException(status_code=400, detail="Invalid filename") from None
    if not filepath.exists() or not filepath.is_file():
        raise HTTPException(status_code=404, detail="Media file not found")
    return filepath


def _resolve_upload_path(filename: str) -> Path:
    if Path(filename).name != filename:
        raise HTTPException(status_code=400, detail="Invalid filename")

    filepath = (UPLOAD_DIR / filename).resolve()
    try:
        filepath.relative_to(UPLOAD_DIR.resolve())
    except (ValueError, RuntimeError):
        raise HTTPException(status_code=400, detail="Invalid filename") from None
    if not filepath.exists() or not filepath.is_file():
        raise HTTPException(status_code=404, detail="Media file not found")
    return filepath


def _upload_filename(
    original_name: str | None,
    content_type: str | None,
) -> tuple[str, MediaType, str]:
    safe_original = Path(original_name or "upload").name
    suffix = Path(safe_original).suffix.lower()
    if not suffix:
        suffix = ".mp4" if (content_type or "").startswith("video/") else ".png"
    if suffix not in UPLOAD_MEDIA_TYPES:
        raise HTTPException(status_code=400, detail="Unsupported media type")
    media_type = (
        MediaType.VIDEO
        if UPLOAD_MEDIA_TYPES[suffix].startswith("video/")
        else MediaType.IMAGE
    )
    filename = f"{uuid.uuid4().hex[:12]}{suffix}"
    return filename, media_type, UPLOAD_MEDIA_TYPES[suffix]


@router.post("/upload", response_model=MediaItem, status_code=status.HTTP_201_CREATED)
async def upload_media(file: UploadFile = File(...)) -> MediaItem:
    """Upload a post media file and return an attachable media item."""
    filename, media_type, _ = _upload_filename(file.filename, file.content_type)
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Empty file")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File is too large")

    await asyncio.to_thread(UPLOAD_DIR.mkdir, parents=True, exist_ok=True)
    filepath = (UPLOAD_DIR / filename).resolve()
    try:
        filepath.relative_to(UPLOAD_DIR.resolve())
    except (ValueError, RuntimeError):
        raise HTTPException(status_code=400, detail="Invalid filename") from None
    await asyncio.to_thread(filepath.write_bytes, data)

    return MediaItem(
        id=filename.rsplit(".", 1)[0],
        url=f"/api/v1/media/uploads/{filename}",
        type=media_type,
    )


@router.get("/library")
async def list_media_library() -> dict[str, list[dict[str, object]]]:
    """Return uploaded/generated media known to the JSON store."""
    return {"items": list(reversed(getattr(store, "media_library", [])[-200:]))}


@router.get("/images/{filename}")
async def serve_image(filename: str) -> FileResponse:
    return FileResponse(_resolve_media_path("images", filename), media_type=MEDIA_TYPES["images"])


@router.get("/audio/{filename}")
async def serve_audio(filename: str) -> FileResponse:
    return FileResponse(_resolve_media_path("audio", filename), media_type=MEDIA_TYPES["audio"])


@router.get("/music/{filename}")
async def serve_music(filename: str) -> FileResponse:
    return FileResponse(_resolve_media_path("music", filename), media_type=MEDIA_TYPES["music"])


@router.get("/uploads/{filename}")
async def serve_uploaded_media(filename: str) -> FileResponse:
    filepath = _resolve_upload_path(filename)
    return FileResponse(filepath, media_type=UPLOAD_MEDIA_TYPES.get(filepath.suffix.lower()))
