"""Helpers for discovering ffmpeg binaries."""

from __future__ import annotations

import shutil
from functools import lru_cache


@lru_cache(maxsize=1)
def find_ffmpeg() -> str | None:
    """Return a usable ffmpeg executable path, if available."""
    system_path = shutil.which("ffmpeg")
    if system_path:
        return system_path
    try:
        import imageio_ffmpeg

        return str(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception:
        return None


@lru_cache(maxsize=1)
def find_ffprobe() -> str | None:
    """Return a usable ffprobe executable path, if available."""
    return shutil.which("ffprobe")
