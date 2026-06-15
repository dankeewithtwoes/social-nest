"""Small ffmpeg-backed video editing service."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import subprocess
import uuid
import wave
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from app.config import DATA_DIR
from app.services.http_client import get_http_client
from app.utils.ffmpeg_tools import find_ffmpeg, find_ffprobe

logger = logging.getLogger(__name__)

VIDEO_DIR = DATA_DIR / "video_editor"
STOCK_MUSIC_DIR = DATA_DIR / "stock_music"
LOCAL_VIDEO_PREFIX = "/api/v1/video-editor/files/"
STOCK_MUSIC_PREFIX = "/api/v1/video-editor/stock-music/"
AI_STUDIO_PREFIX = "/api/v1/ai-studio/files/"

SUPPORTED_EXTENSIONS = {".mp4", ".mov", ".webm", ".mkv"}
EFFECTS: dict[str, str | None] = {
    "none": None,
    "cinematic": "eq=contrast=1.12:saturation=1.18:brightness=-0.02",
    "bright": "eq=brightness=0.06:saturation=1.08",
    "mono": "format=gray",
    "vertical": "scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2",
    "square": "scale=1080:1080:force_original_aspect_ratio=decrease,pad=1080:1080:(ow-iw)/2:(oh-ih)/2",
}


class VideoEditorError(Exception):
    """Raised when a video operation cannot be completed."""


def capabilities() -> dict[str, Any]:
    """Return video editor capabilities for the frontend."""
    ffmpeg_path = find_ffmpeg()
    return {
        "engine": "ffmpeg",
        "ffmpeg_available": bool(ffmpeg_path),
        "ffmpeg_path": ffmpeg_path,
        "operations": [
            {"id": "trim", "name": "Trim"},
            {"id": "caption", "name": "Caption"},
            {"id": "filter", "name": "Filter"},
            {"id": "to_gif", "name": "GIF"},
            {"id": "subtitles", "name": "Auto subtitles"},
            {"id": "concat", "name": "Concat"},
        ],
        "effects": list(EFFECTS),
        "max_upload_mb": 200,
    }


async def save_upload(data: bytes, suffix: str = ".mp4") -> Path:
    """Save uploaded video bytes under the public video directory."""
    suffix = suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        suffix = ".mp4"
    await asyncio.to_thread(VIDEO_DIR.mkdir, parents=True, exist_ok=True)
    path = (VIDEO_DIR / f"upload-{uuid.uuid4().hex[:12]}{suffix}").resolve()
    _ensure_inside_video_dir(path)
    await asyncio.to_thread(path.write_bytes, data)
    return path


async def resolve_input(video_url: str) -> Path:
    """Resolve a local public URL or download a remote video into the workspace."""
    if video_url.startswith(LOCAL_VIDEO_PREFIX):
        return resolve_video_file(video_url.removeprefix(LOCAL_VIDEO_PREFIX))
    if video_url.startswith(AI_STUDIO_PREFIX):
        return resolve_ai_studio_file(video_url.removeprefix(AI_STUDIO_PREFIX))
    if video_url.startswith(STOCK_MUSIC_PREFIX):
        return resolve_stock_music_file(video_url.removeprefix(STOCK_MUSIC_PREFIX))

    parsed = urlparse(video_url)
    if parsed.scheme not in {"http", "https"}:
        raise VideoEditorError("Video URL must be local or http(s)")
    try:
        response = await get_http_client().get(video_url, follow_redirects=True)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        logger.warning("Video download failed: %s", exc)
        raise VideoEditorError("Could not download video") from exc
    return await save_upload(response.content, Path(parsed.path).suffix or ".mp4")


def resolve_video_file(filename: str) -> Path:
    """Resolve a public video filename while preventing path traversal."""
    safe_name = Path(filename).name
    if safe_name != filename:
        raise VideoEditorError("Invalid filename")
    path = (VIDEO_DIR / safe_name).resolve()
    _ensure_inside_video_dir(path)
    if not path.exists() or not path.is_file():
        raise FileNotFoundError("Video file not found")
    return path


def resolve_stock_music_file(filename: str) -> Path:
    """Resolve a generated stock music file while preventing path traversal."""
    _ensure_stock_music()
    safe_name = Path(filename).name
    if safe_name != filename:
        raise VideoEditorError("Invalid filename")
    path = (STOCK_MUSIC_DIR / safe_name).resolve()
    try:
        path.relative_to(STOCK_MUSIC_DIR.resolve())
    except (ValueError, RuntimeError):
        raise VideoEditorError("Invalid filename") from None
    if not path.exists() or not path.is_file():
        raise FileNotFoundError("Stock music file not found")
    return path


def resolve_ai_studio_file(filename: str) -> Path:
    """Resolve a generated AI Studio video file by public filename."""
    safe_name = Path(filename).name
    if safe_name != filename:
        raise VideoEditorError("Invalid filename")
    base = (DATA_DIR / "ai_studio").resolve()
    path = (base / safe_name).resolve()
    try:
        path.relative_to(base)
    except (ValueError, RuntimeError):
        raise VideoEditorError("Invalid filename") from None
    if not path.exists() or not path.is_file():
        raise FileNotFoundError("Video file not found")
    return path


def public_url(path: Path) -> str:
    """Return the public URL for a video editor output path."""
    _ensure_inside_video_dir(path.resolve())
    return f"{LOCAL_VIDEO_PREFIX}{path.name}"


def stock_music_tracks() -> list[dict[str, Any]]:
    """Return built-in stock music tracks."""
    _ensure_stock_music()
    return [
        {
            "id": path.stem,
            "name": path.stem.replace("-", " ").title(),
            "mood": mood,
            "duration": 2.0,
            "url": f"{STOCK_MUSIC_PREFIX}{path.name}",
        }
        for path, mood in zip(
            sorted(STOCK_MUSIC_DIR.glob("*.wav")),
            ["calm", "corporate", "upbeat", "ambient", "energetic"],
            strict=False,
        )
    ]


async def edit_video(video_url: str, operations: list[dict[str, Any]]) -> dict[str, Any]:
    """Apply supported ffmpeg operations to a single video."""
    input_path = await resolve_input(video_url)
    output_path = _new_output_path(".gif" if _wants_gif(operations) else ".mp4")
    args = _build_edit_args(input_path, output_path, operations)
    await _run_ffmpeg(args)
    return {
        "video_url": public_url(output_path),
        "operations_applied": [str(op.get("type") or "unknown") for op in operations],
        "duration": await probe_duration(output_path),
    }


async def concat_videos(video_urls: list[str]) -> dict[str, Any]:
    """Concatenate multiple videos into one mp4 output."""
    if len(video_urls) < 2:
        raise VideoEditorError("At least two videos are required")
    input_paths = [await resolve_input(url) for url in video_urls[:20]]
    await asyncio.to_thread(VIDEO_DIR.mkdir, parents=True, exist_ok=True)
    list_file = (VIDEO_DIR / f"concat-{uuid.uuid4().hex[:12]}.txt").resolve()
    _ensure_inside_video_dir(list_file)
    lines = [f"file '{path.as_posix()}'" for path in input_paths]
    await asyncio.to_thread(list_file.write_text, "\n".join(lines), "utf-8")
    output_path = _new_output_path(".mp4")
    try:
        await _run_ffmpeg(
            [
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(list_file),
                "-c",
                "copy",
                str(output_path),
            ]
        )
    finally:
        with contextlib.suppress(FileNotFoundError, PermissionError):
            list_file.unlink()
    return {"video_url": public_url(output_path), "duration": await probe_duration(output_path)}


async def auto_subtitles(video_url: str, language: str | None = None) -> dict[str, Any]:
    """Create a local subtitle pass without non-OpenRouter audio AI providers."""
    input_path = await resolve_input(video_url)
    duration = await probe_duration(input_path)
    transcript = {
        "text": "",
        "language": language or "auto",
        "provider": "local-placeholder",
    }
    segments = [
        {
            "start": 0,
            "end": max(1, duration),
            "text": " ",
        }
    ]
    srt_path = _new_output_path(".srt")
    await asyncio.to_thread(srt_path.write_text, _segments_to_srt(segments), "utf-8")
    output_path = _new_output_path(".mp4")
    await _run_ffmpeg(
        [
            "-i",
            str(input_path),
            "-vf",
            f"subtitles={_ffmpeg_filter_path(srt_path)}",
            "-c:a",
            "copy",
            str(output_path),
        ]
    )
    return {
        "video_url": public_url(output_path),
        "transcript": transcript.get("text", ""),
        "duration": await probe_duration(output_path),
    }


async def transcribe_video(video_url: str, language: str | None = None) -> dict[str, Any]:
    """Return a local transcription placeholder for a video."""
    input_path = await resolve_input(video_url)
    return {
        "video_url": video_url,
        "language": language or "auto",
        "duration": await probe_duration(input_path),
        "text": "",
        "segments": [],
    }


async def probe_duration(path: Path) -> float:
    """Return video duration in seconds when ffprobe is available."""
    ffprobe = find_ffprobe()
    if not ffprobe:
        return 0.0
    proc = await asyncio.to_thread(
        subprocess.run,
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return 0.0
    try:
        return round(float(json.loads(proc.stdout)["format"]["duration"]), 2)
    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
        return 0.0


def _build_edit_args(input_path: Path, output_path: Path, operations: list[dict[str, Any]]) -> list[str]:
    args: list[str] = []
    trim = next((op for op in operations if op.get("type") == "trim"), None)
    if isinstance(trim, dict):
        params = trim.get("params") or {}
        start = max(0.0, float(params.get("start") or 0))
        end = float(params.get("end") or 0)
        if start:
            args.extend(["-ss", str(start)])
        if end and end > start:
            args.extend(["-to", str(end)])
    args.extend(["-i", str(input_path)])

    filters = _video_filters(operations)
    if filters:
        args.extend(["-vf", ",".join(filters)])
    if output_path.suffix == ".gif":
        args.extend(["-loop", "0", str(output_path)])
    else:
        args.extend(["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "aac", "-movflags", "+faststart", str(output_path)])
    return args


def _video_filters(operations: list[dict[str, Any]]) -> list[str]:
    filters: list[str] = []
    for operation in operations:
        op_type = str(operation.get("type") or "")
        params = operation.get("params") or {}
        if op_type == "filter":
            effect = EFFECTS.get(str(params.get("name") or "none"))
            if effect:
                filters.append(effect)
        elif op_type == "caption":
            text = _escape_drawtext(str(params.get("text") or "Social Nest"))
            filters.append(
                "drawtext="
                f"text='{text}':"
                "x=(w-text_w)/2:y=h-text_h-80:"
                "fontsize=44:fontcolor=white:"
                "box=1:boxcolor=black@0.45:boxborderw=24"
            )
        elif op_type == "to_gif":
            fps = max(6, min(24, int(params.get("fps") or 12)))
            filters.append(f"fps={fps},scale=720:-1:flags=lanczos")
    return filters


async def _run_ffmpeg(args: list[str]) -> None:
    ffmpeg_path = find_ffmpeg()
    if not ffmpeg_path:
        raise VideoEditorError("ffmpeg is not available")
    proc = await asyncio.to_thread(
        subprocess.run,
        [ffmpeg_path, "-y", *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        logger.warning("ffmpeg failed stderr=%s", proc.stderr[-1000:])
        raise VideoEditorError("Video editing failed")


def _new_output_path(suffix: str) -> Path:
    VIDEO_DIR.mkdir(parents=True, exist_ok=True)
    path = (VIDEO_DIR / f"video-{uuid.uuid4().hex[:12]}{suffix}").resolve()
    _ensure_inside_video_dir(path)
    return path


def _ensure_stock_music() -> None:
    STOCK_MUSIC_DIR.mkdir(parents=True, exist_ok=True)
    tracks = {
        "calm-loop.wav": 220,
        "corporate-loop.wav": 330,
        "upbeat-loop.wav": 440,
        "ambient-loop.wav": 550,
        "energetic-loop.wav": 660,
    }
    for filename, frequency in tracks.items():
        path = STOCK_MUSIC_DIR / filename
        if not path.exists():
            _write_tone(path, frequency)


def _write_tone(path: Path, frequency: int) -> None:
    sample_rate = 8_000
    duration_seconds = 2
    frames = bytearray()
    for index in range(sample_rate * duration_seconds):
        # Small square-ish wave keeps generation cheap and dependency-free.
        value = 80 if (index * frequency // sample_rate) % 2 == 0 else -80
        frames.extend(int(value * 256).to_bytes(2, "little", signed=True))
    with wave.open(str(path), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(bytes(frames))


def _ensure_inside_video_dir(path: Path) -> None:
    base = VIDEO_DIR.resolve()
    try:
        path.relative_to(base)
    except (ValueError, RuntimeError):
        raise VideoEditorError("Invalid video path") from None


def _wants_gif(operations: list[dict[str, Any]]) -> bool:
    return any(operation.get("type") == "to_gif" for operation in operations)


def _escape_drawtext(text: str) -> str:
    return text.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def _segments_to_srt(segments: list[dict[str, Any]]) -> str:
    rows: list[str] = []
    for index, segment in enumerate(segments, 1):
        start = _srt_time(float(segment.get("start") or 0))
        end = _srt_time(float(segment.get("end") or 0))
        text = str(segment.get("text") or "").strip()
        rows.append(f"{index}\n{start} --> {end}\n{text}\n")
    return "\n".join(rows)


def _srt_time(seconds: float) -> str:
    millis = int(round(seconds * 1000))
    hours, rem = divmod(millis, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02}:{minutes:02}:{secs:02},{ms:03}"


def _ffmpeg_filter_path(path: Path) -> str:
    return path.as_posix().replace(":", "\\:")
