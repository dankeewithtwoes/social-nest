"""n8n Hugging Face workflow launcher and callback endpoints."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import html
import json
import logging
import mimetypes
import shutil
import subprocess
import tempfile
import textwrap
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.api.auth import get_current_user
from app.config import (
    BASE_DIR,
    HF_FREE_ONLY,
    N8N_BLOG_FACTORY_WEBHOOK_URL,
    N8N_NEWSROOM_WEBHOOK_URL,
    N8N_REQUEST_TIMEOUT_SEC,
    N8N_SOCIAL_PUBLISH_WEBHOOK_URL,
    N8N_VIDEO_WEBHOOK_URL,
    N8N_WEBHOOK_SECRET,
    SITE_API_TOKEN,
)
from app.models.auth import User
from app.models.enums import MediaType, NotificationType, Platform
from app.models.post import MediaItem
from app.services import notification_service
from app.services.http_client import get_http_client
from app.store.store import store

logger = logging.getLogger(__name__)


def _unwrap_secret(value: Any) -> str | None:
    """Return raw string from SecretStr or plain str."""
    if value is None:
        return None
    if hasattr(value, "get_secret_value"):
        return value.get_secret_value()
    return str(value)

N8N_WORKFLOWS: dict[str, dict[str, Any]] = {
    "social_publish": {
        "id": "social_publish",
        "title": "Social publish worker",
        "description": (
            "Публикует готовые посты через n8n и возвращает статус публикации "
            "обратно в Social Nest."
        ),
        "url": N8N_SOCIAL_PUBLISH_WEBHOOK_URL,
        "type": "social_publish",
    },
    "video": {
        "id": "video",
        "title": "Free AI video worker",
        "description": (
            "Генерирует сценарий и бесплатный mp4 локально через backend/ffmpeg, "
            "без Hugging Face billing."
        ),
        "url": N8N_VIDEO_WEBHOOK_URL,
        "type": "video",
    },
    "newsroom": {
        "id": "newsroom",
        "title": "Free local newsroom worker",
        "description": "Собирает новости/RSS и готовит черновики локально, без платных AI API.",
        "url": N8N_NEWSROOM_WEBHOOK_URL,
        "type": "newsroom",
    },
    "blog_factory": {
        "id": "blog_factory",
        "title": "Free local blog factory worker",
        "description": (
            "Генерирует контент-план, тексты и SEO локально; картинки только по "
            "generateImages/withImages/createImages."
        ),
        "url": N8N_BLOG_FACTORY_WEBHOOK_URL,
        "type": "blog_factory",
    },
}

N8N_MODEL_HINTS: dict[str, dict[str, str]] = {
    "social_publish": {
        "publisher": "n8n-social-publisher",
        "status": "social-nest-post-status",
    },
    "video": {
        "text": "Qwen/Qwen3-4B-Instruct-2507",
        "video": "ai-studio-hf-flux-slideshow",
    },
    "newsroom": {
        "text": "Qwen/Qwen3-4B-Instruct-2507",
        "rss": "backend-rss-collector",
    },
    "blog_factory": {
        "text": "Qwen/Qwen3-4B-Instruct-2507",
        "image": "black-forest-labs/FLUX.1-schnell",
    },
}

HF_TEXT_MODEL = "Qwen/Qwen3-4B-Instruct-2507"
HF_CHAT_MODEL = "Qwen/Qwen3-4B-Instruct-2507:fastest"
HF_IMAGE_MODEL = "black-forest-labs/FLUX.1-schnell"
HF_FREE_TEXT_MODELS = {HF_TEXT_MODEL, HF_CHAT_MODEL}
HF_FREE_FALLBACK_STATUSES = {402, 429, 503}

IMAGE_STYLE_PROMPTS: dict[str, str] = {
    "modern_saas": "modern SaaS editorial, clean product-marketing visual, crisp shapes, premium interface mood",
    "photoreal": "photorealistic commercial photography, natural light, realistic people and workspace, high quality",
    "minimalist": "minimalist editorial design, lots of whitespace, geometric composition, restrained colors",
    "illustration": "bright digital illustration, friendly shapes, expressive but professional social media style",
    "cyberpunk": "futuristic neon technology visual, high contrast, dynamic lighting, cyberpunk mood",
    "warm_editorial": "warm editorial magazine style, human, soft light, tasteful color palette",
}

N8N_DIR = BASE_DIR / "data" / "n8n"
N8N_VIDEO_DIR = N8N_DIR / "video"
N8N_IMAGE_DIR = N8N_DIR / "images"
N8N_VIDEO_DIR.mkdir(exist_ok=True, parents=True)
N8N_IMAGE_DIR.mkdir(exist_ok=True, parents=True)
N8N_JOBS_FILE = N8N_DIR / "jobs.json"

router = APIRouter(prefix="/n8n", tags=["n8n"])
public_router = APIRouter(prefix="/n8n", tags=["n8n-public"])
callback_router = APIRouter(prefix="/n8n", tags=["n8n"])
internal_router = APIRouter(prefix="/api/internal", tags=["n8n-internal"])

def _load_jobs_from_disk() -> dict[str, dict[str, Any]]:
    if not N8N_JOBS_FILE.exists():
        return {}
    try:
        raw = json.loads(N8N_JOBS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    jobs = raw.get("jobs") if isinstance(raw, dict) else raw
    if not isinstance(jobs, list):
        return {}
    return {
        str(job.get("jobId")): job
        for job in jobs
        if isinstance(job, dict) and job.get("jobId")
    }


_N8N_JOBS: dict[str, dict[str, Any]] = _load_jobs_from_disk()


class N8NLaunchRequest(BaseModel):
    payload: dict[str, Any] = Field(default_factory=dict)
    site_base_url: str | None = None
    project_id: str | None = None


class N8NVideoScriptRequest(BaseModel):
    payload: dict[str, Any] = Field(default_factory=dict)
    site_base_url: str | None = None
    project_id: str | None = None


def _now() -> str:
    return datetime.now().isoformat()


def _safe_json(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return _safe_json(value.model_dump())
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): _safe_json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_safe_json(v) for v in value]
    if isinstance(value, tuple):
        return [_safe_json(v) for v in value]
    return value


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _walk_dicts(value: Any) -> list[dict[str, Any]]:
    """Return every nested dict so n8n can send results in flexible shapes."""
    found: list[dict[str, Any]] = []
    stack = [value]
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            found.append(current)
            stack.extend(current.values())
        elif isinstance(current, list):
            stack.extend(current)
    return found


def _dedupe_dicts(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for item in items:
        marker = json.dumps(_safe_json(item), ensure_ascii=False, sort_keys=True, default=str)
        if marker in seen:
            continue
        seen.add(marker)
        unique.append(item)
    return unique


def _pick_text(*values: Any) -> str:
    for value in values:
        text = _compact_text(value)
        if text:
            return text
    return ""


def _normalize_video_artifact(item: dict[str, Any]) -> dict[str, Any] | None:
    url = item.get("videoUrl") or item.get("video_url")
    filename = _pick_text(item.get("filename"), item.get("fileName"))
    if not url:
        generic_url = item.get("url")
        looks_like_video = (
            str(item.get("type", "")).lower() == "video"
            or filename.lower().endswith((".mp4", ".webm", ".mov", ".m4v"))
            or str(generic_url or "").lower().endswith((".mp4", ".webm", ".mov", ".m4v"))
        )
        if looks_like_video:
            url = generic_url
    if not url:
        return None
    return {
        "url": str(url),
        "filename": filename or Path(str(url)).name,
        "title": _pick_text(item.get("title"), item.get("name"), item.get("topic")),
        "model": _pick_text(item.get("model"), item.get("videoModel")),
        "provider": _pick_text(item.get("aiProvider"), item.get("provider")),
        "sizeBytes": item.get("sizeBytes") or item.get("size_bytes"),
    }


def _looks_like_content_plan_item(item: dict[str, Any]) -> bool:
    content_keys = {
        "post_text",
        "postText",
        "article_markdown",
        "articleMarkdown",
        "image_prompt",
        "imagePrompt",
        "rubric",
        "day",
    }
    return bool(content_keys.intersection(item.keys()))


def _normalize_content_plan_row(item: dict[str, Any], index: int) -> dict[str, Any] | None:
    title = _pick_text(item.get("title"), item.get("headline"), item.get("topic"), item.get("name"))
    post_text = _pick_text(
        item.get("postText"),
        item.get("post_text"),
        item.get("caption"),
        item.get("text"),
        item.get("article_markdown"),
        item.get("articleMarkdown"),
        item.get("excerpt"),
    )
    day = item.get("day") or item.get("number") or item.get("index")
    if not title and not post_text and day is None:
        return None
    image_value = item.get("image") if isinstance(item.get("image"), dict) else {}
    image_url = _pick_text(
        item.get("imageUrl"),
        item.get("image_url"),
        item.get("mediaUrl"),
        item.get("media_url"),
        item.get("assetUrl"),
        item.get("asset_url"),
        image_value.get("url") if isinstance(image_value, dict) else None,
    )
    return {
        "id": _pick_text(item.get("id"), item.get("postId"), item.get("taskId")) or f"row-{index}",
        "day": day,
        "date": _pick_text(item.get("date"), item.get("publish_date"), item.get("publishDate"), item.get("scheduled_at")),
        "publishTime": _pick_text(item.get("publishTime"), item.get("publish_time"), item.get("time")),
        "title": title or f"Пост {index}",
        "platform": _pick_text(item.get("platform"), item.get("channel"), item.get("recommended_platform")),
        "rubric": _pick_text(item.get("rubric"), item.get("section"), item.get("category")),
        "format": _pick_text(item.get("format"), item.get("post_format"), item.get("contentType")),
        "hook": _pick_text(item.get("hook"), item.get("opening")),
        "cta": _pick_text(item.get("cta"), item.get("callToAction"), item.get("call_to_action")),
        "hashtags": item.get("hashtags") if isinstance(item.get("hashtags"), list) else [],
        "status": _pick_text(item.get("status"), item.get("review_status")),
        "postText": post_text,
        "article": _pick_text(item.get("articleMarkdown"), item.get("article_markdown")),
        "excerpt": _pick_text(item.get("excerpt"), item.get("summary")),
        "imageUrl": image_url,
        "imagePrompt": _pick_text(item.get("imagePrompt"), item.get("image_prompt")),
        "imageModel": _pick_text(item.get("imageModel"), item.get("image_model"), image_value.get("model") if isinstance(image_value, dict) else None),
        "imageProvider": _pick_text(item.get("imageProvider"), item.get("image_provider"), image_value.get("provider") if isinstance(image_value, dict) else None),
        "imageStatus": _pick_text(item.get("imageStatus"), item.get("image_status"), image_value.get("status") if isinstance(image_value, dict) else None),
        "sourceUrl": _pick_text(item.get("sourceUrl"), item.get("source_url"), item.get("url"), item.get("link")),
    }


def _content_plan_candidates(item: dict[str, Any]) -> list[Any]:
    candidates: list[Any] = []
    for key in ("contentPlanRows", "plan"):
        value = item.get(key)
        if isinstance(value, list):
            candidates.append(value)
    for key in ("contentPlan", "contentPlanWithMedia", "plan"):
        value = item.get(key)
        if isinstance(value, dict):
            candidates.extend(_content_plan_candidates(value))
            items = value.get("items")
            if isinstance(items, list):
                candidates.append(items)
    return candidates


def _normalize_rss_item(item: dict[str, Any], index: int) -> dict[str, Any] | None:
    if _looks_like_content_plan_item(item):
        return None
    url = _pick_text(item.get("url"), item.get("link"), item.get("guid"))
    title = _pick_text(item.get("title"), item.get("headline"), item.get("name"))
    if not url and not title:
        return None
    if not (url or item.get("source") or item.get("published") or item.get("published_at")):
        return None
    return {
        "id": _pick_text(item.get("id"), item.get("guid")) or f"rss-{index}",
        "title": title or url,
        "source": _pick_text(item.get("source"), item.get("feedTitle"), item.get("feed_title"), item.get("feed")),
        "url": url,
        "summary": _pick_text(item.get("summary"), item.get("excerpt"), item.get("description")),
        "publishedAt": _pick_text(item.get("publishedAt"), item.get("published_at"), item.get("published")),
        "status": _pick_text(item.get("status")) or "collected",
    }


def _rss_candidates(item: dict[str, Any]) -> list[Any]:
    candidates: list[Any] = []
    for key in ("rssItems", "entries", "items", "sources"):
        value = item.get(key)
        if isinstance(value, list):
            candidates.append(value)
    return candidates


def _normalize_created_post(item: dict[str, Any], index: int) -> dict[str, Any] | None:
    post_id = _pick_text(item.get("postId"), item.get("id"), item.get("taskId"))
    title = _pick_text(item.get("title"), item.get("content"), item.get("text"))
    if not post_id and not title:
        return None
    post_value = item.get("post") if isinstance(item.get("post"), dict) else {}
    media_items = item.get("media") if isinstance(item.get("media"), list) else post_value.get("media", [])  # type: ignore
    image_url = _pick_text(item.get("imageUrl"), item.get("image_url"), post_value.get("tg_photo_url"), post_value.get("vk_photo_url"))  # type: ignore
    if not image_url and isinstance(media_items, list):
        for media in media_items:
            if isinstance(media, dict):
                image_url = _pick_text(media.get("url"), media.get("thumbnail_url"))
                if image_url:
                    break
    return {
        "postId": post_id or f"post-{index}",
        "title": title[:140],
        "status": _pick_text(item.get("status"), item.get("review_status")),
        "platforms": item.get("platforms") or _as_list(item.get("platform") or item.get("channel")),
        "imageUrl": image_url,
    }


def _created_post_candidates(item: dict[str, Any]) -> list[Any]:
    candidates: list[Any] = []
    for key in ("createdPosts", "drafts", "tasks"):
        value = item.get(key)
        if isinstance(value, list):
            candidates.append(value)
    return candidates


def _collect_warnings(job: dict[str, Any]) -> list[str]:
    warnings: list[str] = []
    for item in _walk_dicts(job):
        for warning in _as_list(item.get("warnings")) + _as_list(item.get("warning")):
            text = _compact_text(warning)
            if text and not _suppress_hf_free_warning(text):
                warnings.append(text)
        error = item.get("error")
        if error:
            text = _compact_text(error) or json.dumps(_safe_json(error), ensure_ascii=False)
            if text and not _suppress_hf_free_warning(text):
                warnings.append(text)
        status_code = item.get("statusCode") or item.get("status_code")
        if status_code:
            warning = _hf_free_status_warning(status_code)
            if warning and not _suppress_hf_free_warning(warning):
                warnings.append(warning)
    return list(dict.fromkeys(warnings))


def normalize_n8n_job_for_display(job: dict[str, Any]) -> dict[str, Any]:
    """Add stable UI-facing artifacts while preserving the raw n8n event log."""
    safe_job = _redact_n8n_debug_value(_safe_json(job))
    dicts = _walk_dicts(safe_job)
    requested_days = _requested_days_from_job(safe_job)

    video = None
    for item in dicts:
        video = _normalize_video_artifact(item)
        if video:
            break

    content_rows: list[dict[str, Any]] = []
    for item in dicts:
        for candidate in _content_plan_candidates(item):
            for index, row in enumerate(_as_list(candidate), start=len(content_rows) + 1):
                if isinstance(row, dict):
                    normalized = _normalize_content_plan_row(row, index)
                    if normalized:
                        content_rows.append(normalized)
    content_rows = _limit_content_plan_rows(_dedupe_dicts(content_rows), requested_days)

    rss_items: list[dict[str, Any]] = []
    for item in dicts:
        for candidate in _rss_candidates(item):
            for index, rss_item in enumerate(_as_list(candidate), start=len(rss_items) + 1):
                if isinstance(rss_item, dict):
                    normalized = _normalize_rss_item(rss_item, index)
                    if normalized:
                        rss_items.append(normalized)
    rss_items = _dedupe_dicts(rss_items)

    created_posts: list[dict[str, Any]] = []
    for item in dicts:
        for candidate in _created_post_candidates(item):
            for index, created_post in enumerate(_as_list(candidate), start=len(created_posts) + 1):
                if isinstance(created_post, dict):
                    normalized = _normalize_created_post(created_post, index)
                    if normalized:
                        created_posts.append(normalized)
    created_posts = _limit_content_plan_rows(_dedupe_dicts(created_posts), requested_days)

    artifacts = {
        "video": video,
        "contentPlanRows": content_rows,
        "rssItems": rss_items,
        "createdPosts": created_posts,
        "warnings": _collect_warnings(safe_job),
    }
    return {
        **safe_job,
        **artifacts,
        "artifacts": artifacts,
    }


def _redact_n8n_debug_value(value: Any) -> Any:
    """Keep debug payloads useful without exposing tokens in the browser."""
    sensitive_keys = {
        "authorization",
        "x-n8n-secret",
        "x_n8n_secret",
        "n8nsecret",
        "siteapitoken",
        "site_api_token",
        "hf_api_token",
        "hfapitoken",
        "api_key",
        "apikey",
        "password",
        "secret",
        "token",
    }
    if isinstance(value, dict):
        redacted: dict[str, Any] = {}
        for key, item in value.items():
            key_text = str(key)
            normalized = key_text.lower().replace("-", "_")
            if normalized in sensitive_keys or normalized.endswith("token") or normalized.endswith("secret"):
                redacted[key_text] = "[redacted]"
            else:
                redacted[key_text] = _redact_n8n_debug_value(item)
        return redacted
    if isinstance(value, list):
        return [_redact_n8n_debug_value(item) for item in value]
    if isinstance(value, str) and value.lower().startswith("bearer "):
        return "Bearer [redacted]"
    return value


def _suppress_hf_free_warning(text: str) -> bool:
    if not HF_FREE_ONLY:
        return False
    normalized = text.lower()
    return (
        "hugging face free/serverless returned http 402" in normalized
        or "hugging face free/serverless returned http 429" in normalized
        or "hugging face free/serverless returned http 503" in normalized
    )


def _save_jobs_to_disk() -> None:
    jobs = sorted(_N8N_JOBS.values(), key=lambda job: job.get("updatedAt", ""), reverse=True)[:100]
    tmp_path = N8N_JOBS_FILE.with_suffix(".json.tmp")
    try:
        tmp_path.write_text(json.dumps({"jobs": jobs}, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp_path.replace(N8N_JOBS_FILE)
    except OSError:
        logger.exception("Failed to persist n8n jobs to %s", N8N_JOBS_FILE)


def _record_event(job_id: str, event: dict[str, Any]) -> dict[str, Any]:
    job = _N8N_JOBS.setdefault(
        job_id,
        {
            "jobId": job_id,
            "status": "created",
            "progress": 0,
            "stage": "created",
            "events": [],
            "createdAt": _now(),
            "updatedAt": _now(),
        },
    )
    safe_event = _redact_n8n_debug_value(_safe_json({"receivedAt": _now(), **event}))
    job["events"].append(safe_event)
    job["updatedAt"] = _now()
    for key in ("type", "status", "stage", "progress", "aiProvider", "result", "error", "warnings"):
        if key in safe_event:
            job[key] = safe_event[key]
    job.update({k: v for k, v in normalize_n8n_job_for_display(job).items() if k in {"video", "contentPlanRows", "rssItems", "createdPosts", "warnings", "artifacts"}})
    _save_jobs_to_disk()
    return job


def _public_workflow(workflow_id: str) -> dict[str, Any]:
    workflow = N8N_WORKFLOWS[workflow_id]
    release_warnings = []
    webhook_url = str(workflow["url"])
    if "/webhook-test/" in webhook_url:
        release_warnings.append(
            "Workflow uses an n8n test webhook URL; activate it and switch to /webhook/ "
            "before release."
        )
    return (
        {k: v for k, v in workflow.items() if k != "url"}
        | {
            "webhookUrl": webhook_url,
            "freeOnly": HF_FREE_ONLY,
            "modelHints": N8N_MODEL_HINTS.get(workflow_id, {}),
            "releaseReady": not release_warnings,
            "releaseWarnings": release_warnings,
        }
    )


def get_n8n_job_records() -> list[dict[str, Any]]:
    """Return raw n8n job records for owner analytics."""
    return list(_N8N_JOBS.values())


def get_n8n_workflow_records() -> list[dict[str, Any]]:
    """Return public n8n workflow configuration for owner analytics."""
    return [_public_workflow(workflow_id) for workflow_id in N8N_WORKFLOWS]


def _resolve_public_file(base_dir: Path, filename: str, missing_message: str) -> Path:
    """Resolve a public artifact filename while preventing path traversal."""
    safe_name = Path(filename).name
    if not safe_name or safe_name != filename:
        raise HTTPException(400, "Invalid filename")
    filepath = (base_dir / safe_name).resolve()
    try:
        filepath.relative_to(base_dir.resolve())
    except ValueError:
        raise HTTPException(400, "Invalid filename") from None
    if not filepath.exists():
        raise HTTPException(404, missing_message)
    return filepath


def _default_site_base_url(request: Request) -> str:
    return str(request.base_url).rstrip("/")


def _parse_jsonish(value: str | None) -> Any:
    if not value:
        return None
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return value


def _compact_text(value: Any, fallback: str = "") -> str:
    text = str(value or fallback or "").strip()
    return " ".join(text.split())


def _safe_hf_chat_model(value: Any) -> str:
    model = _compact_text(value)
    return model if model in HF_FREE_TEXT_MODELS else HF_CHAT_MODEL


def _safe_hf_generation_model(value: Any) -> str:
    model = _compact_text(value)
    return model if model == HF_TEXT_MODEL else HF_TEXT_MODEL


def _wrap_video_text(text: str) -> str:
    compact = _compact_text(text, "Social Nest free video")
    compact = compact[:420]
    return "\n".join(textwrap.wrap(compact, width=34, max_lines=7, placeholder="..."))


def _ffmpeg_fontfile() -> str | None:
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
    ):
        if Path(path).exists():
            return path
    return None


def _video_script_from_body(body: dict[str, Any]) -> dict[str, Any]:
    payload = _payload_from_body(body)
    for source in (body, payload):
        script = source.get("script") if isinstance(source, dict) else None
        if isinstance(script, dict):
            return script
    return {}


def _video_reference_context(payload: dict[str, Any]) -> dict[str, Any]:
    references = payload.get("references") if isinstance(payload.get("references"), dict) else {}
    urls = payload.get("referenceUrls") or payload.get("reference_urls") or references.get("urls") or []  # type: ignore
    if isinstance(urls, str):
        urls = [line.strip() for line in urls.splitlines() if line.strip()]
    if not isinstance(urls, list):
        urls = []
    text = _pick_text(
        payload.get("referenceText"),
        payload.get("reference_text"),
        payload.get("contextText"),
        payload.get("context"),
        references.get("text"),  # type: ignore
        references.get("context"),  # type: ignore
    )
    return {"text": text, "urls": [str(url).strip() for url in urls if str(url).strip()]}


def _video_style_payload(payload: dict[str, Any]) -> dict[str, str]:
    return {
        "style": _pick_text(payload.get("style"), payload.get("postStyle"), "cinematic"),
        "tone": _pick_text(payload.get("tone"), payload.get("postTone"), "уверенный и понятный"),
        "aspectRatio": _pick_text(payload.get("aspectRatio"), payload.get("ratio"), "16:9"),
        "targetPlatform": _pick_text(payload.get("targetPlatform"), payload.get("platform"), "youtube"),
        "brand": _pick_text(payload.get("brand"), "Social Nest"),
        "imagePrompt": _pick_text(payload.get("imagePrompt"), payload.get("image_prompt")),
        "negativePrompt": _pick_text(
            payload.get("negativePrompt"),
            payload.get("negative_prompt"),
            "blurry, low quality, distorted, text artifacts, watermark",
        ),
    }


def _build_local_video_script(payload: dict[str, Any]) -> dict[str, Any]:
    topic = _pick_text(payload.get("topic"), payload.get("title"), "Social Nest video")
    video_prompt = _pick_text(payload.get("videoPrompt"), payload.get("prompt"))
    style_data = _video_style_payload(payload)
    refs = _video_reference_context(payload)
    duration = _clamp_int(payload.get("durationSeconds") or payload.get("duration"), 5, 3, 12)
    scene_count = _clamp_int(payload.get("numScenes") or payload.get("sceneCount"), 4, 3, 6)
    context = refs["text"]
    image_prompt = style_data["imagePrompt"]
    base_visual = " ".join(part for part in [video_prompt, context, image_prompt] if part)
    beats = [
        ("Завязка", "покажи главный контекст и проблему"),
        ("Суть", "раскрой ключевую идею через конкретную сцену"),
        ("Доказательство", "покажи деталь, результат или пример применения"),
        ("Развитие", "добавь динамику и смену ракурса"),
        ("Кульминация", "усиль главный визуальный образ"),
        ("Финал", "заверши ясным результатом и ощущением пользы"),
    ]
    camera = ["slow push in", "pan right", "close-up detail", "orbit", "tracking shot", "static hero shot"]
    scenes: list[dict[str, Any]] = []
    for index in range(scene_count):
        title, goal = beats[index if index < len(beats) - 1 else -1]
        scene_topic = f"{topic}: {goal}"
        visual = _compact_text(
            f"{style_data['style']} visual about {scene_topic}. {base_visual}",
            scene_topic,
        )
        scenes.append(
            {
                "sceneNumber": index + 1,
                "title": title,
                "scriptSegment": f"{scene_topic}. Тон: {style_data['tone']}.",
                "visualDescription": visual,
                "videoPrompt": (
                    f"{style_data['style']} video scene about {scene_topic}, "
                    f"{camera[index % len(camera)]}, {style_data['tone']} tone, high quality"
                )[:500],
                "imagePrompt": (
                    image_prompt
                    or f"{style_data['style']} reference frame about {scene_topic}, clear subject, professional light"
                )[:500],
                "negativePrompt": style_data["negativePrompt"],
                "cameraMovement": camera[index % len(camera)],
                "mood": style_data["tone"],
                "duration": duration,
                "transition": "cut" if index else "fade",
            }
        )
    return {
        "title": topic,
        "summary": _compact_text(video_prompt or context or f"Видео по теме: {topic}"),
        "style": style_data["style"],
        "tone": style_data["tone"],
        "aspectRatio": style_data["aspectRatio"],
        "targetPlatform": style_data["targetPlatform"],
        "brand": style_data["brand"],
        "references": refs,
        "totalScenes": len(scenes),
        "estimatedTotalDuration": len(scenes) * duration,
        "scenes": scenes,
    }


def _coerce_video_scene(scene: dict[str, Any], fallback: dict[str, Any], index: int) -> dict[str, Any]:
    duration = _clamp_int(scene.get("duration") or fallback.get("duration"), int(fallback.get("duration") or 5), 3, 12)
    return {
        "sceneNumber": index + 1,
        "title": _pick_text(scene.get("title"), scene.get("name"), fallback.get("title"), f"Scene {index + 1}"),
        "scriptSegment": _pick_text(scene.get("scriptSegment"), scene.get("voiceover"), scene.get("subtitle"), fallback.get("scriptSegment")),
        "visualDescription": _pick_text(scene.get("visualDescription"), scene.get("visual"), scene.get("description"), fallback.get("visualDescription")),
        "videoPrompt": _pick_text(scene.get("videoPrompt"), scene.get("runwayPrompt"), scene.get("prompt"), fallback.get("videoPrompt"))[:500],
        "imagePrompt": _pick_text(scene.get("imagePrompt"), scene.get("stabilityPrompt"), scene.get("referenceImagePrompt"), fallback.get("imagePrompt"))[:500],
        "negativePrompt": _pick_text(scene.get("negativePrompt"), fallback.get("negativePrompt")),
        "cameraMovement": _pick_text(scene.get("cameraMovement"), scene.get("camera"), fallback.get("cameraMovement")),
        "mood": _pick_text(scene.get("mood"), scene.get("tone"), fallback.get("mood")),
        "duration": duration,
        "transition": _pick_text(scene.get("transition"), fallback.get("transition"), "cut"),
    }


def _coerce_video_script_plan(data: dict[str, Any] | None, payload: dict[str, Any]) -> dict[str, Any]:
    fallback = _build_local_video_script(payload)
    if not isinstance(data, dict) or not data:
        return fallback
    raw_scenes = data.get("scenes") or data.get("storyboard") or data.get("items") or []
    if isinstance(raw_scenes, dict):
        raw_scenes = raw_scenes.get("scenes") or raw_scenes.get("items") or []
    fallback_scenes = fallback["scenes"]
    scenes: list[dict[str, Any]] = []
    for index, raw_scene in enumerate(raw_scenes if isinstance(raw_scenes, list) else []):
        if index >= 6:
            break
        if not isinstance(raw_scene, dict):
            continue
        fallback_scene = fallback_scenes[min(index, len(fallback_scenes) - 1)]
        scenes.append(_coerce_video_scene(raw_scene, fallback_scene, index))
    if scenes and len(scenes) < 2:
        for fallback_index in range(len(scenes), min(3, len(fallback_scenes))):
            scenes.append(_coerce_video_scene(fallback_scenes[fallback_index], fallback_scenes[fallback_index], fallback_index))
    if not scenes:
        scenes = fallback_scenes
    total_duration = sum(int(scene.get("duration") or 0) for scene in scenes)
    return {
        "title": _pick_text(data.get("title"), fallback["title"]),
        "summary": _pick_text(data.get("summary"), data.get("description"), fallback["summary"]),
        "style": _pick_text(data.get("style"), data.get("videoStyle"), fallback["style"]),
        "tone": _pick_text(data.get("tone"), fallback["tone"]),
        "aspectRatio": _pick_text(data.get("aspectRatio"), fallback["aspectRatio"]),
        "targetPlatform": _pick_text(data.get("targetPlatform"), fallback["targetPlatform"]),
        "brand": _pick_text(data.get("brand"), fallback["brand"]),
        "references": fallback["references"],
        "totalScenes": len(scenes),
        "estimatedTotalDuration": total_duration,
        "scenes": scenes,
    }


def _build_hf_video_script_prompt(payload: dict[str, Any]) -> str:
    topic = _pick_text(payload.get("topic"), payload.get("title"), "Social Nest video")
    video_prompt = _pick_text(payload.get("videoPrompt"), payload.get("prompt"))
    style_data = _video_style_payload(payload)
    refs = _video_reference_context(payload)
    duration = _clamp_int(payload.get("durationSeconds") or payload.get("duration"), 5, 3, 12)
    scene_count = _clamp_int(payload.get("numScenes") or payload.get("sceneCount"), 4, 3, 6)
    return (
        "Ты русскоязычный AI video director. Сначала подготовь только сценарий и раскадровку; "
        "никакой генерации видео на этом этапе. Каждая сцена должна явно раскрывать тему пользователя, "
        "не используй универсальные шаблоны. Верни строго валидный JSON без markdown.\n\n"
        f"Тема: {topic}\n"
        f"Prompt для видео: {video_prompt}\n"
        f"Стиль: {style_data['style']}\n"
        f"Тон: {style_data['tone']}\n"
        f"Платформа: {style_data['targetPlatform']}\n"
        f"Бренд: {style_data['brand']}\n"
        f"Aspect ratio: {style_data['aspectRatio']}\n"
        f"Длительность одной сцены: {duration} секунд\n"
        f"Количество сцен: {scene_count}\n"
        f"Контекст/референс: {refs['text']}\n"
        f"Reference URLs: {', '.join(refs['urls'])}\n"
        f"Prompt для картинки: {style_data['imagePrompt']}\n"
        f"Negative prompt: {style_data['negativePrompt']}\n\n"
        "JSON schema:\n"
        "{\n"
        '  "title": "короткое название видео",\n'
        '  "summary": "1-2 предложения о сценарии",\n'
        '  "style": "visual style",\n'
        '  "tone": "tone of voice",\n'
        '  "aspectRatio": "16:9",\n'
        '  "targetPlatform": "youtube|shorts|reels|tiktok",\n'
        '  "brand": "brand name",\n'
        '  "scenes": [\n'
        "    {\n"
        '      "sceneNumber": 1,\n'
        '      "title": "до 6 слов",\n'
        '      "scriptSegment": "текст/смысл сцены",\n'
        '      "visualDescription": "что видит зритель",\n'
        '      "videoPrompt": "prompt для video generation, camera, motion, lighting, subject",\n'
        '      "imagePrompt": "prompt для reference frame/image generation",\n'
        '      "negativePrompt": "что исключить",\n'
        '      "cameraMovement": "slow push in|pan|orbit|static",\n'
        '      "mood": "настроение",\n'
        '      "duration": 5,\n'
        '      "transition": "cut|fade|dissolve"\n'
        "    }\n"
        "  ]\n"
        "}\n"
    )


async def _build_hf_video_script_preview(payload: dict[str, Any]) -> tuple[dict[str, Any], list[str], str]:
    prompt = _build_hf_video_script_prompt(payload)
    data, warnings, provider = await _call_hf_chat_json(prompt, model=HF_CHAT_MODEL)
    script = _coerce_video_script_plan(data, payload)
    script["requiresApproval"] = True
    script["schemaVersion"] = "hf-script-to-video-v1"
    return script, warnings, provider


def _build_free_video_text(body: dict[str, Any]) -> str:
    payload = body.get("payload") if isinstance(body.get("payload"), dict) else {}
    script = _video_script_from_body(body)
    style_data = _video_style_payload(payload)  # type: ignore
    refs = _video_reference_context(payload)  # type: ignore
    topic = payload.get("topic") or script.get("title") or body.get("videoPrompt") or "Social Nest"  # type: ignore
    summary = script.get("summary") or payload.get("videoPrompt") or body.get("videoPrompt") or ""  # type: ignore
    scenes = script.get("scenes") if isinstance(script.get("scenes"), list) else []
    scene_lines = []
    for scene in scenes[:3]:  # type: ignore
        if isinstance(scene, dict):
            scene_lines.append(
                scene.get("scriptSegment")
                or scene.get("visualDescription")
                or scene.get("videoPrompt")
                or scene.get("subtitle")
                or scene.get("visual")
                or scene.get("voiceover")
                or ""
            )
    parts = [
        topic,
        summary,
        f"Style: {style_data['style']}. Tone: {style_data['tone']}.",
        refs["text"],
        style_data["imagePrompt"],
        " ".join(line for line in scene_lines if line),
    ]
    return _wrap_video_text("\n".join(part for part in parts if part))


def _clamp_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        number = default
    return max(minimum, min(maximum, number))


def _requested_days(value: Any, default: int | None = None) -> int | None:
    if isinstance(value, dict):
        for key in ("days", "dayCount", "day_count"):
            if key in value:
                return _clamp_int(value.get(key), default or 1, 1, 30)
    return default


def _requested_days_from_job(job: dict[str, Any]) -> int | None:
    for item in _walk_dicts(job):
        launch_payload = item.get("launchPayload") if isinstance(item.get("launchPayload"), dict) else {}
        nested_payload = launch_payload.get("payload") if isinstance(launch_payload.get("payload"), dict) else {}  # type: ignore
        for source in (nested_payload, item.get("payload") if isinstance(item.get("payload"), dict) else {}, item):
            days = _requested_days(source)
            if days:
                return days
    return None


def _limit_content_plan_rows(rows: list[dict[str, Any]], days: int | None) -> list[dict[str, Any]]:
    if not days:
        return rows
    in_range: list[dict[str, Any]] = []
    without_day: list[dict[str, Any]] = []
    for row in rows:
        try:
            day = int(float(row.get("day")))  # type: ignore
        except (TypeError, ValueError):
            day = 0
        if day <= 0:
            without_day.append(row)
        elif day <= days:
            in_range.append(row)
    limited = in_range + without_day
    return limited[:days]


def _limit_content_plan(content_plan: dict[str, Any], days: int | None) -> dict[str, Any]:
    if not days or not isinstance(content_plan, dict):
        return content_plan
    rows = content_plan.get("plan")
    if isinstance(rows, list):
        content_plan["plan"] = _limit_content_plan_rows(
            [row for row in rows if isinstance(row, dict)],
            days,
        )
    return content_plan


def _payload_from_body(body: dict[str, Any]) -> dict[str, Any]:
    payload = body.get("payload")
    return payload if isinstance(payload, dict) else body


def _parse_plan_start_date(value: Any) -> datetime:
    text = _compact_text(value)
    if text:
        with contextlib.suppress(ValueError):
            return datetime.fromisoformat(text[:10])
    return datetime.now()


def _build_local_content_plan(payload: dict[str, Any]) -> dict[str, Any]:
    """Create a structured free-mode plan so the site always has rows to show."""
    topic = _pick_text(payload.get("topic"), payload.get("title"), "Social Nest content")
    rubric = _pick_text(payload.get("rubric"), payload.get("section"), "Blog")
    post_style = _pick_text(payload.get("postStyle"), payload.get("style"), "практичный экспертный пост")
    tone = _pick_text(payload.get("tone"), payload.get("postTone"), "понятный, уверенный")
    days = _requested_days(payload, 7) or 7
    start = _parse_plan_start_date(payload.get("startDate") or payload.get("start_date"))
    with_images = payload.get("generateImages")
    if with_images is None:
        with_images = payload.get("withImages")
    if with_images is None:
        with_images = payload.get("createImages")
    with_images = True if with_images is None else bool(with_images)
    slots = [
        ("10:00", "Telegram", "Короткий пост", "главный инсайт", "почему эта тема важна именно сейчас"),
        ("13:00", "VK", "Разбор", "практический пример", "как применить тему в реальной ситуации"),
        ("17:00", "Telegram", "Чеклист", "пошаговый план", "что сделать после прочтения"),
        ("11:00", "VK", "Антипример", "частая ошибка", "что мешает получить результат"),
        ("15:00", "Telegram", "Сравнение", "до и после", "какое изменение заметит аудитория"),
        ("18:00", "VK", "История", "мини-кейс", "как тема выглядит в жизни клиента"),
        ("12:00", "Telegram", "Вовлекающий пост", "вопрос аудитории", "какой ответ или действие попросить"),
    ]
    rows: list[dict[str, Any]] = []
    topic_tag = "".join(ch for ch in topic.title() if ch.isalnum())[:24] or "Контент"
    for index in range(days):
        publish_time, platform, post_format, angle, goal = slots[index % len(slots)]
        date_value = (start + timedelta(days=index)).date().isoformat()
        title = f"{topic}: {angle}"
        hook = f"{topic}: один понятный вывод для аудитории на сегодня."
        cta = f"Напишите, какой аспект темы «{topic}» разобрать следующим."
        post_text = (
            f"{hook}\n\n"
            f"Сегодня разбираем «{topic}» без универсальных шаблонов: только конкретный ракурс «{angle}» и польза для читателя.\n\n"
            f"Стилистика: {post_style}. Тон: {tone}.\n\n"
            f"1. Контекст: почему человеку из вашей аудитории вообще важно думать про «{topic}».\n"
            f"2. Пример: как это проявляется в рубрике «{rubric}», на одном понятном кейсе или ситуации.\n"
            f"3. Действие: что читатель может попробовать сразу после поста.\n\n"
            f"Фокус выпуска: {goal}. Завершите пост простым выводом и не добавляйте лишние блоки, которые не связаны с темой."
        )
        hashtags = [
            "AI" if "ai" in topic.lower() or "ии" in topic.lower() else topic_tag,
            "маркетинг",
            "SocialNest",
        ]
        rows.append(
            {
                "day": index + 1,
                "date": date_value,
                "publish_time": publish_time,
                "title": title,
                "platform": payload.get("platform") or platform.lower(),
                "rubric": rubric,
                "format": post_format,
                "postStyle": post_style,
                "tone": tone,
                "hook": hook,
                "cta": cta,
                "hashtags": hashtags,
                "status": "waiting_review",
                "post_text": post_text,
                "excerpt": goal,
                "image_prompt": (
                    f"Editorial social media image about {topic}, angle: {angle}, rubric: {rubric}, clear subject, no generic template look"
                    if with_images
                    else ""
                ),
            }
        )
    return {"topic": topic, "rubric": rubric, "plan": rows, "freeMode": True}


def _jsonish_loads(text: str) -> dict[str, Any]:
    cleaned = str(text or "").replace("```json", "```").strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`").strip()
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].strip()
    try:
        value = json.loads(cleaned)
    except ValueError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start < 0 or end <= start:
            raise
        value = json.loads(cleaned[start : end + 1])
    return value if isinstance(value, dict) else {}


def _build_hf_content_prompt(payload: dict[str, Any]) -> str:
    topic = _pick_text(payload.get("topic"), payload.get("title"), "Social Nest content")
    rubric = _pick_text(payload.get("rubric"), payload.get("section"), "Blog")
    days = _requested_days(payload, 7) or 7
    platform = _pick_text(payload.get("platform"), "telegram")
    post_style = _pick_text(payload.get("postStyle"), payload.get("style"), "практичный экспертный пост")
    tone = _pick_text(payload.get("tone"), payload.get("postTone"), "понятный, уверенный")
    image_style = _pick_text(payload.get("imageStyle"), payload.get("image_style"), "modern_saas")
    style_hint = IMAGE_STYLE_PROMPTS.get(image_style, image_style)
    return (
        "Ты опытный русскоязычный SMM-редактор. Сгенерируй ГОТОВЫЕ посты строго по теме пользователя, "
        "не идеи, не план и не инструкции. Не используй универсальные шаблоны: каждый пост должен явно раскрывать тему, факты, аудиторию или ситуацию из запроса. "
        "Не используй фразы вроде 'идея поста', 'можно написать', 'добавьте факт'. "
        f"Верни ровно {days} объектов в массиве posts: не больше и не меньше. Верни только валидный JSON без markdown.\n\n"
        f"Тема: {topic}\n"
        f"Рубрика: {rubric}\n"
        f"Канал по умолчанию: {platform}\n"
        f"Количество постов: {days}\n"
        f"Стилистика постов: {post_style}\n"
        f"Тон постов: {tone}\n"
        f"Стиль картинки: {style_hint}\n\n"
        "Схема JSON:\n"
        "{\n"
        '  "posts": [\n'
        "    {\n"
        '      "title": "короткий заголовок",\n'
        '      "platform": "telegram|vk",\n'
        '      "format": "обычный пост",\n'
        '      "hook": "первое сильное предложение",\n'
        '      "post_text": "готовый текст поста 700-1200 знаков, можно сразу публиковать",\n'
        '      "cta": "естественный призыв к действию",\n'
        '      "hashtags": ["3-6 хештегов без #"],\n'
        '      "image_prompt": "английский prompt для генерации картинки по теме и стилю"\n'
        "    }\n"
        "  ]\n"
        "}\n"
    )


async def _call_hf_chat_json(prompt: str, model: str = HF_CHAT_MODEL) -> tuple[dict[str, Any] | None, list[str], str]:
    from app.store.store import get_store
    hf_token = get_store().get_ai_token("hf_api_token")
    if HF_FREE_ONLY:
        return None, [], "free-local"
    if not hf_token:
        return None, ["HF_API_TOKEN is not set; local text fallback used."], "free-local"
    try:
        response = await get_http_client().post(
            "https://router.huggingface.co/v1/chat/completions",
            headers={"Authorization": f"Bearer {hf_token}", "Content-Type": "application/json"},
            json={
                "model": model,
                "temperature": 0.72,
                "max_tokens": 3600,
                "messages": [
                    {"role": "system", "content": "Return strict JSON only. No markdown."},
                    {"role": "user", "content": prompt},
                ],
            },
            timeout=N8N_REQUEST_TIMEOUT_SEC,
        )
        warning = _hf_free_status_warning(response.status_code)
        if warning:
            return None, [warning], "free-local"
        if response.status_code >= 400:
            return None, [f"Hugging Face text returned HTTP {response.status_code}; local text fallback used."], "free-local"
        data = response.json()
        content = ""
        if isinstance(data, dict):
            choices = data.get("choices")
            if isinstance(choices, list) and choices:
                message = choices[0].get("message") if isinstance(choices[0], dict) else {}
                if isinstance(message, dict):
                    content = _compact_text(message.get("content"))
            content = content or _compact_text(data.get("generated_text"), data.get("text"))  # type: ignore
        if not content:
            return None, ["HF response did not include text content; local text fallback used."], "free-local"
        return _jsonish_loads(content), [], "huggingface-free"
    except Exception as exc:
        return None, [f"HF text request failed: {exc}; local text fallback used."], "free-local"


def _coerce_hf_posts(data: dict[str, Any]) -> list[dict[str, Any]]:
    raw_posts = data.get("posts") or data.get("plan") or data.get("drafts") or []
    if isinstance(raw_posts, dict):
        raw_posts = raw_posts.get("items") or []
    posts: list[dict[str, Any]] = []
    for item in raw_posts if isinstance(raw_posts, list) else []:
        if not isinstance(item, dict):
            continue
        post_text = _pick_text(item.get("post_text"), item.get("postText"), item.get("markdown"), item.get("text"), item.get("caption"))
        title = _pick_text(item.get("title"), item.get("headline"))
        if not post_text and not title:
            continue
        posts.append(
            {
                "title": title,
                "platform": _pick_text(item.get("platform"), item.get("channel")),
                "format": _pick_text(item.get("format"), item.get("post_format"), "обычный пост"),
                "hook": _pick_text(item.get("hook"), item.get("opening")),
                "post_text": post_text,
                "cta": _pick_text(item.get("cta"), item.get("call_to_action"), item.get("callToAction")),
                "hashtags": item.get("hashtags") if isinstance(item.get("hashtags"), list) else [],
                "image_prompt": _pick_text(item.get("image_prompt"), item.get("imagePrompt")),
            }
        )
    return posts


async def _build_hf_first_content_plan(payload: dict[str, Any]) -> tuple[dict[str, Any], list[str], str]:
    days = _requested_days(payload, 7) or 7
    plan = _limit_content_plan(_build_local_content_plan(payload), days)
    prompt = _build_hf_content_prompt(payload)
    data, warnings, provider = await _call_hf_chat_json(prompt, model=_safe_hf_chat_model(payload.get("textModel")))
    posts = _coerce_hf_posts(data or {})
    if not posts:
        if warnings:
            return plan, warnings, provider
        if provider == "free-local" and HF_FREE_ONLY:
            return plan, [], provider
        return plan, ["HF did not return usable posts; local text fallback used."], provider

    rows = plan.get("plan", [])
    if len(posts) < len(rows):
        warnings = [
            *warnings,
            f"HF returned {len(posts)} post(s) for {len(rows)} requested day(s); topic-specific local fallback filled the rest.",
        ]
    for index, row in enumerate(rows):
        if index >= len(posts):
            row["text_provider"] = "free-local"
            row["text_model"] = "topic-fallback"
            continue
        post = posts[index]
        for key in ("title", "platform", "format", "hook", "post_text", "cta", "hashtags", "image_prompt"):
            value = post.get(key)
            if value:
                row[key] = value
        row["text_provider"] = provider
        row["text_model"] = HF_CHAT_MODEL
    plan["textProvider"] = provider
    plan["textModel"] = HF_CHAT_MODEL
    return plan, warnings, provider


def _platform_from_plan_row(row: dict[str, Any]) -> Platform:
    platform = _compact_text(row.get("platform") or row.get("channel")).lower()
    if platform in {"vk", "vkontakte", "вк"}:
        return Platform.VK
    return Platform.TELEGRAM


def _format_hashtags(values: Any) -> str:
    tags = []
    for value in _as_list(values):
        tag = _compact_text(value)
        if not tag:
            continue
        tags.append("#" + tag.lstrip("#").replace(" ", ""))
    return " ".join(dict.fromkeys(tags))


def _public_n8n_image_url(filename: str) -> str:
    return f"/api/v1/n8n/files/image/{filename}"


def _content_image_prompt(row: dict[str, Any], payload: dict[str, Any] | None = None) -> str:
    payload = payload or {}
    topic = _pick_text(row.get("title"), payload.get("topic"), "Social Nest content")
    platform = _pick_text(row.get("platform"), "social media")
    rubric = _pick_text(row.get("rubric"), payload.get("rubric"), "content")
    image_style = _pick_text(payload.get("imageStyle"), payload.get("image_style"), "modern_saas")
    style_hint = IMAGE_STYLE_PROMPTS.get(image_style, image_style)
    base_prompt = (
        _pick_text(row.get("image_prompt"), row.get("imagePrompt"))
        or f"Modern social media cover image about {topic}. Platform: {platform}. Rubric: {rubric}. "
        "Clean editorial composition, high contrast, no small unreadable text."
    )
    return f"{base_prompt}. Visual style: {style_hint}. No watermark, no UI text, no distorted letters."


def _write_local_content_image(row: dict[str, Any], prompt: str, *, job_id: str, index: int) -> dict[str, Any]:
    """Create a real image file without paid APIs when HF is unavailable."""
    title = _pick_text(row.get("title"), "Social Nest")
    rubric = _pick_text(row.get("rubric"), "content")
    platform = _pick_text(row.get("platform"), "social")
    body = _pick_text(row.get("hook"), row.get("excerpt"), row.get("post_text"), row.get("postText"), prompt)
    safe_job = "".join(ch for ch in (job_id or "n8n") if ch.isalnum() or ch in {"_", "-"})
    filename = f"{safe_job}_{index}_{uuid.uuid4().hex[:8]}.svg"
    filepath = N8N_IMAGE_DIR / filename
    title_lines = textwrap.wrap(title, width=34)[:3]
    body_lines = textwrap.wrap(body, width=52)[:5]
    title_svg = "\n".join(
        f'<text x="72" y="{154 + line_index * 52}" class="title">{html.escape(line)}</text>'
        for line_index, line in enumerate(title_lines)
    )
    body_svg = "\n".join(
        f'<text x="72" y="{372 + line_index * 34}" class="body">{html.escape(line)}</text>'
        for line_index, line in enumerate(body_lines)
    )
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="1080" viewBox="0 0 1080 1080">
<defs>
  <linearGradient id="bg" x1="0" x2="1" y1="0" y2="1">
    <stop offset="0%" stop-color="#0f172a"/>
    <stop offset="48%" stop-color="#155e75"/>
    <stop offset="100%" stop-color="#f97316"/>
  </linearGradient>
  <filter id="shadow" x="-20%" y="-20%" width="140%" height="140%">
    <feDropShadow dx="0" dy="18" stdDeviation="18" flood-color="#020617" flood-opacity=".24"/>
  </filter>
  <style>
    .kicker {{ font: 700 28px Arial, sans-serif; fill: #bae6fd; letter-spacing: 2px; text-transform: uppercase; }}
    .title {{ font: 800 48px Arial, sans-serif; fill: #ffffff; }}
    .body {{ font: 500 28px Arial, sans-serif; fill: #e2e8f0; }}
    .chip {{ font: 700 24px Arial, sans-serif; fill: #0f172a; }}
  </style>
</defs>
<rect width="1080" height="1080" fill="url(#bg)"/>
<circle cx="890" cy="160" r="170" fill="#ffffff" opacity=".12"/>
<circle cx="160" cy="910" r="220" fill="#ffffff" opacity=".10"/>
<rect x="48" y="48" width="984" height="984" rx="42" fill="#ffffff" opacity=".08" stroke="#ffffff" stroke-opacity=".26"/>
<g filter="url(#shadow)">
  <rect x="72" y="710" width="936" height="196" rx="28" fill="#f8fafc" opacity=".96"/>
  <text x="112" y="780" class="chip">{html.escape(platform.upper())}</text>
  <text x="112" y="834" class="chip">{html.escape(rubric[:42])}</text>
  <rect x="760" y="760" width="190" height="72" rx="36" fill="#0f172a"/>
  <text x="806" y="806" style="font:800 24px Arial,sans-serif;fill:white">READY</text>
</g>
<text x="72" y="112" class="kicker">SOCIAL NEST</text>
{title_svg}
{body_svg}
</svg>"""
    filepath.write_text(svg, encoding="utf-8")
    return {
        "url": _public_n8n_image_url(filename),
        "filename": filename,
        "model": "local-svg-card",
        "provider": "free-local",
        "status": "generated",
        "prompt": prompt,
    }


async def _try_generate_hf_content_image(prompt: str, *, job_id: str, index: int) -> tuple[dict[str, Any] | None, list[str]]:
    from app.store.store import get_store
    hf_token = get_store().get_ai_token("hf_api_token")
    if HF_FREE_ONLY:
        return None, []
    if not hf_token:
        return None, ["HF_API_TOKEN is not set; local image fallback used."]
    try:
        response = await get_http_client().post(
            f"https://router.huggingface.co/hf-inference/models/{HF_IMAGE_MODEL}",
            headers={"Authorization": f"Bearer {hf_token}"},
            json={
                "inputs": prompt,
                "parameters": {"width": 1024, "height": 1024, "num_inference_steps": 4},
            },
            timeout=min(float(N8N_REQUEST_TIMEOUT_SEC), 20.0),
        )
        warning = _hf_free_status_warning(response.status_code)
        if warning:
            return None, [warning]
        if response.status_code >= 400:
            return None, [f"Hugging Face image returned HTTP {response.status_code}; local image fallback used."]
        content_type = response.headers.get("content-type", "")
        image_bytes: bytes | None = None
        extension = ".png"
        if content_type.startswith("image/"):
            image_bytes = response.content
            extension = mimetypes.guess_extension(content_type.split(";")[0]) or ".png"
            if extension == ".jpe":
                extension = ".jpg"
        else:
            try:
                payload = response.json()
            except ValueError:
                payload = {}
            encoded = ""
            if isinstance(payload, dict):
                encoded = _pick_text(payload.get("image"), payload.get("generated_image"), payload.get("b64_json"))
            if encoded:
                image_bytes = base64.b64decode(encoded)
        if not image_bytes:
            return None, ["HF image response did not contain image bytes; local image fallback used."]
        safe_job = "".join(ch for ch in (job_id or "n8n") if ch.isalnum() or ch in {"_", "-"})
        filename = f"{safe_job}_{index}_{uuid.uuid4().hex[:8]}{extension}"
        filepath = N8N_IMAGE_DIR / filename
        filepath.write_bytes(image_bytes)
        return {
            "url": _public_n8n_image_url(filename),
            "filename": filename,
            "model": HF_IMAGE_MODEL,
            "provider": "huggingface-free",
            "status": "generated",
            "prompt": prompt,
            "sizeBytes": filepath.stat().st_size,
        }, []
    except Exception as exc:
        return None, [f"HF image request failed: {exc}; local image fallback used."]


async def _generate_content_plan_image(row: dict[str, Any], payload: dict[str, Any], *, job_id: str, index: int) -> tuple[dict[str, Any], list[str]]:
    prompt = _content_image_prompt(row, payload)
    image, warnings = await _try_generate_hf_content_image(prompt, job_id=job_id, index=index)
    if not image:
        image = _write_local_content_image(row, prompt, job_id=job_id, index=index)
    return image, warnings


async def _attach_content_plan_images(content_plan: dict[str, Any], payload: dict[str, Any], *, job_id: str) -> tuple[dict[str, Any], list[str]]:
    rows = content_plan.get("plan") if isinstance(content_plan, dict) else []
    if not isinstance(rows, list):
        return content_plan, []
    warnings: list[str] = []
    semaphore = asyncio.Semaphore(2)

    async def attach(index: int, row: dict[str, Any]) -> None:
        async with semaphore:
            image, image_warnings = await _generate_content_plan_image(row, payload, job_id=job_id, index=index)
        row["image"] = image
        row["image_url"] = image["url"]
        row["imageUrl"] = image["url"]
        row["image_model"] = image["model"]
        row["image_provider"] = image["provider"]
        row["image_status"] = image["status"]
        if image_warnings:
            row["image_warning"] = image_warnings[0]
            warnings.extend(image_warnings)

    tasks = [attach(index, row) for index, row in enumerate(rows, start=1) if isinstance(row, dict)]
    if tasks:
        await asyncio.gather(*tasks)
    return content_plan, list(dict.fromkeys(warnings))


def _compose_plan_post_content(row: dict[str, Any]) -> str:
    title = _pick_text(row.get("title"), row.get("topic"), "Пост из контент-плана")
    hook = _pick_text(row.get("hook"), row.get("excerpt"))
    body = _pick_text(row.get("post_text"), row.get("postText"), row.get("article_markdown"), row.get("articleMarkdown"))
    cta = _pick_text(row.get("cta"), row.get("callToAction"), row.get("call_to_action"))
    hashtags = _format_hashtags(row.get("hashtags"))
    parts = [title]
    if hook and hook not in body:
        parts.append(hook)
    if body:
        parts.append(body)
    if cta:
        parts.append(cta)
    if hashtags:
        parts.append(hashtags)
    return "\n\n".join(part for part in parts if part).strip()


def _create_content_plan_draft_posts(
    content_plan: dict[str, Any],
    *,
    user_id: str | None = None,
    project_id: str | None = None,
) -> list[dict[str, Any]]:
    items = content_plan.get("plan") if isinstance(content_plan, dict) else []
    created_posts: list[dict[str, Any]] = []
    for index, item in enumerate(items or [], start=1):
        if not isinstance(item, dict):
            continue
        content = _compose_plan_post_content(item)
        if not content:
            continue
        post = store.create_post(
            content=content,
            platforms=[_platform_from_plan_row(item)],
            ai_generated=True,
            project_id=project_id,
            created_by_user_id=user_id,
            review_status=_pick_text(item.get("status"), "waiting_review") or "waiting_review",
        )
        image_url = _pick_text(item.get("imageUrl"), item.get("image_url"), item.get("mediaUrl"), item.get("media_url"))
        if image_url:
            post.media.append(MediaItem(id=f"n8n-img-{uuid.uuid4().hex[:10]}", url=image_url, type=MediaType.IMAGE))
            post.tg_photo_url = image_url
            post.vk_photo_url = image_url
            post.fb_photo_url = image_url
            post.li_image_url = image_url
            post.max_photo_url = image_url
            store.save()
        created_posts.append(
            {
                "postId": post.id,
                "day": item.get("day") or index,
                "date": item.get("date"),
                "title": _pick_text(item.get("title"), content[:80]),
                "status": _pick_text(item.get("status"), "waiting_review") or "waiting_review",
                "platforms": [platform.value for platform in [_platform_from_plan_row(item)]],
                "imageUrl": image_url,
                "post": post.model_dump() if hasattr(post, "model_dump") else {},
            }
        )
    return created_posts


def _build_studio_video_request(body: dict[str, Any]) -> Any:
    from app.models.ai_studio import MusicGenre, StudioVideoRequest, VoiceLanguage

    payload = _payload_from_body(body)
    script = _video_script_from_body(body)
    style_data = _video_style_payload(payload)
    refs = _video_reference_context(payload)
    scene_text = ""
    scenes_raw = script.get("scenes") if isinstance(script.get("scenes"), list) else []
    scene_bits = []
    for scene in scenes_raw[:4]:  # type: ignore
        if isinstance(scene, dict):
            scene_bits.append(
                _pick_text(
                    scene.get("scriptSegment"),
                    scene.get("visualDescription"),
                    scene.get("videoPrompt"),
                    scene.get("title"),
                )
            )
    scene_text = " ".join(bit for bit in scene_bits if bit)
    topic = _pick_text(
        payload.get("topic"),
        script.get("title"),
        payload.get("videoPrompt"),
        body.get("videoPrompt"),
        "Social Nest video",
    )
    rich_topic = _compact_text(
        " ".join(
            part
            for part in [
                topic,
                script.get("summary"),
                payload.get("videoPrompt"),
                scene_text,
                f"Style: {style_data['style']}",
                f"Tone: {style_data['tone']}",
                refs["text"],
                style_data["imagePrompt"],
            ]
            if part
        )
    )
    fps = _clamp_int(payload.get("fps"), 8, 1, 30)
    frames = _clamp_int(payload.get("numFrames"), 64, 17, 180)
    duration = _clamp_int(payload.get("durationSeconds") or body.get("durationSeconds") or (frames / max(fps, 1)), 10, 6, 30)
    scenes = _clamp_int(payload.get("numScenes") or len(scenes_raw) or body.get("numScenes"), 3, 2, 4)  # type: ignore
    style = _pick_text(payload.get("style"), body.get("style"), "social_reel")
    return StudioVideoRequest(
        topic=rich_topic[:900] or topic,
        style=style,
        duration_seconds=duration,
        voice_enabled=bool(payload.get("voiceEnabled", body.get("voiceEnabled", True))),
        music_enabled=bool(payload.get("musicEnabled", body.get("musicEnabled", False))),
        music_genre=MusicGenre.CORPORATE,
        avatar_enabled=False,
        language=VoiceLanguage.RU,
        num_scenes=scenes,
    )


def _copy_studio_video_to_public_n8n_file(video_url: str, job_id: str) -> str:
    prefix = "/api/v1/ai-studio/files/video/"
    if not video_url.startswith(prefix):
        return video_url
    filename = Path(video_url.removeprefix(prefix)).name
    source = BASE_DIR / "data" / "ai_studio" / "video" / filename
    if not source.exists() or not source.is_file():
        return video_url
    target_name = f"{job_id or 'video'}_{uuid.uuid4().hex[:8]}{source.suffix or '.mp4'}"
    target = N8N_VIDEO_DIR / target_name
    shutil.copyfile(source, target)
    return f"/api/v1/n8n/files/video/{target_name}"


async def _try_generate_studio_video(body: dict[str, Any]) -> dict[str, Any] | None:
    """Generate a real mp4 through the existing AI Studio media pipeline."""
    try:
        from app.services import ai_studio_service

        req = _build_studio_video_request(body)
        project = await ai_studio_service.create_video_project(req)
        video_url = getattr(project, "video_url", None)
        if not video_url:
            return None
        public_video_url = _copy_studio_video_to_public_n8n_file(str(video_url), str(body.get("jobId") or ""))
        project_payload = project.model_dump() if hasattr(project, "model_dump") else {}
        payload = _payload_from_body(body)
        style_data = _video_style_payload(payload)
        refs = _video_reference_context(payload)
        return {
            "ok": True,
            "jobId": body.get("jobId"),
            "userId": body.get("userId"),
            "projectId": body.get("projectId"),
            "destination": payload.get("destination") or body.get("destination") or "cloud",
            "aiProvider": "huggingface-free",
            "model": "ai-studio-hf-flux-slideshow",
            "freeMode": True,
            "schemaVersion": "hf-script-to-video-v1",
            "scriptApproved": bool(payload.get("scriptApproved") or body.get("scriptApproved")),
            "script": _video_script_from_body(body),
            "style": style_data["style"],
            "tone": style_data["tone"],
            "referenceContext": refs,
            "imagePrompt": style_data["imagePrompt"],
            "videoUrl": public_video_url,
            "studioVideoUrl": video_url,
            "studioProjectId": getattr(project, "id", ""),
            "studioProject": project_payload,
            "topic": req.topic,
            "warnings": [],
            "errors": [],
        }
    except Exception:
        return None


def _auth_is_configured() -> bool:
    return bool(SITE_API_TOKEN)


def _internal_auth_is_valid(request: Request) -> bool:
    if not _auth_is_configured():
        return True
    expected = f"Bearer {SITE_API_TOKEN}"
    if request.headers.get("authorization", "") == expected:
        return True
    provided_n8n_secret = request.headers.get("x-n8n-secret", "")
    return bool(N8N_WEBHOOK_SECRET and provided_n8n_secret == N8N_WEBHOOK_SECRET)


def _verify_internal_auth(request: Request) -> None:
    if not _internal_auth_is_valid(request):
        raise HTTPException(401, "Invalid internal API token")


def _hf_free_status_warning(status_code: Any) -> str:
    try:
        status = int(status_code)
    except (TypeError, ValueError):
        return ""
    if status in HF_FREE_FALLBACK_STATUSES:
        return f"Hugging Face free/serverless returned HTTP {status}; local fallback used."
    return ""


def _n8n_error_payload(
    stage: str,
    message: str,
    *,
    status_code: int = 400,
    code: str = "n8n_error",
    details: Any | None = None,
) -> dict[str, Any]:
    return {
        "ok": False,
        "success": False,
        "code": code,
        "stage": stage,
        "message": message,
        "status_code": status_code,
        "retryable": status_code in {408, 429, 500, 502, 503, 504},
        "details": details or {},
    }


def _video_launch_validation_error(payload: dict[str, Any]) -> dict[str, Any] | None:
    topic = _pick_text(payload.get("topic"), payload.get("videoPrompt"))
    if not topic:
        return _n8n_error_payload(
            "validate_video_payload",
            "Укажите тему или prompt для видео.",
            code="missing_video_topic",
        )
    script = payload.get("script") if isinstance(payload.get("script"), dict) else {}
    scenes = script.get("scenes") if isinstance(script.get("scenes"), list) else []  # type: ignore
    if not payload.get("scriptApproved"):
        return _n8n_error_payload(
            "approve_video_script",
            "Сначала сгенерируйте и одобрите сценарий видео.",
            code="video_script_not_approved",
        )
    if not script or not scenes:
        return _n8n_error_payload(
            "validate_video_script",
            "Одобренный сценарий должен содержать список сцен.",
            code="video_script_missing_scenes",
        )
    return None


def _fallback_text_from_prompt(prompt: str, workflow_id: str = "") -> str:
    compact = _compact_text(prompt, "Social Nest content")
    topic = compact[:120]
    if workflow_id == "blog_factory":
        return json.dumps(
            {
                "plan": [
                    {
                        "day": 1,
                        "title": topic,
                        "post_text": f"{topic}\n\nКороткий пост подготовлен в бесплатном fallback-режиме.",
                        "status": "waiting_review",
                    }
                ]
            },
            ensure_ascii=False,
        )
    return f"{topic}\n\nТекст подготовлен бесплатным локальным fallback-режимом Social Nest."


async def _call_hf_free_text(prompt: str, model: str = HF_TEXT_MODEL) -> tuple[str, list[str], str]:
    from app.store.store import get_store
    hf_token = get_store().get_ai_token("hf_api_token")
    if HF_FREE_ONLY:
        return _fallback_text_from_prompt(prompt), [], "free-local"
    if not hf_token:
        return _fallback_text_from_prompt(prompt), ["HF_API_TOKEN is not set; local fallback used."], "free-local"
    try:
        response = await get_http_client().post(
            f"https://router.huggingface.co/hf-inference/models/{model}",
            headers={"Authorization": f"Bearer {hf_token}"},
            json={
                "inputs": prompt,
                "parameters": {
                    "max_new_tokens": 900,
                    "temperature": 0.7,
                    "return_full_text": False,
                },
            },
            timeout=N8N_REQUEST_TIMEOUT_SEC,
        )
        warning = _hf_free_status_warning(response.status_code)
        if warning:
            return _fallback_text_from_prompt(prompt), [warning], "free-local"
        response.raise_for_status()
        data = response.json()
        if isinstance(data, list) and data and isinstance(data[0], dict):
            text = _compact_text(data[0].get("generated_text"))
            if text:
                return text, [], "huggingface-free"
        if isinstance(data, dict):
            text = _compact_text(data.get("generated_text") or data.get("text"))
            if text:
                return text, [], "huggingface-free"
        return _fallback_text_from_prompt(prompt), ["HF response did not include generated text; local fallback used."], "free-local"
    except httpx.HTTPError as exc:
        return _fallback_text_from_prompt(prompt), [f"HF request failed: {exc}; local fallback used."], "free-local"


def build_launch_payload(
    *,
    workflow_id: str,
    user_id: str,
    project_id: str,
    site_base_url: str,
    callback_url: str,
    payload: dict[str, Any],
    n8n_secret: str | None = None,
    site_api_token: str | None = None,
    hf_free_only: bool = True,
    model_hints: dict[str, str] | None = None,
) -> dict[str, Any]:
    if workflow_id not in N8N_WORKFLOWS:
        raise KeyError(workflow_id)
    job_id = f"{workflow_id}_{uuid.uuid4().hex[:12]}"
    internal_api_base_url = f"{site_base_url.rstrip('/')}/api/internal"
    launch_payload: dict[str, Any] = {
        "jobId": job_id,
        "userId": user_id,
        "projectId": project_id,
        "callbackUrl": callback_url,
        "siteBaseUrl": site_base_url,
        "internalApiBaseUrl": internal_api_base_url,
        "internalEndpoints": {
            "hfText": f"{internal_api_base_url}/hf/free-text",
            "videoScriptPreview": f"{internal_api_base_url}/video/script-preview",
            "freeVideo": f"{internal_api_base_url}/video/free-generate",
            "videoDelivery": f"{internal_api_base_url}/video/delivery",
            "newsCollect": f"{internal_api_base_url}/news/collect",
            "contentFactory": f"{internal_api_base_url}/content/factory/generate",
            "illustrations": f"{internal_api_base_url}/media/illustrations",
            "contentApproval": f"{internal_api_base_url}/tasks/content-approval",
            "artifactUpload": f"{internal_api_base_url}/n8n/artifacts",
            "editorialDrafts": f"{internal_api_base_url}/editorial/drafts",
            "editorNotification": f"{internal_api_base_url}/notifications/editor",
        },
        "schemaVersion": "hf-script-to-video-v1" if workflow_id == "video" else "hf-saas-n8n-v1",
        "approval": {
            "requiredBeforeRun": workflow_id == "video",
            "approved": bool(payload.get("scriptApproved")) if workflow_id == "video" else True,
            "approvedArtifact": "payload.script" if workflow_id == "video" else None,
        },
        "errorHandling": {
            "enabled": True,
            "retryableHttpStatuses": [408, 429, 500, 502, 503, 504],
            "maxAttempts": 3,
            "onValidationError": "return_json_400",
            "onGenerationError": "return_json_502_with_stage",
        },
        "payload": payload,
        "freeOnly": bool(hf_free_only),
        "aiProvider": "huggingface-free" if hf_free_only else "huggingface",
        "modelHints": model_hints or N8N_MODEL_HINTS.get(workflow_id, {}),
        "idempotencyKey": job_id,
    }
    if n8n_secret:
        launch_payload["n8nSecret"] = n8n_secret
    if site_api_token:
        launch_payload["siteApiToken"] = site_api_token
    return launch_payload


@router.get("/workflows")
async def list_n8n_workflows() -> dict[str, Any]:
    return {"workflows": [_public_workflow(workflow_id) for workflow_id in N8N_WORKFLOWS]}


@router.get("/jobs")
async def list_n8n_jobs(limit: int = 25) -> dict[str, Any]:
    jobs = sorted(_N8N_JOBS.values(), key=lambda job: job.get("updatedAt", ""), reverse=True)
    return {"jobs": [normalize_n8n_job_for_display(job) for job in jobs[:limit]]}


@router.get("/jobs/{job_id}")
async def get_n8n_job(job_id: str) -> dict[str, Any]:
    job = _N8N_JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "n8n job not found")
    return {"job": normalize_n8n_job_for_display(job)}


@router.post("/video/script-preview")
async def preview_n8n_video_script(
    req: N8NVideoScriptRequest,
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    payload = req.payload or {}
    if not _pick_text(payload.get("topic"), payload.get("videoPrompt")):
        raise HTTPException(
            400,
            detail=_n8n_error_payload(
                "validate_video_payload",
                "Укажите тему или prompt для видео.",
                code="missing_video_topic",
            ),
        )
    script, warnings, provider = await _build_hf_video_script_preview(payload)
    return {
        "ok": True,
        "requiresApproval": True,
        "aiProvider": provider,
        "warnings": warnings,
        "script": script,
        "userId": user.id,
        "projectId": req.project_id or "default",
    }


@router.post("/workflows/{workflow_id}/launch")
async def launch_n8n_workflow(
    workflow_id: str,
    req: N8NLaunchRequest,
    request: Request,
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    workflow = N8N_WORKFLOWS.get(workflow_id)
    if not workflow:
        raise HTTPException(404, "n8n workflow not found")
    if workflow_id == "video":
        validation_error = _video_launch_validation_error(req.payload)
        if validation_error:
            raise HTTPException(validation_error["status_code"], detail=validation_error)

    site_base_url = (req.site_base_url or _default_site_base_url(request)).rstrip("/")
    launch_payload = build_launch_payload(
        workflow_id=workflow_id,
        user_id=user.id,
        project_id=req.project_id or "default",
        site_base_url=site_base_url,
        callback_url=f"{site_base_url}/api/v1/n8n/callback",
        payload=req.payload,
        n8n_secret=N8N_WEBHOOK_SECRET,
        site_api_token=SITE_API_TOKEN,
        hf_free_only=HF_FREE_ONLY,
        model_hints=N8N_MODEL_HINTS.get(workflow_id, {}),
    )
    job = _record_event(
        launch_payload["jobId"],
        {
            "type": workflow["type"],
            "status": "queued",
            "stage": "launching",
            "progress": 0,
            "workflowId": workflow_id,
            "webhookUrl": workflow["url"],
            "launchPayload": launch_payload,
        },
    )
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if N8N_WEBHOOK_SECRET:
        headers["x-n8n-secret"] = N8N_WEBHOOK_SECRET

    try:
        response = await get_http_client().post(
            workflow["url"],
            json=launch_payload,
            headers=headers,
            timeout=N8N_REQUEST_TIMEOUT_SEC,
        )
        response_text = response.text
        try:
            response_body: Any = response.json()
        except ValueError:
            response_body = response_text
        if response.status_code >= 400:
            if workflow_id == "blog_factory":
                warning = f"n8n webhook returned HTTP {response.status_code}; generated posts and images are available from backend."
                job = _record_event(
                    launch_payload["jobId"],
                    {
                        "status": "waiting_review",
                        "stage": "n8n_webhook_warning",
                        "progress": 100,
                        "n8nStatusCode": response.status_code,
                        "n8nResponse": response_body,
                        "warnings": [warning],
                    },
                )
                return {"ok": True, "job": job, "n8nResponse": response_body, "warning": warning}
            raise HTTPException(
                502,
                {
                    "message": "n8n webhook returned an error",
                    "status_code": response.status_code,
                    "body": response_body,
                },
            )
        _record_event(
            launch_payload["jobId"],
            {
                "status": response_body.get("status", "accepted") if isinstance(response_body, dict) else "accepted",
                "stage": "accepted_by_n8n",
                "progress": 1,
                "n8nStatusCode": response.status_code,
                "n8nResponse": response_body,
            },
        )
        return {"ok": True, "job": job, "n8nResponse": response_body}
    except HTTPException:
        _record_event(launch_payload["jobId"], {"status": "failed", "stage": "launch_failed", "progress": 0})
        raise
    except httpx.HTTPError as exc:
        if workflow_id == "blog_factory":
            warning = f"Could not reach n8n webhook: {exc}; generated posts and images are available from backend."
            job = _record_event(
                launch_payload["jobId"],
                {"status": "waiting_review", "stage": "n8n_webhook_warning", "progress": 100, "error": str(exc), "warnings": [warning]},
            )
            return {"ok": True, "job": job, "warning": warning}
        _record_event(
            launch_payload["jobId"],
            {"status": "failed", "stage": "launch_failed", "progress": 0, "error": str(exc)},
        )
        raise HTTPException(502, f"Could not reach n8n webhook: {exc}") from exc


@public_router.get("/files/video/{filename}")
async def get_n8n_video(filename: str) -> FileResponse:
    filepath = _resolve_public_file(N8N_VIDEO_DIR, filename, "Video not found")
    media_type = mimetypes.guess_type(filepath.name)[0] or "video/mp4"
    return FileResponse(str(filepath), media_type=media_type)


@public_router.get("/files/image/{filename}")
async def get_n8n_image(filename: str) -> FileResponse:
    filepath = _resolve_public_file(N8N_IMAGE_DIR, filename, "Image not found")
    media_type = mimetypes.guess_type(filepath.name)[0] or "image/svg+xml"
    return FileResponse(str(filepath), media_type=media_type)


@callback_router.post("/callback")
async def n8n_callback(request: Request) -> dict[str, Any]:
    _verify_internal_auth(request)
    body = await request.json()
    job_id = str(body.get("jobId") or "")
    if not job_id:
        raise HTTPException(400, "Missing jobId")
    job = _record_event(job_id, body)
    return {"ok": True, "job": job}


def _artifact_public_url(kind: str, filename: str) -> str:
    if kind == "video":
        return f"/api/v1/n8n/files/video/{filename}"
    return f"/api/v1/n8n/files/image/{filename}"


def _artifact_dir(kind: str) -> Path:
    return N8N_VIDEO_DIR if kind == "video" else N8N_IMAGE_DIR


def _artifact_extension(kind: str, content_type: str, filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix:
        return suffix
    if content_type == "image/jpeg":
        return ".jpg"
    if content_type == "image/svg+xml":
        return ".svg"
    if content_type.startswith("image/"):
        return ".png"
    if content_type.startswith("video/"):
        return ".mp4"
    return ".mp4" if kind == "video" else ".bin"


def _decode_artifact_body(body: dict[str, Any]) -> bytes:
    raw = body.get("contentBase64") or body.get("base64") or body.get("data")
    if not isinstance(raw, str) or not raw.strip():
        raise HTTPException(400, "Missing contentBase64")
    if "," in raw and raw.strip().lower().startswith("data:"):
        raw = raw.split(",", 1)[1]
    try:
        return base64.b64decode(raw, validate=True)
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, "Invalid base64 artifact content") from exc


@internal_router.post("/n8n/artifacts")
async def internal_n8n_artifact_upload(request: Request) -> dict[str, Any]:
    """Receive generated media artifacts from n8n and expose safe public URLs."""
    _verify_internal_auth(request)
    body = await request.json()
    job_id = _pick_text(body.get("jobId"), body.get("job_id"))
    if not job_id:
        raise HTTPException(400, "Missing jobId")

    content_type = _pick_text(body.get("contentType"), body.get("mimeType"))
    kind = _pick_text(body.get("kind"), body.get("type")).lower()
    if kind not in {"image", "video"}:
        kind = "video" if content_type.startswith("video/") else "image"

    data = _decode_artifact_body(body)
    if not data:
        raise HTTPException(400, "Empty artifact content")
    if len(data) > 25 * 1024 * 1024:
        raise HTTPException(413, "Artifact is too large")

    original_name = Path(_pick_text(body.get("filename"), body.get("name"))).name
    suffix = _artifact_extension(kind, content_type, original_name)
    safe_job = "".join(ch for ch in job_id if ch.isalnum() or ch in {"_", "-"}) or "n8n"
    filename = f"{safe_job}_{uuid.uuid4().hex[:8]}{suffix}"
    target_dir = _artifact_dir(kind)
    target_dir.mkdir(parents=True, exist_ok=True)
    filepath = (target_dir / filename).resolve()
    try:
        filepath.relative_to(target_dir.resolve())
    except ValueError as exc:
        raise HTTPException(400, "Invalid artifact filename") from exc

    await asyncio.to_thread(filepath.write_bytes, data)
    artifact = {
        "kind": kind,
        "filename": filename,
        "url": _artifact_public_url(kind, filename),
        "contentType": content_type or ("video/mp4" if kind == "video" else "image/png"),
        "sizeBytes": len(data),
    }
    _record_event(
        job_id,
        {
            "status": "running",
            "stage": "artifact_uploaded",
            "progress": body.get("progress") or 75,
            "result": artifact,
        },
    )
    return {"ok": True, "jobId": job_id, "artifact": artifact}


@internal_router.post("/hf/free-text")
async def internal_hf_free_text(request: Request) -> dict[str, Any]:
    """Backend-owned HF text call for n8n, with strict free fallback behavior."""
    _verify_internal_auth(request)
    body = await request.json()
    job_id = str(body.get("jobId") or "")
    prompt = _compact_text(body.get("prompt") or body.get("input") or body.get("text") or body.get("topic"))
    if not prompt:
        raise HTTPException(400, "Missing prompt")
    model = _safe_hf_generation_model(body.get("model"))
    text, warnings, provider = await _call_hf_free_text(prompt, model=model)
    result = {
        "ok": True,
        "jobId": job_id,
        "aiProvider": provider,
        "freeOnly": HF_FREE_ONLY,
        "model": "local-fallback" if provider == "free-local" else model,
        "text": text,
        "warnings": warnings,
    }
    if job_id:
        _record_event(
            job_id,
            {
                "status": "running",
                "stage": "hf_free_text_generated",
                "progress": body.get("progress") or 35,
                "aiProvider": provider,
                "result": result,
                "warnings": warnings,
            },
        )
    return result


@internal_router.post("/video/delivery")
async def internal_video_delivery(
    request: Request,
    jobId: str = Form(...),  # noqa: N803
    userId: str = Form(...),  # noqa: N803
    projectId: str = Form(...),  # noqa: N803
    destination: str = Form(default="cloud"),
    aiProvider: str = Form(default="huggingface"),  # noqa: N803
    model: str = Form(default=""),
    video: UploadFile = File(...),
) -> dict[str, Any]:
    _verify_internal_auth(request)
    data = await video.read()
    if not data:
        raise HTTPException(400, "Empty video file")
    ext = Path(video.filename or "").suffix.lower() or ".mp4"
    if ext not in {".mp4", ".webm", ".mov", ".m4v"}:
        ext = ".mp4"
    filename = f"{jobId}_{uuid.uuid4().hex[:8]}{ext}"
    filepath = N8N_VIDEO_DIR / filename
    filepath.write_bytes(data)
    result = {
        "ok": True,
        "jobId": jobId,
        "userId": userId,
        "projectId": projectId,
        "destination": destination,
        "aiProvider": aiProvider,
        "model": model,
        "filename": filename,
        "videoUrl": f"/api/v1/n8n/files/video/{filename}",
        "sizeBytes": len(data),
    }
    _record_event(jobId, {"status": "running", "stage": "video_delivered", "progress": 80, "result": result})
    notification_service._send(
        "Видео из n8n получено",
        f"Workflow {jobId} загрузил mp4 в backend.",
        NotificationType.PUBLISH_SUCCESS,
    )
    return result


@internal_router.post("/video/script-preview")
async def internal_video_script_preview(request: Request) -> dict[str, Any]:
    _verify_internal_auth(request)
    body = await request.json()
    payload = body.get("payload") if isinstance(body.get("payload"), dict) else body
    if not _pick_text(payload.get("topic"), payload.get("videoPrompt")):
        raise HTTPException(
            400,
            detail=_n8n_error_payload(
                "validate_video_payload",
                "Укажите тему или prompt для видео.",
                code="missing_video_topic",
            ),
        )
    script, warnings, provider = await _build_hf_video_script_preview(payload)
    result = {
        "ok": True,
        "requiresApproval": True,
        "aiProvider": provider,
        "warnings": warnings,
        "script": script,
        "schemaVersion": "hf-script-to-video-v1",
    }
    _record_event(
        str(body.get("jobId") or ""),
        {
            "status": "running",
            "stage": "video_script_preview_generated",
            "progress": 20,
            "result": result,
            "warnings": warnings,
        },
    )
    return result


@internal_router.post("/video/free-generate")
async def internal_free_video_generate(request: Request) -> dict[str, Any]:
    _verify_internal_auth(request)
    body = await request.json()
    job_id = str(body.get("jobId") or "")
    user_id = str(body.get("userId") or "")
    project_id = str(body.get("projectId") or "")
    if not job_id:
        raise HTTPException(400, "Missing jobId")

    studio_result = await _try_generate_studio_video(body)
    if studio_result:
        _record_event(
            job_id,
            {
                "status": "running",
                "stage": "ai_studio_video_generated",
                "progress": 80,
                "result": studio_result,
            },
        )
        return studio_result

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise HTTPException(503, "Free local video generator is unavailable: ffmpeg not found")

    payload = _payload_from_body(body)
    style_data = _video_style_payload(payload)
    refs = _video_reference_context(payload)
    filename = f"{job_id}_{uuid.uuid4().hex[:8]}_free.mp4"
    filepath = N8N_VIDEO_DIR / filename
    display_text = _build_free_video_text(body)
    duration = max(4, min(20, int(payload.get("durationSeconds") or body.get("durationSeconds") or 8)))

    with tempfile.TemporaryDirectory(dir=N8N_DIR) as tmpdir:
        textfile = Path(tmpdir) / "video-text.txt"
        textfile.write_text(display_text, encoding="utf-8")
        fontfile = _ffmpeg_fontfile()
        font_part = f"fontfile={fontfile}:" if fontfile else ""
        drawtext = (
            f"drawtext={font_part}textfile={textfile.as_posix()}:"
            "fontcolor=white:fontsize=42:x=(w-text_w)/2:y=(h-text_h)/2:"
            "box=1:boxcolor=black@0.45:boxborderw=28:line_spacing=14,"
            "format=yuv420p"
        )
        command = [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"color=c=0x111827:s=1280x720:d={duration}:r=24",
            "-vf",
            drawtext,
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(filepath),
        ]
        try:
            subprocess.run(command, check=True, capture_output=True, text=True, timeout=90)  # noqa: S603
        except (subprocess.SubprocessError, OSError) as exc:
            raise HTTPException(500, f"Free local video generation failed: {exc}") from exc

    result = {
        "ok": True,
        "jobId": job_id,
        "userId": user_id,
        "projectId": project_id,
        "destination": payload.get("destination") or body.get("destination") or "cloud",
        "aiProvider": "free-local",
        "model": "ffmpeg-title-card",
        "freeMode": True,
        "schemaVersion": "hf-script-to-video-v1",
        "scriptApproved": bool(payload.get("scriptApproved") or body.get("scriptApproved")),
        "filename": filename,
        "videoUrl": f"/api/v1/n8n/files/video/{filename}",
        "sizeBytes": filepath.stat().st_size,
        "script": _video_script_from_body(body),
        "videoPrompt": payload.get("videoPrompt") or body.get("videoPrompt") or "",
        "style": style_data["style"],
        "tone": style_data["tone"],
        "referenceContext": refs,
        "imagePrompt": style_data["imagePrompt"],
        "errors": [],
        "warnings": ["AI Studio video generation was unavailable; local title-card fallback used."],
    }
    _record_event(
        job_id,
        {
            "status": "running",
            "stage": "free_video_generated",
            "progress": 80,
            "result": result,
            "warnings": result["warnings"],
        },
    )
    return result


@internal_router.post("/content/post-log")
async def internal_post_log(request: Request) -> dict[str, Any]:
    _verify_internal_auth(request)
    body = await request.json()
    _record_event(str(body.get("jobId", "")), {"status": "running", "stage": "post_log_written", "progress": 90})
    return {"ok": True, "logged": body}


@internal_router.post("/news/collect")
async def internal_collect_news(request: Request) -> dict[str, Any]:
    _verify_internal_auth(request)
    body = await request.json()
    sources = body.get("sources") or []
    if isinstance(sources, str):
        sources = [sources]
    collected = []
    for index, source in enumerate(sources[: int(body.get("limit") or 25)], start=1):
        if isinstance(source, dict):
            title = source.get("title") or source.get("name") or f"News source {index}"
            url = source.get("url") or source.get("feedUrl") or ""
        else:
            title = f"News source {index}"
            url = str(source)
        collected.append({"title": title, "source": title, "url": url, "summary": "", "published_at": None})
    if not collected:
        collected = [
            {
                "title": feed.title,
                "source": feed.title,
                "url": feed.url,
                "summary": "RSS source registered in Social Nest.",
                "published_at": None,
            }
            for feed in list(store.rss_feeds.values())[: int(body.get("limit") or 25)]
        ]
    result = {"jobId": body.get("jobId"), "items": collected, "count": len(collected)}
    _record_event(
        str(body.get("jobId", "")),
        {"status": "running", "stage": "news_collected", "progress": 30, "result": result},
    )
    return result


@internal_router.post("/editorial/drafts")
async def internal_editorial_drafts(request: Request) -> dict[str, Any]:
    _verify_internal_auth(request)
    body = await request.json()
    job_id = str(body.get("jobId") or "")
    issue = body.get("issue") or {}
    drafts = []
    issue_items = issue.get("items", []) if isinstance(issue, dict) else []
    for item in issue_items:
        text = item.get("draft_text") or item.get("short_summary") or item.get("title") or ""
        if not text:
            continue
        post = store.create_post(
            content=text,
            platforms=[Platform.TELEGRAM],
            ai_generated=True,
            project_id=body.get("projectId"),
            created_by_user_id=body.get("userId"),
            review_status="newsroom_draft",
        )
        drafts.append({"postId": post.id, "title": item.get("title"), "importance": item.get("importance")})
    result = {"ok": True, "jobId": job_id, "drafts": drafts, "editorBrief": issue.get("editor_brief") if isinstance(issue, dict) else ""}
    _record_event(job_id, {"status": "running", "stage": "editorial_drafts_created", "progress": 72, "result": result})
    return result


@internal_router.post("/notifications/editor")
async def internal_notify_editor(request: Request) -> dict[str, Any]:
    _verify_internal_auth(request)
    body = await request.json()
    notification_service._send(
        "n8n newsroom готов",
        f"Workflow {body.get('jobId')} подготовил редакционные черновики.",
        NotificationType.WEEKLY_REPORT,
    )
    _record_event(str(body.get("jobId", "")), {"status": "running", "stage": "editor_notified", "progress": 88})
    return {"ok": True}


@internal_router.post("/content/factory/generate")
async def internal_content_factory_generate(request: Request) -> dict[str, Any]:
    """Generate ready post texts and image files for the blog factory workflow."""
    _verify_internal_auth(request)
    body = await request.json()
    job_id = str(body.get("jobId") or f"blog_factory_{uuid.uuid4().hex[:12]}")
    payload = _payload_from_body(body)
    requested_days = _requested_days(payload, 7)
    existing_plan = body.get("contentPlan")
    if isinstance(existing_plan, dict):
        plan = _limit_content_plan(existing_plan, requested_days)
        text_warnings: list[str] = []
        text_provider = "provided"
    else:
        plan, text_warnings, text_provider = await _build_hf_first_content_plan(payload)
    plan = _limit_content_plan(plan, requested_days)
    all_warnings = list(dict.fromkeys(text_warnings))
    result = {
        "ok": True,
        "jobId": job_id,
        "stage": "content_plan_ready",
        "contentPlan": plan,
        "contentPlanRows": plan.get("plan", []),
        "createdPosts": [],
        "warnings": all_warnings,
        "freeOnly": HF_FREE_ONLY,
        "textProvider": text_provider,
        "textModel": HF_CHAT_MODEL,
        "imageModel": HF_IMAGE_MODEL,
    }
    _record_event(
        job_id,
        {
            "status": "waiting_review",
            "stage": "content_plan_ready",
            "progress": 42,
            "result": result,
            "contentPlan": plan,
            "createdPosts": [],
            "warnings": all_warnings,
        },
    )
    return result


@internal_router.post("/media/illustrations")
async def internal_prepare_illustrations(request: Request) -> dict[str, Any]:
    _verify_internal_auth(request)
    body = await request.json()
    payload = _payload_from_body(body)
    requested_days = _requested_days(payload, 7)
    plan = _limit_content_plan(body.get("contentPlan") or {}, requested_days)
    items = plan.get("plan") if isinstance(plan, dict) else []
    generate_images = True if body.get("generateImages") is None else bool(body.get("generateImages"))
    media = []
    if generate_images:
        plan, image_warnings = await _attach_content_plan_images(plan, payload, job_id=str(body.get("jobId") or "blog_factory"))
        items = plan.get("plan") if isinstance(plan, dict) else []
        for item in items or []:
            if isinstance(item, dict):
                media.append(
                    {
                        "day": item.get("day"),
                        "title": item.get("title"),
                        "imagePrompt": item.get("image_prompt") or item.get("title") or "",
                        "imageUrl": item.get("imageUrl") or item.get("image_url"),
                        "model": item.get("image_model"),
                        "provider": item.get("image_provider"),
                        "status": item.get("image_status") or "generated",
                    }
                )
    else:
        image_warnings = []
    result = {**body, "contentPlanWithMedia": plan, "media": media, "generateImages": generate_images}
    _record_event(
        str(body.get("jobId", "")),
        {"status": "running", "stage": "illustrations_generated", "progress": 62, "result": result, "warnings": image_warnings},
    )
    return result


@internal_router.post("/tasks/content-approval")
async def internal_content_approval(request: Request) -> dict[str, Any]:
    _verify_internal_auth(request)
    body = await request.json()
    job_id = str(body.get("jobId") or "")
    wrapped = body.get("contentPlanWithMedia") or {}
    plan = wrapped.get("contentPlanWithMedia") or wrapped.get("contentPlan") or {}
    plan = _limit_content_plan(plan if isinstance(plan, dict) else {}, _requested_days(_payload_from_body(body), 7))
    tasks = _create_content_plan_draft_posts(
        plan,
        user_id=body.get("userId"),
        project_id=body.get("projectId"),
    )
    await store.save_async()
    result = {"ok": True, "jobId": job_id, "tasks": tasks, "createdPosts": tasks, "reviewers": body.get("reviewers") or []}
    _record_event(job_id, {"status": "running", "stage": "approval_tasks_created", "progress": 84, "result": result})
    return result


@internal_router.post("/content/feedback-row")
async def internal_feedback_row(request: Request) -> dict[str, Any]:
    _verify_internal_auth(request)
    body = await request.json()
    _record_event(str(body.get("jobId", "")), {"status": "waiting_review", "stage": "feedback_row_saved", "progress": 95})
    return {"ok": True, "saved": body}
