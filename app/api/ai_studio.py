"""AI Studio API — multi-modal AI content creation endpoints.

Provides endpoints for:
- Text generation (OpenRouter)
- Image generation (HF FLUX with local fallback)
- Voice/TTS (MMS-TTS)
- Music generation (MusicGen)
- Sound effects (MusicGen)
- Avatar generation (HF FLUX with local fallback)
- Video pipeline (orchestrates all of above)
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from app.config import BASE_DIR
from app.models.ai_studio import (
    MusicGenre,
    StudioAvatarRequest,
    StudioImageRequest,
    StudioMusicRequest,
    StudioSoundRequest,
    StudioTextRequest,
    StudioVideoRequest,
    StudioVoiceRequest,
    VideoProject,
    VoiceLanguage,
)
from app.services import ai_studio_service as studio

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/ai-studio", tags=["ai-studio"])

# In-memory project storage
_projects: dict[str, VideoProject] = {}

STUDIO_DIR = BASE_DIR / "data" / "ai_studio"


# ── Individual AI endpoints ───────────────────────────────────


@router.post("/text")
async def api_generate_text(req: StudioTextRequest) -> Any:
    """Generate text/script with OpenRouter."""
    asset = await studio.generate_text(req)
    return {"asset": asset.model_dump()}


@router.post("/image")
async def api_generate_image(req: StudioImageRequest) -> Any:
    """Generate image with HF FLUX or local fallback."""
    asset = await studio.generate_image(req)
    return {"asset": asset.model_dump()}


@router.post("/voice")
async def api_generate_voice(req: StudioVoiceRequest) -> Any:
    """Generate voiceover with MMS-TTS."""
    asset = await studio.generate_voice(req)
    return {"asset": asset.model_dump()}


@router.post("/music")
async def api_generate_music(req: StudioMusicRequest) -> Any:
    """Generate background music with MusicGen."""
    asset = await studio.generate_music(req)
    return {"asset": asset.model_dump()}


@router.post("/sound")
async def api_generate_sound(req: StudioSoundRequest) -> Any:
    """Generate sound effect."""
    asset = await studio.generate_sound(req)
    return {"asset": asset.model_dump()}


@router.post("/avatar")
async def api_generate_avatar(req: StudioAvatarRequest) -> Any:
    """Generate AI avatar image."""
    asset = await studio.generate_avatar(req)
    return {"asset": asset.model_dump()}


# ── Video Pipeline ────────────────────────────────────────────


@router.post("/video")
async def api_create_video(req: StudioVideoRequest) -> Any:
    """Create a full video project using the AI pipeline."""
    project = await studio.create_video_project(req)
    _projects[project.id] = project
    return {"project": project.model_dump()}


@router.post("/video-from-clip")
async def api_create_video_from_clip(
    video: UploadFile = File(..., description="Видеоролик пользователя (mp4/mov/webm)"),
    script: str | None = Form(default=None, description="Готовый текст озвучки"),
    topic: str | None = Form(default=None, description="Тема — если нужно, чтобы AI написал озвучку"),
    language: VoiceLanguage = Form(default=VoiceLanguage.RU),
    music_enabled: bool = Form(default=False),
    music_genre: MusicGenre = Form(default=MusicGenre.CORPORATE),
    keep_original_audio: bool = Form(default=True),
) -> Any:
    """Add AI voiceover (+optional music) onto a user-uploaded video clip."""
    if not (script or topic):
        raise HTTPException(400, "Нужно указать topic или script")
    data = await video.read()
    if not data:
        raise HTTPException(400, "Пустой файл")
    # Cap at ~100 MB to avoid runaway uploads
    if len(data) > 100 * 1024 * 1024:
        raise HTTPException(413, "Файл слишком большой (максимум 100 МБ)")

    project = await studio.create_video_from_clip(
        video_bytes=data,
        original_filename=video.filename or "clip.mp4",
        script_text=script,
        topic=topic,
        language=language,
        music_enabled=music_enabled,
        music_genre=music_genre,
        keep_original_audio=keep_original_audio,
    )
    _projects[project.id] = project
    return {"project": project.model_dump()}


@router.get("/video/{project_id}")
async def api_get_video_project(project_id: str) -> Any:
    """Get video project by ID."""
    project = _projects.get(project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    return {"project": project.model_dump()}


@router.get("/video")
async def api_list_video_projects(limit: int = 20) -> Any:
    """List all video projects."""
    projects = sorted(_projects.values(), key=lambda p: p.created_at, reverse=True)
    return {"projects": [p.model_dump() for p in projects[:limit]]}


@router.delete("/video/{project_id}")
async def api_delete_video_project(project_id: str) -> Any:
    """Delete a video project."""
    if project_id not in _projects:
        raise HTTPException(404, "Project not found")
    _projects.pop(project_id)
    return {"ok": True}


# ── File serving ──────────────────────────────────────────────


@router.get("/files/{subdir}/{filename}")
async def serve_studio_file(subdir: str, filename: str) -> Any:
    """Serve generated studio files (images, audio, video, avatars)."""
    allowed_dirs = {"images", "audio", "video", "avatars"}
    if subdir not in allowed_dirs:
        raise HTTPException(400, "Invalid directory")
    # Sanitize inputs to prevent path traversal.
    safe_subdir = Path(subdir).name
    safe_name = Path(filename).name
    if not safe_subdir or not safe_name:
        raise HTTPException(400, "Invalid path")
    filepath = (STUDIO_DIR / safe_subdir / safe_name).resolve()
    try:
        filepath.relative_to((STUDIO_DIR / safe_subdir).resolve())
    except (ValueError, RuntimeError):
        raise HTTPException(400, "Invalid filename") from None
    if not filepath.exists() or not filepath.is_file():
        raise HTTPException(404, "File not found")
    media_types = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".wav": "audio/wav",
        ".mp3": "audio/mpeg",
        ".mp4": "video/mp4",
        ".webm": "video/webm",
    }
    ext = filepath.suffix.lower()
    return FileResponse(str(filepath), media_type=media_types.get(ext, "application/octet-stream"))


# ── Status / capabilities ────────────────────────────────────


@router.get("/capabilities")
async def api_capabilities() -> Any:
    """Return available AI Studio capabilities."""
    from app.config import AI_MOCK
    from app.store.store import get_store

    has_llm = bool(get_store().get_ai_token("openrouter_api_key")) or AI_MOCK
    has_image = True
    return {
        "capabilities": [
            {
                "id": "text",
                "name": "Текст / Сценарий",
                "description": "Генерация текста, сценариев и подписей с AI",
                "model": "OpenRouter free models",
                "icon": "file-text",
                "available": has_llm,
            },
            {
                "id": "image",
                "name": "Изображения",
                "description": "HF FLUX image generation with local fallback",
                "model": "HF FLUX.1-schnell + local fallback",
                "icon": "image",
                "available": has_image,
            },
            {
                "id": "voice",
                "name": "Озвучка",
                "description": "Текст в речь (русский/английский)",
                "model": "Google TTS",
                "icon": "mic",
                "available": True,
            },
            {
                "id": "music",
                "name": "Музыка",
                "description": "Фоновая музыка для видео",
                "model": "Синтезатор",
                "icon": "music",
                "available": True,
            },
            {
                "id": "sound",
                "name": "Звуковые эффекты",
                "description": "Звуки переходов, уведомлений и др.",
                "model": "Синтезатор",
                "icon": "volume-2",
                "available": True,
            },
            {
                "id": "avatar",
                "name": "AI Аватар",
                "description": "Генерация портретов и аватаров",
                "model": "HF FLUX.1-schnell + local fallback",
                "icon": "user-circle",
                "available": has_image,
            },
        ],
        "video_pipeline": {
            "name": "Видео конвейер",
            "description": "Автоматическое создание видео: сценарий → картинки → озвучка → музыка",
            "available": has_llm and has_image,
        },
    }
