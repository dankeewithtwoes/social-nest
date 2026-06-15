"""Bulk Scheduling — import dozens of posts from CSV/Excel."""
from __future__ import annotations

import csv
import io
from datetime import datetime
from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile

from app.models.enums import Platform
from app.models.features import BulkImportResult, BulkPostRow
from app.store.store import store

router = APIRouter(prefix="/bulk", tags=["bulk"])

# Platform name mapping for flexible CSV input
_PLATFORM_MAP = {
    "twitter": Platform.TWITTER, "x": Platform.TWITTER,
    "instagram": Platform.INSTAGRAM, "ig": Platform.INSTAGRAM,
    "facebook": Platform.FACEBOOK, "fb": Platform.FACEBOOK,
    "linkedin": Platform.LINKEDIN, "li": Platform.LINKEDIN,
    "telegram": Platform.TELEGRAM, "tg": Platform.TELEGRAM,
    "vk": Platform.VK, "vkontakte": Platform.VK,
    "max": Platform.MAX, "ok": Platform.MAX,
    "youtube": Platform.YOUTUBE, "yt": Platform.YOUTUBE,
}


def _parse_platforms(raw: str) -> list[Platform]:
    result = []
    for name in raw.split(","):
        name = name.strip().lower()
        if name in _PLATFORM_MAP:
            result.append(_PLATFORM_MAP[name])
    return result


@router.post("/import-csv")
async def import_csv(file: UploadFile = File(...)) -> Any:
    """Import posts from a CSV file. Columns: content, platforms, date, time, media_url (optional)."""
    if not file.filename or not file.filename.endswith(".csv"):
        raise HTTPException(400, "Only CSV files are supported")

    raw = await file.read()
    text = raw.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))

    created = 0
    errors: list[str] = []
    total = 0

    for i, row in enumerate(reader, start=2):  # row 1 is header
        total += 1
        try:
            content = row.get("content", "").strip()
            if not content:
                errors.append(f"Row {i}: empty content")
                continue

            platforms = _parse_platforms(row.get("platforms", ""))
            if not platforms:
                errors.append(f"Row {i}: no valid platforms")
                continue

            date_str = row.get("date", "").strip()
            time_str = row.get("time", "12:00").strip()
            try:
                scheduled_at = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
            except ValueError:
                errors.append(f"Row {i}: invalid date/time '{date_str} {time_str}'")
                continue

            store.create_post(content, platforms, schedule_at=scheduled_at)
            created += 1
        except Exception as e:
            errors.append(f"Row {i}: {str(e)}")

    return BulkImportResult(total=total, created=created, errors=errors).model_dump()


@router.post("/import-json")
async def import_json(rows: list[BulkPostRow]) -> Any:
    """Import posts from a JSON array."""
    created = 0
    errors: list[str] = []

    for i, row in enumerate(rows):
        try:
            platforms = _parse_platforms(",".join(row.platforms))
            if not platforms:
                errors.append(f"Row {i}: no valid platforms")
                continue
            scheduled_at = datetime.strptime(f"{row.date} {row.time}", "%Y-%m-%d %H:%M")
            store.create_post(row.content, platforms, schedule_at=scheduled_at)
            created += 1
        except Exception as e:
            errors.append(f"Row {i}: {str(e)}")

    return BulkImportResult(total=len(rows), created=created, errors=errors).model_dump()


@router.get("/template-csv")
async def download_csv_template() -> Any:
    """Download a sample CSV template for bulk import."""
    csv_content = (
        "content,platforms,date,time,media_url\n"
        '"Hello world! This is a sample post.",twitter,2026-04-01,10:00,\n'
        '"Check our new product!","instagram,facebook",2026-04-01,14:30,\n'
        '"Weekly update for our team.",linkedin,2026-04-02,09:00,\n'
    )
    return {"csv_template": csv_content, "columns": ["content", "platforms", "date", "time", "media_url"]}


@router.get("/preview")
async def preview_import(file: UploadFile = File(...)) -> Any:
    """Preview CSV before importing — validate and show what will be created."""
    raw = await file.read()
    text = raw.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))

    preview: list[dict[str, Any]] = []
    for i, row in enumerate(reader, start=2):
        content = row.get("content", "").strip()
        platforms = _parse_platforms(row.get("platforms", ""))
        date_str = row.get("date", "").strip()
        time_str = row.get("time", "12:00").strip()
        valid = bool(content and platforms and date_str)
        preview.append({
            "row": i,
            "content": content[:80],
            "platforms": [p.value for p in platforms],
            "date": date_str,
            "time": time_str,
            "valid": valid,
        })
    return {"preview": preview, "total": len(preview), "valid_count": sum(1 for p in preview if p["valid"])}
