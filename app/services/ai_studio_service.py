"""AI Studio Service — multi-modal AI content creation.

Uses:
- Text:   OpenRouter free model candidates
- Image:  Hugging Face FLUX.1-schnell with local fallback
- Voice:  Google Translate TTS (free, no API key)
- Music:  Generated procedurally (simple ambient tones)
- Sound:  Generated procedurally (simple effects)
- Avatar: Hugging Face FLUX.1-schnell with local fallback
- Video:  Composed from above assets
"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import math
import os
import random
import shutil
import struct
import subprocess
import uuid
import wave
import zlib
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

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
from app.constants.openrouter_models import (
    OPENROUTER_BEST_FREE_MODEL,
)
from app.models.ai_studio import (
    AvatarStyle,
    GeneratedAsset,
    MusicGenre,
    StudioAvatarRequest,
    StudioImageRequest,
    StudioMusicRequest,
    StudioSoundRequest,
    StudioTextRequest,
    StudioVideoRequest,
    StudioVoiceRequest,
    VideoProject,
    VideoScene,
    VideoStatus,
    VoiceLanguage,
)
from app.services.ai_http import ai_request
from app.services.ai_request_builder import build_chat_payload
from app.services.http_client import get_http_client
from app.store.store import get_store

logger = logging.getLogger(__name__)

# ── Directories ───────────────────────────────────────────────
STUDIO_DIR = BASE_DIR / "data" / "ai_studio"
STUDIO_DIR.mkdir(parents=True, exist_ok=True)
(STUDIO_DIR / "images").mkdir(exist_ok=True)
(STUDIO_DIR / "audio").mkdir(exist_ok=True)
(STUDIO_DIR / "video").mkdir(exist_ok=True)
(STUDIO_DIR / "avatars").mkdir(exist_ok=True)
STUDIO_TMP_DIR = STUDIO_DIR / "tmp"
STUDIO_TMP_DIR.mkdir(exist_ok=True)


def _get_client() -> httpx.AsyncClient:
    return get_http_client()


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    """Build one PNG chunk."""
    crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)


def _solid_color_png(width: int, height: int, rgb: tuple[int, int, int]) -> bytes:
    """Create a small valid RGB PNG without external dependencies."""
    width = max(1, int(width))
    height = max(1, int(height))
    r, g, b = [max(0, min(255, int(c))) for c in rgb]

    row = bytes([r, g, b]) * width
    raw = b"".join(b"\x00" + row for _ in range(height))  # no PNG filters
    compressed = zlib.compress(raw, level=9)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)  # RGB8

    return b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", compressed) + _png_chunk(b"IEND", b"")


def _save_placeholder_image(
    asset_id: str,
    subdir: str,
    width: int,
    height: int,
    rgb: tuple[int, int, int],
) -> str:
    """Save a local fallback image and return API URL."""
    filename = f"{asset_id}.png"
    filepath = STUDIO_DIR / subdir / filename
    filepath.write_bytes(_solid_color_png(width, height, rgb))
    return f"/api/v1/ai-studio/files/{subdir}/{filename}"


# ── LLM helpers ──────────────────────────────────────────────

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


async def _save_hf_flux_image(
    *,
    prompt: str,
    subdir: str,
    width: int,
    height: int,
    asset_id: str,
) -> str | None:
    """Generate and save a Studio image through HF FLUX.1-schnell."""
    hf_token = get_store().get_ai_token("hf_api_token")
    if not hf_token:
        return None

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
                "inputs": prompt.strip(),
                "parameters": {
                    "width": _bounded_hf_dimension(width),
                    "height": _bounded_hf_dimension(height),
                    "num_inference_steps": 4,
                },
            },
            request_timeout=120.0,
            max_attempts=2,
        )
        if not resp.content:
            logger.warning("AI Studio HF image generation returned empty body")
            return None
        extension = _image_extension_from_content_type(resp.headers.get("content-type"))
        filename = f"{asset_id}{extension}"
        directory = STUDIO_DIR / subdir
        directory.mkdir(parents=True, exist_ok=True)
        filepath = directory / filename
        await asyncio.to_thread(filepath.write_bytes, resp.content)
        return f"/api/v1/ai-studio/files/{subdir}/{filename}"
    except Exception as exc:
        logger.warning(
            "AI Studio HF image generation unavailable model=%s type=%s",
            HF_IMAGE_GENERATION_MODEL,
            type(exc).__name__,
        )
        return None


def _openrouter_models() -> list[str]:
    """Return the project-pinned best free OpenRouter model."""
    return [OPENROUTER_BEST_FREE_MODEL]


async def _call_openrouter(prompt: str, system: str = "") -> str | None:
    """Call OpenRouter chat completions for AI Studio text assets."""
    api_key = get_store().get_ai_token("openrouter_api_key")
    if not api_key:
        logger.warning("OPENROUTER_API_KEY not set, using AI Studio fallback")
        return None

    system_prompt = system or "You are a professional social-video scriptwriter. Return useful production-ready content."
    for model in _openrouter_models():
        try:
            payload = build_chat_payload(
                model=model,
                prompt=prompt,
                request_type="posts",
                system_prompt=system_prompt,
                max_tokens=4096,
            )
            resp = await ai_request(
                provider="openrouter",
                method="POST",
                url="https://openrouter.ai/api/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "HTTP-Referer": "https://socialnest.84.22.151.30.nip.io",
                    "X-Title": "Social Nest AI Studio",
                },
                json_data=payload,
                max_attempts=3,
            )
            data = resp.json()
            return data["choices"][0]["message"]["content"]
        except Exception:
            logger.warning("AI Studio OpenRouter free model failed model=%s", model)
    return None


async def _call_groq(prompt: str, system: str = "") -> str | None:
    """Compatibility wrapper routed through OpenRouter."""
    logger.info("Legacy AI Studio Groq helper routed through OpenRouter")
    return await _call_openrouter(prompt, system)


async def _call_gemini(prompt: str) -> str | None:
    """Compatibility wrapper routed through OpenRouter."""
    logger.info("Legacy AI Studio Gemini helper routed through OpenRouter")
    return await _call_openrouter(prompt)


async def _call_llm(prompt: str, system: str = "") -> str | None:
    """Call OpenRouter for AI Studio text generation."""
    return await _call_openrouter(prompt, system)


# ── 1. TEXT (OpenRouter) ──────────────────────────────────────


async def generate_text(req: StudioTextRequest) -> GeneratedAsset:
    """Generate text/script using OpenRouter or local fallback."""
    asset_id = _new_id()

    if AI_MOCK:
        return GeneratedAsset(
            id=asset_id,
            type="text",
            content=_mock_script(req.prompt, req.type),
            prompt=req.prompt,
        )

    type_instructions = {
        "script": 'Напиши сценарий для короткого видео (reels/shorts). Раздели на сцены с описанием визуала и текстом для озвучки. Формат JSON: {"title": "...", "scenes": [{"visual": "...", "voiceover": "...", "duration": 5}]}',
        "caption": 'Напиши привлекательную подпись для поста в соцсетях. Формат JSON: {"caption": "...", "hashtags": [...]}',
        "voiceover": 'Напиши текст для озвучки видео. Текст должен быть естественным для чтения вслух. Формат JSON: {"voiceover": "..."}',
        "description": 'Напиши описание для видео/контента. Формат JSON: {"description": "...", "tags": [...]}',
    }

    instruction = type_instructions.get(req.type, type_instructions["script"])
    full_prompt = f"{instruction}\n\nТема: {req.prompt}\nЯзык: {'русский' if req.language == 'ru' else 'английский'}"
    system = "Ты — профессиональный сценарист и SMM-эксперт. Отвечай строго в формате JSON."

    try:
        text = await _call_llm(full_prompt, system)
        if text:
            return GeneratedAsset(id=asset_id, type="text", content=text, prompt=req.prompt)
    except Exception as e:
        logger.error(f"Text generation error: {e}")

    return GeneratedAsset(
        id=asset_id,
        type="text",
        content=_mock_script(req.prompt, req.type),
        prompt=req.prompt,
    )


# ── 2. IMAGE (OpenRouter/local renderer) ──────────────────────


async def generate_image(req: StudioImageRequest) -> GeneratedAsset:
    """Create an AI Studio image asset through HF FLUX or local fallback."""
    asset_id = _new_id()

    style_map = {
        "photo": "realistic photography, high quality, professional",
        "illustration": "digital illustration, artistic, vibrant",
        "minimalist": "minimalist design, clean, simple",
        "cinematic": "cinematic shot, dramatic lighting, film still",
        "social": "social media visual, vibrant, eye-catching, modern",
    }
    style_suffix = style_map.get(req.style, style_map["social"])
    selected_instructions = build_selected_ai_setting_instructions([("image_style", req.style)])
    enhanced_prompt = req.prompt.strip() + build_ai_settings_prompt_block(
        [*selected_instructions, *req.setting_instructions],
        req.custom_ai_wishes,
    )
    full_prompt = f"{enhanced_prompt}, {style_suffix}"

    if not AI_MOCK:
        url = await _save_hf_flux_image(
            prompt=full_prompt,
            subdir="images",
            width=req.width,
            height=req.height,
            asset_id=asset_id,
        )
        if url:
            return GeneratedAsset(
                id=asset_id,
                type="image",
                url=url,
                content=f"Generated with {HF_IMAGE_GENERATION_MODEL} via Hugging Face.",
                prompt=full_prompt,
            )

    url = _save_placeholder_image(
        asset_id=asset_id,
        subdir="images",
        width=req.width,
        height=req.height,
        rgb=(79, 70, 229),
    )
    return GeneratedAsset(
        id=asset_id,
        type="image",
        url=url,
        content="Image fallback used because Hugging Face image generation is not configured or unavailable.",
        prompt=full_prompt,
    )


# ── 3. VOICE / TTS ───────────────────────────────────────────


async def generate_voice(req: StudioVoiceRequest) -> GeneratedAsset:
    """Generate voiceover using Google Translate TTS (free)."""
    asset_id = _new_id()

    if AI_MOCK:
        return GeneratedAsset(
            id=asset_id,
            type="voice",
            url=None,
            prompt=req.text,
            content="[Mock voiceover audio]",
            duration_seconds=len(req.text) / 15.0,
        )

    lang = "ru" if req.language == VoiceLanguage.RU else "en"

    try:
        client = _get_client()
        # Split text into chunks of ~200 chars (Google Translate TTS limit)
        chunks = _split_text_for_tts(req.text, max_chars=200)
        audio_parts: list[bytes] = []

        for chunk in chunks:
            encoded = quote(chunk)
            tts_url = f"https://translate.google.com/translate_tts?ie=UTF-8&q={encoded}&tl={lang}&client=tw-ob"
            resp = await client.get(tts_url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"})
            if resp.status_code == 200 and len(resp.content) > 100:
                audio_parts.append(resp.content)
            else:
                logger.warning(f"TTS chunk failed: {resp.status_code}")

        if audio_parts:
            # Concatenate MP3 parts
            combined = b"".join(audio_parts)
            filename = f"{asset_id}.mp3"
            filepath = STUDIO_DIR / "audio" / filename
            filepath.write_bytes(combined)
            # Estimate duration from MP3 size (~16kbps for Google TTS)
            duration = len(combined) / 2000.0
            url = f"/api/v1/ai-studio/files/audio/{filename}"
            return GeneratedAsset(
                id=asset_id,
                type="voice",
                url=url,
                prompt=req.text,
                duration_seconds=duration,
            )
        else:
            logger.error("All TTS chunks failed")
    except Exception as e:
        logger.error(f"Voice generation error: {e}")

    return GeneratedAsset(
        id=asset_id,
        type="voice",
        url=None,
        prompt=req.text,
        content="[TTS generation failed]",
    )


def _split_text_for_tts(text: str, max_chars: int = 200) -> list[str]:
    """Split text into chunks for TTS, respecting sentence boundaries."""
    sentences = []
    current = ""
    for char in text:
        current += char
        if char in ".!?;:" and len(current) > 10:
            sentences.append(current.strip())
            current = ""
    if current.strip():
        sentences.append(current.strip())

    chunks = []
    current_chunk = ""
    for sentence in sentences:
        if len(current_chunk) + len(sentence) + 1 <= max_chars:
            current_chunk = f"{current_chunk} {sentence}" if current_chunk else sentence
        else:
            if current_chunk:
                chunks.append(current_chunk)
            # If a single sentence is too long, split by words
            if len(sentence) > max_chars:
                words = sentence.split()
                sub = ""
                for w in words:
                    if len(sub) + len(w) + 1 <= max_chars:
                        sub = f"{sub} {w}" if sub else w
                    else:
                        if sub:
                            chunks.append(sub)
                        sub = w
                if sub:
                    current_chunk = sub
                else:
                    current_chunk = ""
            else:
                current_chunk = sentence
    if current_chunk:
        chunks.append(current_chunk)

    return chunks if chunks else [text[:max_chars]]


# ── 4. MUSIC ─────────────────────────────────────────────────


async def generate_music(req: StudioMusicRequest) -> GeneratedAsset:
    """Generate background music procedurally."""
    asset_id = _new_id()

    if AI_MOCK:
        return GeneratedAsset(
            id=asset_id,
            type="music",
            url=None,
            prompt=req.prompt,
            content="[Mock background music]",
            duration_seconds=float(req.duration_seconds),
        )

    try:
        duration = min(req.duration_seconds, 30)
        genre = req.genre.value if hasattr(req.genre, "value") else str(req.genre)
        audio_data = _generate_ambient_music(duration, genre)

        filename = f"{asset_id}.wav"
        filepath = STUDIO_DIR / "audio" / filename
        filepath.write_bytes(audio_data)
        url = f"/api/v1/ai-studio/files/audio/{filename}"
        return GeneratedAsset(
            id=asset_id,
            type="music",
            url=url,
            prompt=req.prompt,
            duration_seconds=float(duration),
        )
    except Exception as e:
        logger.error(f"Music generation error: {e}")
        return GeneratedAsset(
            id=asset_id,
            type="music",
            url=None,
            prompt=req.prompt,
            content="[Music generation failed]",
        )


def _generate_ambient_music(duration: float, genre: str) -> bytes:
    """Generate simple ambient music as WAV using sine wave synthesis."""
    sample_rate = 22050
    num_samples = int(sample_rate * duration)

    # Genre-based parameters
    genre_params: dict[str, Any] = {
        "pop": {"base_freq": 261.63, "chord": [1, 1.25, 1.5], "tempo": 2.0, "brightness": 0.5},
        "lofi": {"base_freq": 220.0, "chord": [1, 1.2, 1.5, 1.875], "tempo": 1.2, "brightness": 0.3},
        "cinematic": {"base_freq": 196.0, "chord": [1, 1.25, 1.5, 2.0], "tempo": 0.8, "brightness": 0.4},
        "electronic": {"base_freq": 293.66, "chord": [1, 1.333, 1.5], "tempo": 3.0, "brightness": 0.7},
        "ambient": {"base_freq": 174.61, "chord": [1, 1.5, 2.0, 3.0], "tempo": 0.5, "brightness": 0.2},
        "corporate": {"base_freq": 246.94, "chord": [1, 1.25, 1.5], "tempo": 1.8, "brightness": 0.4},
        "upbeat": {"base_freq": 329.63, "chord": [1, 1.25, 1.5], "tempo": 2.5, "brightness": 0.6},
    }
    params = genre_params.get(genre, genre_params["ambient"])
    base: float = params["base_freq"]
    chord: list[float] = params["chord"]
    tempo: float = params["tempo"]
    brightness: float = params["brightness"]

    samples = []
    for i in range(num_samples):
        t = i / sample_rate
        val = 0.0
        for j, ratio in enumerate(chord):
            freq = base * ratio
            # Add slight vibrato
            vibrato = 1.0 + 0.003 * math.sin(2 * math.pi * 4.5 * t + j)
            # Main tone
            val += math.sin(2 * math.pi * freq * vibrato * t) * (0.3 / (j + 1))
            # Harmonic for brightness
            if brightness > 0.3:
                val += math.sin(2 * math.pi * freq * 2 * vibrato * t) * brightness * 0.05

        # Slow amplitude modulation (pulsing)
        envelope = 0.6 + 0.4 * math.sin(2 * math.pi * tempo * 0.25 * t)
        val *= envelope

        # Fade in/out
        fade_samples = int(sample_rate * 0.5)
        if i < fade_samples:
            val *= i / fade_samples
        elif i > num_samples - fade_samples:
            val *= (num_samples - i) / fade_samples

        val = max(-1.0, min(1.0, val * 0.5))
        samples.append(int(val * 32767))

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(struct.pack(f"<{len(samples)}h", *samples))
    return buf.getvalue()


# ── 5. SOUND EFFECTS ─────────────────────────────────────────


async def generate_sound(req: StudioSoundRequest) -> GeneratedAsset:
    """Generate simple sound effects procedurally."""
    asset_id = _new_id()

    if AI_MOCK:
        return GeneratedAsset(
            id=asset_id,
            type="sound",
            url=None,
            prompt=req.prompt,
            content="[Mock sound effect]",
            duration_seconds=3.0,
        )

    try:
        audio_data = _generate_sound_effect(req.prompt)
        filename = f"{asset_id}.wav"
        filepath = STUDIO_DIR / "audio" / filename
        filepath.write_bytes(audio_data)
        duration = _get_wav_duration(audio_data)
        url = f"/api/v1/ai-studio/files/audio/{filename}"
        return GeneratedAsset(
            id=asset_id,
            type="sound",
            url=url,
            prompt=req.prompt,
            duration_seconds=duration,
        )
    except Exception as e:
        logger.error(f"Sound generation error: {e}")
        return GeneratedAsset(id=asset_id, type="sound", url=None, prompt=req.prompt)


def _generate_sound_effect(prompt: str) -> bytes:
    """Generate a sound effect based on the prompt description."""
    sample_rate = 22050
    prompt_lower = prompt.lower()

    # Match different sound types
    if any(w in prompt_lower for w in ["whoosh", "свист", "transition", "переход"]):
        return _synth_whoosh(sample_rate)
    elif any(w in prompt_lower for w in ["notification", "chime", "уведомлен", "звонок"]):
        return _synth_chime(sample_rate)
    elif any(w in prompt_lower for w in ["pop", "click", "клик", "щелч"]):
        return _synth_pop(sample_rate)
    elif any(w in prompt_lower for w in ["applause", "аплодисмент", "хлоп"]):
        return _synth_noise_burst(sample_rate, 2.0)
    elif any(w in prompt_lower for w in ["typing", "keyboard", "клавиатур"]):
        return _synth_typing(sample_rate)
    elif any(w in prompt_lower for w in ["shutter", "camera", "камер", "затвор"]):
        return _synth_shutter(sample_rate)
    elif any(w in prompt_lower for w in ["bell", "колокол"]):
        return _synth_bell(sample_rate)
    elif any(w in prompt_lower for w in ["water", "drop", "капл", "вод"]):
        return _synth_water_drop(sample_rate)
    else:
        return _synth_chime(sample_rate)


def _synth_whoosh(sr: int) -> bytes:
    dur = 0.8
    n = int(sr * dur)
    samples = []
    for i in range(n):
        t = i / sr
        progress = t / dur
        freq = 200 + 2000 * progress
        val = math.sin(2 * math.pi * freq * t) * 0.3
        val += random.uniform(-0.1, 0.1) * (1 - abs(progress - 0.5) * 2)
        env = math.sin(math.pi * progress) ** 0.5
        samples.append(int(max(-1, min(1, val * env)) * 32767))
    return _samples_to_wav(samples, sr)


def _synth_chime(sr: int) -> bytes:
    dur = 1.5
    n = int(sr * dur)
    freqs = [523.25, 659.25, 783.99]  # C5, E5, G5
    samples = []
    for i in range(n):
        t = i / sr
        val = sum(math.sin(2 * math.pi * f * t) * 0.2 for f in freqs)
        env = math.exp(-t * 3)
        samples.append(int(max(-1, min(1, val * env)) * 32767))
    return _samples_to_wav(samples, sr)


def _synth_pop(sr: int) -> bytes:
    dur = 0.15
    n = int(sr * dur)
    samples = []
    for i in range(n):
        t = i / sr
        freq = 800 * math.exp(-t * 30)
        val = math.sin(2 * math.pi * freq * t) * 0.5
        env = math.exp(-t * 20)
        samples.append(int(max(-1, min(1, val * env)) * 32767))
    return _samples_to_wav(samples, sr)


def _synth_noise_burst(sr: int, dur: float) -> bytes:
    n = int(sr * dur)
    samples = []
    for i in range(n):
        t = i / sr
        val = random.uniform(-0.15, 0.15)
        env = 0.8 + 0.2 * math.sin(2 * math.pi * 8 * t)
        fade = 1.0
        if t < 0.1:
            fade = t / 0.1
        elif t > dur - 0.2:
            fade = (dur - t) / 0.2
        samples.append(int(max(-1, min(1, val * env * fade)) * 32767))
    return _samples_to_wav(samples, sr)


def _synth_typing(sr: int) -> bytes:
    dur = 2.0
    n = int(sr * dur)
    samples = [0] * n
    # Random key presses
    for _ in range(15):
        pos = random.randint(0, n - int(sr * 0.05))
        freq = random.uniform(600, 1200)
        for j in range(int(sr * 0.04)):
            if pos + j < n:
                t = j / sr
                val = math.sin(2 * math.pi * freq * t) * 0.15 * math.exp(-t * 80)
                samples[pos + j] += int(val * 32767)
    samples = [max(-32767, min(32767, s)) for s in samples]
    return _samples_to_wav(samples, sr)


def _synth_shutter(sr: int) -> bytes:
    dur = 0.3
    n = int(sr * dur)
    samples = []
    for i in range(n):
        t = i / sr
        val = random.uniform(-0.3, 0.3) * math.exp(-t * 15)
        if t > 0.1:
            val += math.sin(2 * math.pi * 200 * t) * 0.1 * math.exp(-(t - 0.1) * 20)
        samples.append(int(max(-1, min(1, val)) * 32767))
    return _samples_to_wav(samples, sr)


def _synth_bell(sr: int) -> bytes:
    dur = 2.0
    n = int(sr * dur)
    freqs = [440, 880, 1320, 1760]
    amps = [0.3, 0.15, 0.08, 0.04]
    samples = []
    for i in range(n):
        t = i / sr
        val = sum(a * math.sin(2 * math.pi * f * t) for f, a in zip(freqs, amps, strict=False))
        env = math.exp(-t * 1.5)
        samples.append(int(max(-1, min(1, val * env)) * 32767))
    return _samples_to_wav(samples, sr)


def _synth_water_drop(sr: int) -> bytes:
    dur = 0.6
    n = int(sr * dur)
    samples = []
    for i in range(n):
        t = i / sr
        freq = 1200 * math.exp(-t * 8) + 200
        val = math.sin(2 * math.pi * freq * t) * 0.4
        env = math.exp(-t * 6) * math.sin(math.pi * min(t / 0.01, 1))
        samples.append(int(max(-1, min(1, val * env)) * 32767))
    return _samples_to_wav(samples, sr)


def _samples_to_wav(samples: list[int], sr: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(struct.pack(f"<{len(samples)}h", *samples))
    return buf.getvalue()


# ── 6. AVATAR ─────────────────────────────────────────────────


async def generate_avatar(req: StudioAvatarRequest) -> GeneratedAsset:
    """Create an avatar image through HF FLUX or local fallback."""
    asset_id = _new_id()

    style_prompts = {
        AvatarStyle.REALISTIC: "photorealistic portrait, professional headshot, studio lighting, sharp focus",
        AvatarStyle.CARTOON: "cartoon character portrait, vibrant colors, fun, friendly",
        AvatarStyle.ANIME: "anime style portrait, detailed, beautiful, high quality anime art",
        AvatarStyle.BUSINESS: "professional business portrait, corporate, confident, studio photo",
        AvatarStyle.CREATIVE: "creative artistic portrait, colorful, unique, modern art style",
    }
    gender_hint = {"male": "male person", "female": "female person", "neutral": "person"}

    full_prompt = f"{gender_hint.get(req.gender, 'person')}, {req.description}, {style_prompts.get(req.style, style_prompts[AvatarStyle.REALISTIC])}"

    if not AI_MOCK:
        url = await _save_hf_flux_image(
            prompt=full_prompt,
            subdir="avatars",
            width=512,
            height=512,
            asset_id=asset_id,
        )
        if url:
            return GeneratedAsset(
                id=asset_id,
                type="avatar",
                url=url,
                content=f"Generated with {HF_IMAGE_GENERATION_MODEL} via Hugging Face.",
                prompt=full_prompt,
            )

    url = _save_placeholder_image(
        asset_id=asset_id,
        subdir="avatars",
        width=512,
        height=512,
        rgb=(139, 92, 246),
    )
    return GeneratedAsset(
        id=asset_id,
        type="avatar",
        url=url,
        content="Avatar fallback used because Hugging Face image generation is not configured or unavailable.",
        prompt=full_prompt,
    )


# ── VIDEO ASSEMBLY (ffmpeg) ───────────────────────────────────


def _url_to_filepath(url: str | None) -> Path | None:
    if not url:
        return None
    """Convert an API URL like /api/v1/ai-studio/files/images/abc.png to a local path."""
    if not url:
        return None
    if url.startswith("/api/v1/ai-studio/files/"):
        rest = url.replace("/api/v1/ai-studio/files/", "")
        fp = STUDIO_DIR / rest
        return fp if fp.exists() else None
    if url.startswith("/api/v1/ai-images/file/"):
        rest = url.replace("/api/v1/ai-images/file/", "")
        fp = BASE_DIR / "data" / "ai_images" / rest
        return fp if fp.exists() else None
    return None


def _assemble_video(project: VideoProject) -> str | None:
    """Assemble a video from scene images + audio using ffmpeg.

    Creates a slideshow video with:
    - Each scene's image shown for its duration
    - Voice audio per scene
    - Background music mixed in
    Returns the URL path or None on failure.
    """
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        logger.warning("ffmpeg not found, skipping video assembly")
        return None

    # Keep temporary ffmpeg files inside project storage so this works in
    # restricted environments where system temp may be read-only.
    # Avoid tempfile ACL quirks on Windows by creating the directory ourselves.
    tmpdir_path = STUDIO_TMP_DIR / f"sn_video_{_new_id()}"
    tmpdir_path.mkdir(parents=True, exist_ok=True)
    tmpdir = str(tmpdir_path)
    try:
        scenes = project.scenes
        if not scenes:
            return None

        # Check that we have at least one image
        has_images = any(_url_to_filepath(s.image_url) for s in scenes)
        if not has_images:
            return None

        # Determine video dimensions from style
        if project.style == "social_reel":
            vw, vh = 1080, 1920
        else:
            vw, vh = 1920, 1080
        # Cap to 1024 to keep local rendering and video composition light.
        vw, vh = min(vw, 1024), min(vh, 1024)
        # Ensure even dimensions
        vw = vw if vw % 2 == 0 else vw - 1
        vh = vh if vh % 2 == 0 else vh - 1

        # Step 1: Create individual scene videos (image + voice)
        scene_videos = []
        for i, scene in enumerate(scenes):
            img_path = _url_to_filepath(scene.image_url)
            if not img_path:
                continue

            dur = max(scene.duration_seconds or 3.0, 2.0)
            voice_path = _url_to_filepath(scene.voice_url)
            scene_out = os.path.join(tmpdir, f"scene_{i}.mp4")

            if voice_path:
                # Image + voice. Audio is padded to fixed scene duration to keep
                # stream params compatible for concat.
                cmd = [
                    ffmpeg,
                    "-y",
                    "-loop",
                    "1",
                    "-i",
                    str(img_path),
                    "-i",
                    str(voice_path),
                    "-vf",
                    f"scale={vw}:{vh}:force_original_aspect_ratio=decrease,pad={vw}:{vh}:(ow-iw)/2:(oh-ih)/2:black",
                    "-af",
                    "apad",
                    "-r",
                    "30",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-pix_fmt",
                    "yuv420p",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "128k",
                    "-ar",
                    "44100",
                    "-ac",
                    "2",
                    "-movflags",
                    "+faststart",
                    "-t",
                    str(dur),
                    scene_out,
                ]
            else:
                # Image only, silent
                cmd = [
                    ffmpeg,
                    "-y",
                    "-loop",
                    "1",
                    "-i",
                    str(img_path),
                    "-f",
                    "lavfi",
                    "-i",
                    "anullsrc=r=44100:cl=stereo",
                    "-vf",
                    f"scale={vw}:{vh}:force_original_aspect_ratio=decrease,pad={vw}:{vh}:(ow-iw)/2:(oh-ih)/2:black",
                    "-r",
                    "30",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-pix_fmt",
                    "yuv420p",
                    "-c:a",
                    "aac",
                    "-ar",
                    "44100",
                    "-ac",
                    "2",
                    "-movflags",
                    "+faststart",
                    "-t",
                    str(dur),
                    scene_out,
                ]

            result = subprocess.run(cmd, capture_output=True, timeout=180)  # noqa: S603
            if result.returncode == 0 and os.path.exists(scene_out):
                scene_videos.append(scene_out)
            else:
                err = result.stderr.decode("utf-8", "replace")
                logger.error(f"ffmpeg scene {i} error: {err[-600:]}")

        if not scene_videos:
            return None

        # Step 2: Concatenate scene videos
        concat_list = os.path.join(tmpdir, "concat.txt")
        with open(concat_list, "w") as f:
            for sv in scene_videos:
                f.write(f"file '{sv}'\n")

        concat_out = os.path.join(tmpdir, "concat.mp4")
        cmd = [
            ffmpeg,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            concat_list,
            "-r",
            "30",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-ar",
            "44100",
            "-ac",
            "2",
            "-movflags",
            "+faststart",
            concat_out,
        ]
        result = subprocess.run(cmd, capture_output=True, timeout=240)  # noqa: S603
        if result.returncode != 0:
            err = result.stderr.decode("utf-8", "replace")
            logger.error(f"ffmpeg concat error: {err[-600:]}")
            return None

        # Step 3: Mix in background music (if available)
        music_path = _url_to_filepath(project.music_url)
        video_id = _new_id()
        final_filename = f"{video_id}.mp4"
        final_path = STUDIO_DIR / "video" / final_filename

        if music_path:
            cmd = [
                ffmpeg,
                "-y",
                "-i",
                concat_out,
                "-i",
                str(music_path),
                "-filter_complex",
                "[0:a]volume=1.0[voice];[1:a]volume=0.3[music];[voice][music]amix=inputs=2:duration=first[aout]",
                "-map",
                "0:v",
                "-map",
                "[aout]",
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-movflags",
                "+faststart",
                "-shortest",
                str(final_path),
            ]
            result = subprocess.run(cmd, capture_output=True, timeout=120)  # noqa: S603
            if result.returncode != 0:
                # Fallback: just copy without music
                logger.warning("ffmpeg music mix failed, using video without music")
                shutil.copy2(concat_out, str(final_path))
        else:
            shutil.copy2(concat_out, str(final_path))

        if final_path.exists() and final_path.stat().st_size > 0:
            return f"/api/v1/ai-studio/files/video/{final_filename}"
        return None

    except Exception as e:
        logger.error(f"Video assembly error: {e}")
        return None
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


# ── VIDEO PIPELINE ────────────────────────────────────────────


async def create_video_project(req: StudioVideoRequest) -> VideoProject:
    """Orchestrate all AI models to create a video project."""
    project_id = _new_id()
    project = VideoProject(
        id=project_id,
        title=req.topic[:60],
        topic=req.topic,
        status=VideoStatus.GENERATING,
        style=req.style,
    )

    try:
        # Step 1: Generate script
        script_req = StudioTextRequest(
            prompt=f"Создай сценарий видеоролика на тему: {req.topic}. "
            f"Стиль: {req.style}. Длительность: {req.duration_seconds} секунд. "
            f"Количество сцен: {req.num_scenes}. "
            f"Для каждой сцены укажи описание визуала и текст для озвучки.",
            type="script",
            language=req.language.value,
        )
        text_asset = await generate_text(script_req)
        project.assets.append(text_asset)
        project.script = text_asset.content

        # Parse scenes from script
        scenes = _parse_scenes(text_asset.content, req.num_scenes, req.duration_seconds)

        # Step 2 & 3: Generate images and voice in parallel per scene
        for i, scene in enumerate(scenes):
            tasks = []

            # Image for scene
            img_req = StudioImageRequest(
                prompt=scene["visual"],
                style="cinematic" if req.style in ("social_reel", "promo") else "social",
                width=1080 if req.style == "social_reel" else 1920,
                height=1920 if req.style == "social_reel" else 1080,
            )
            tasks.append(generate_image(img_req))

            # Voice for scene
            if req.voice_enabled and scene.get("voiceover"):
                voice_req = StudioVoiceRequest(
                    text=scene["voiceover"],
                    language=req.language,
                )
                tasks.append(generate_voice(voice_req))

            results = await asyncio.gather(*tasks, return_exceptions=True)

            img_asset = results[0] if not isinstance(results[0], BaseException) else None
            voice_asset = results[1] if len(results) > 1 and not isinstance(results[1], BaseException) else None

            video_scene = VideoScene(
                index=i,
                text=scene.get("voiceover", ""),
                image_url=img_asset.url if img_asset else None,
                voice_url=voice_asset.url if voice_asset else None,
                duration_seconds=scene.get("duration", req.duration_seconds / req.num_scenes),
            )
            project.scenes.append(video_scene)

            if img_asset:
                project.assets.append(img_asset)
            if voice_asset:
                project.assets.append(voice_asset)

        # Step 4: Generate music
        if req.music_enabled:
            style_music_prompts = {
                "social_reel": "trendy social media background, catchy, modern",
                "presentation": "professional presentation background, calm, corporate",
                "promo": "promotional video music, exciting, dynamic",
                "story": "storytelling background music, emotional, engaging",
            }
            music_req = StudioMusicRequest(
                prompt=style_music_prompts.get(req.style, "background music"),
                genre=req.music_genre,
                duration_seconds=req.duration_seconds,
            )
            music_asset = await generate_music(music_req)
            project.assets.append(music_asset)
            project.music_url = music_asset.url

        # Step 5: Generate avatar
        if req.avatar_enabled:
            avatar_req = StudioAvatarRequest(
                description=f"presenter for a video about {req.topic}",
                style=req.avatar_style,
            )
            avatar_asset = await generate_avatar(avatar_req)
            project.assets.append(avatar_asset)
            project.avatar_url = avatar_asset.url

        # Step 6: Assemble final video with ffmpeg
        project.status = VideoStatus.COMPOSING
        video_url: str | None = None
        try:
            video_url = await asyncio.get_event_loop().run_in_executor(None, _assemble_video, project)
            if video_url:
                project.video_url = video_url
                video_asset = GeneratedAsset(
                    id=_new_id(),
                    type="video",
                    url=video_url,
                    prompt=req.topic,
                )
                project.assets.append(video_asset)
        except Exception as e:
            logger.error(f"Video assembly error: {e}")
            project.error = f"Video assembly error: {e}"

        if video_url:
            project.status = VideoStatus.READY
        else:
            project.status = VideoStatus.FAILED
            if not project.error:
                project.error = "Final video could not be assembled. Check scene assets and ffmpeg logs."
        project.updated_at = __import__("datetime").datetime.now()

    except Exception as e:
        logger.error(f"Video pipeline error: {e}")
        project.status = VideoStatus.FAILED
        project.error = str(e)

    return project


# ── Helpers ───────────────────────────────────────────────────


def _parse_scenes(script_text: str | None, num_scenes: int, total_duration: float) -> list[dict[str, Any]]:
    """Parse scenes from LLM's JSON output, with fallback."""
    if script_text:
        import re

        cleaned = re.sub(r"^```(?:json)?\s*\n?", "", script_text.strip())
        cleaned = re.sub(r"\n?```\s*$", "", cleaned)
        try:
            data = json.loads(cleaned)
            if isinstance(data, dict) and "scenes" in data:
                return data["scenes"][:num_scenes]
        except (json.JSONDecodeError, KeyError):
            match = re.search(r"\{.*\}", cleaned, re.DOTALL)
            if match:
                try:
                    data = json.loads(match.group())
                    if "scenes" in data:
                        return data["scenes"][:num_scenes]
                except json.JSONDecodeError:
                    pass

    per_scene = total_duration / num_scenes
    return [
        {
            "visual": f"Scene {i + 1} visual for the topic",
            "voiceover": f"Сцена {i + 1}",
            "duration": per_scene,
        }
        for i in range(num_scenes)
    ]


def _get_wav_duration(data: bytes) -> float:
    """Get duration of WAV audio in seconds."""
    try:
        buf = io.BytesIO(data)
        with wave.open(buf, "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate()
            if rate > 0:
                return frames / rate
    except Exception:  # noqa: S110
        pass
    return 0.0


def _mock_script(topic: str, script_type: str) -> str:
    """Generate mock script content."""
    if script_type == "script":
        return json.dumps(
            {
                "title": f"Видео: {topic}",
                "scenes": [
                    {"visual": f"Яркая заставка с текстом '{topic}'", "voiceover": f"Привет! Сегодня поговорим о {topic}.", "duration": 5},
                    {"visual": f"Инфографика и ключевые факты о {topic}", "voiceover": f"Вот что важно знать о {topic}.", "duration": 5},
                    {"visual": "Призыв к действию, подписка", "voiceover": "Подписывайтесь и ставьте лайки!", "duration": 5},
                ],
            },
            ensure_ascii=False,
        )
    elif script_type == "caption":
        return json.dumps({"caption": f"{topic} — тренд сезона!", "hashtags": ["#контент", "#тренды"]}, ensure_ascii=False)
    elif script_type == "voiceover":
        return json.dumps({"voiceover": f"Сегодня мы поговорим о {topic}. Это действительно важная тема."}, ensure_ascii=False)
    else:
        return json.dumps({"description": f"Видео о {topic}", "tags": ["контент", "видео"]}, ensure_ascii=False)


# ── VIDEO FROM USER CLIP ──────────────────────────────────────


def _ffprobe_duration(path: Path) -> float:
    """Probe video duration in seconds using ffprobe. Returns 0 on failure."""
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return 0.0
    try:
        result = subprocess.run(  # noqa: S603
            [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
            capture_output=True,
            timeout=30,
        )
        if result.returncode == 0:
            return float(result.stdout.decode().strip() or 0)
    except Exception:  # noqa: S110
        pass
    return 0.0


def _has_audio_stream(path: Path) -> bool:
    """Return True if the media file contains at least one audio stream."""
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return False
    try:
        result = subprocess.run(  # noqa: S603
            [ffprobe, "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", str(path)],
            capture_output=True,
            timeout=30,
        )
        return result.returncode == 0 and bool(result.stdout.strip())
    except Exception:
        return False


async def _generate_voiceover_text(topic: str, duration: float, language: VoiceLanguage) -> str:
    """Ask the LLM for a ready-to-speak voiceover for the given topic and duration."""
    lang_label = "русском" if language == VoiceLanguage.RU else "английском"
    # Roughly 2.5 words/sec — steer the model toward a sensible length
    target_words = max(8, int(duration * 2.5))
    prompt = (
        f"Напиши короткий текст озвучки для видео длительностью {duration:.0f} секунд "
        f"на тему: «{topic}». Только сам текст для диктора, без сцен и разметки, "
        f"на {lang_label} языке, примерно {target_words} слов. "
        f"Не используй скобки, эмодзи и markdown."
    )
    asset = await generate_text(
        StudioTextRequest(
            prompt=prompt,
            type="voiceover",
            language=language.value,
            max_length=600,
        )
    )
    text = (asset.content or "").strip()
    # Strip possible JSON wrapping from prior prompt style
    if text.startswith("{"):
        try:
            data = json.loads(text)
            text = data.get("voiceover") or data.get("text") or text
        except Exception:  # noqa: S110
            pass
    return text or topic


async def create_video_from_clip(
    video_bytes: bytes,
    original_filename: str,
    script_text: str | None = None,
    topic: str | None = None,
    language: VoiceLanguage = VoiceLanguage.RU,
    music_enabled: bool = False,
    music_genre: MusicGenre = MusicGenre.CORPORATE,
    keep_original_audio: bool = True,
) -> VideoProject:
    """Take a user-uploaded video clip and add AI voiceover (+ optional music).

    Flow:
      1. Save the uploaded clip to disk.
      2. Derive voiceover text (provided script OR LLM-generated from topic).
      3. TTS the voiceover.
      4. Optionally generate background music.
      5. ffmpeg-mux: original video + voiceover (+ ducked original audio + music).
    """
    project_id = _new_id()
    project = VideoProject(
        id=project_id,
        title=(topic or script_text or original_filename or "Клип")[:60],
        topic=topic or "",
        status=VideoStatus.GENERATING,
        style="user_clip",
    )

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        project.status = VideoStatus.FAILED
        project.error = "ffmpeg не найден на сервере"
        return project

    # 1) Persist source clip
    src_ext = Path(original_filename or "clip.mp4").suffix.lower()
    if src_ext not in {".mp4", ".mov", ".webm", ".mkv", ".m4v", ".avi"}:
        src_ext = ".mp4"
    src_id = _new_id()
    src_filename = f"src_{src_id}{src_ext}"
    src_path = STUDIO_DIR / "video" / src_filename
    src_path.write_bytes(video_bytes)

    duration = _ffprobe_duration(src_path)
    if duration <= 0:
        project.status = VideoStatus.FAILED
        project.error = "Не удалось прочитать длительность видео"
        return project
    src_has_audio = _has_audio_stream(src_path)

    try:
        # 2) Determine voiceover text
        voice_text = (script_text or "").strip()
        if not voice_text and topic:
            voice_text = await _generate_voiceover_text(topic, duration, language)
        project.script = voice_text or None

        # 3) TTS
        voice_asset = None
        if voice_text:
            voice_asset = await generate_voice(
                StudioVoiceRequest(
                    text=voice_text,
                    language=language,
                )
            )
            if voice_asset and voice_asset.url:
                project.assets.append(voice_asset)

        # 4) Music
        music_asset = None
        if music_enabled:
            music_asset = await generate_music(
                StudioMusicRequest(
                    prompt="background music for user video",
                    genre=music_genre,
                    duration_seconds=max(5, int(duration)),
                )
            )
            if music_asset and music_asset.url:
                project.assets.append(music_asset)
                project.music_url = music_asset.url

        # 5) ffmpeg mux
        project.status = VideoStatus.COMPOSING
        final_id = _new_id()
        final_filename = f"{final_id}.mp4"
        final_path = STUDIO_DIR / "video" / final_filename

        voice_path = _url_to_filepath(voice_asset.url) if voice_asset else None
        music_path = _url_to_filepath(music_asset.url) if music_asset else None

        audio_inputs: list[str] = []  # ffmpeg -i args
        filter_parts: list[str] = []
        mix_labels: list[str] = []

        input_idx = 1  # 0 is the video
        if src_has_audio and keep_original_audio:
            # Duck original audio when voiceover present
            orig_vol = "0.25" if voice_path else "1.0"
            filter_parts.append(f"[0:a]volume={orig_vol}[a_src]")
            mix_labels.append("[a_src]")

        if voice_path:
            audio_inputs += ["-i", str(voice_path)]
            filter_parts.append(f"[{input_idx}:a]volume=1.6[a_voice]")
            mix_labels.append("[a_voice]")
            input_idx += 1

        if music_path:
            audio_inputs += ["-i", str(music_path)]
            music_vol = "0.15" if voice_path else "0.4"
            filter_parts.append(f"[{input_idx}:a]volume={music_vol},aloop=loop=-1:size=2e9[a_music]")
            mix_labels.append("[a_music]")
            input_idx += 1

        cmd = [ffmpeg, "-y", "-i", str(src_path)] + audio_inputs

        if mix_labels:
            if len(mix_labels) == 1:
                # Single source — just map it directly after any volume filter
                filter_complex = ";".join(filter_parts) if filter_parts else None
                if filter_complex:
                    cmd += ["-filter_complex", filter_complex, "-map", "0:v", "-map", mix_labels[0]]
                else:
                    cmd += ["-map", "0:v", "-map", f"{mix_labels[0]}"]
            else:
                mix_in = "".join(mix_labels)
                filter_parts.append(f"{mix_in}amix=inputs={len(mix_labels)}:duration=first:dropout_transition=0[aout]")
                cmd += ["-filter_complex", ";".join(filter_parts), "-map", "0:v", "-map", "[aout]"]
            cmd += [
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-b:a",
                "160k",
                "-ar",
                "44100",
                "-ac",
                "2",
                "-shortest",
                "-movflags",
                "+faststart",
                str(final_path),
            ]
        else:
            # No audio sources at all — just remux
            cmd += [
                "-map",
                "0:v",
                "-c:v",
                "copy",
                "-an",
                "-movflags",
                "+faststart",
                str(final_path),
            ]

        result = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: subprocess.run(cmd, capture_output=True, timeout=600),  # noqa: S603
        )
        if result.returncode != 0:
            err = result.stderr.decode("utf-8", "replace")
            logger.error(f"video-from-clip ffmpeg error: {err[-800:]}")
            # Retry once re-encoding video (copy can fail on unusual inputs)
            # Simpler: rebuild with -c:v libx264
            if "-c:v" in cmd:
                ci = cmd.index("-c:v")
                cmd[ci + 1] = "libx264"
                cmd.insert(ci + 2, "-preset")
                cmd.insert(ci + 3, "veryfast")
                cmd.insert(ci + 4, "-pix_fmt")
                cmd.insert(ci + 5, "yuv420p")
            result = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: subprocess.run(cmd, capture_output=True, timeout=900),  # noqa: S603
            )
            if result.returncode != 0:
                err2 = result.stderr.decode("utf-8", "replace")
                logger.error(f"video-from-clip retry ffmpeg error: {err2[-800:]}")
                project.status = VideoStatus.FAILED
                project.error = "Сборка видео не удалась (ffmpeg). Проверьте формат файла."
                return project

        if final_path.exists() and final_path.stat().st_size > 0:
            video_url = f"/api/v1/ai-studio/files/video/{final_filename}"
            project.video_url = video_url
            project.assets.append(
                GeneratedAsset(
                    id=_new_id(),
                    type="video",
                    url=video_url,
                    prompt=topic or script_text or "",
                    duration_seconds=duration,
                )
            )
            project.scenes.append(
                VideoScene(
                    index=0,
                    text=voice_text or "",
                    image_url=None,
                    voice_url=voice_asset.url if voice_asset else None,
                    duration_seconds=duration,
                )
            )
            project.status = VideoStatus.READY
        else:
            project.status = VideoStatus.FAILED
            project.error = "Выходное видео не создано"

        project.updated_at = __import__("datetime").datetime.now()
    except Exception as e:
        logger.error(f"create_video_from_clip error: {e}")
        project.status = VideoStatus.FAILED
        project.error = str(e)

    return project
