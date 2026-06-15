"""Built-in server-side photo editor for common lightweight edits."""

from __future__ import annotations

import base64
import io
import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from httpx import HTTPError
from PIL import Image
from pydantic import BaseModel, Field

import app.api.media as media_api
from app.api.auth import get_current_user
from app.api.workspace import accessible_team_ids, require_team_access
from app.models.auth import User
from app.models.enums import MediaType
from app.models.features import PhotoEditRequest, PhotoEditResult, PhotoProject, SavePhotoProjectRequest
from app.services.image_processing import (
    apply_edit_operations,
    load_image,
    save_png_artifact,
)
from app.services.photo_ai_service import (
    PhotoAIError,
    ai_alt_text,
    ai_remove_background,
    smart_crop,
)
from app.store.store import store

router = APIRouter(prefix="/photo-editor", tags=["photo-editor"])

AVAILABLE_FILTERS = [
    {"id": "none", "name": "Original"},
    {"id": "sepia", "name": "Sepia"},
    {"id": "grayscale", "name": "Black & White"},
    {"id": "vintage", "name": "Vintage"},
    {"id": "warm", "name": "Warm"},
    {"id": "cool", "name": "Cool"},
    {"id": "bright", "name": "Brighten"},
    {"id": "contrast", "name": "High Contrast"},
]

AVAILABLE_OPERATIONS = [
    {"id": "crop", "name": "Crop", "params": ["x", "y", "width", "height"]},
    {"id": "resize", "name": "Resize", "params": ["width", "height"]},
    {"id": "rotate", "name": "Rotate", "params": ["angle"]},
    {"id": "flip", "name": "Flip", "params": ["direction"]},
    {"id": "filter", "name": "Apply Filter", "params": ["name"]},
    {"id": "text", "name": "Add Text", "params": ["text", "x", "y", "font_size", "color"]},
    {"id": "sticker", "name": "Add Sticker", "params": ["sticker_id", "x", "y", "scale"]},
    {"id": "border", "name": "Add Border", "params": ["width", "color", "radius"]},
]


class PhotoExportRequest(BaseModel):
    """Request to export a canvas data URL to the media library."""

    project_id: str
    data_url: str = Field(min_length=1)
    format: str = "png"


def _default_workspace_id(user: User) -> str:
    memberships = store.list_user_memberships(user.id)
    if not memberships:
        raise HTTPException(404, "Workspace not found")
    return memberships[0].team_id


@router.get("/capabilities")
async def get_capabilities() -> dict[str, Any]:
    """List available editing operations and filters."""
    return {
        "filters": AVAILABLE_FILTERS,
        "operations": AVAILABLE_OPERATIONS,
        "ai_tools": ["remove_background", "alt_text", "smart_crop_all"],
        "note": "Server-side editing is active for uploaded media and http(s) images.",
    }


@router.post("/projects")
async def create_project(
    req: SavePhotoProjectRequest,
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Create a layered photo editor project."""
    workspace_id = _default_workspace_id(user)
    project = PhotoProject(
        id=uuid.uuid4().hex[:12],
        workspace_id=workspace_id,
        name=req.name or "New design",
        width=req.width or 1080,
        height=req.height or 1080,
        layers=req.layers or [],
        preview_url=req.preview_url,
    )
    store.photo_projects[project.id] = project
    await store.save_async()
    return project.model_dump(mode="json")


@router.get("/projects")
async def list_projects(user: User = Depends(get_current_user)) -> dict[str, Any]:
    """List accessible photo editor projects."""
    allowed = accessible_team_ids(user)
    projects = [
        project.model_dump(mode="json")
        for project in store.photo_projects.values()
        if project.workspace_id in allowed
    ]
    projects.sort(key=lambda item: item["updated_at"], reverse=True)
    return {"projects": projects}


@router.get("/projects/{project_id}")
async def get_project(project_id: str, user: User = Depends(get_current_user)) -> dict[str, Any]:
    """Return one photo editor project."""
    project = store.photo_projects.get(project_id)
    if project is None:
        raise HTTPException(404, "Photo project not found")
    require_team_access(user, project.workspace_id)
    return project.model_dump(mode="json")


@router.put("/projects/{project_id}")
async def update_project(
    project_id: str,
    req: SavePhotoProjectRequest,
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Update a photo editor project."""
    project = store.photo_projects.get(project_id)
    if project is None:
        raise HTTPException(404, "Photo project not found")
    require_team_access(user, project.workspace_id)
    for key, value in req.model_dump(exclude_none=True).items():
        setattr(project, key, value)
    project.updated_at = datetime.now()
    await store.save_async()
    return project.model_dump(mode="json")


@router.post("/export")
async def export_project(
    req: PhotoExportRequest,
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Export a canvas data URL into the media library."""
    project = store.photo_projects.get(req.project_id)
    if project is None:
        raise HTTPException(404, "Photo project not found")
    require_team_access(user, project.workspace_id)
    image = _decode_data_url(req.data_url)
    fmt = req.format.lower()
    if fmt not in {"png", "jpg", "jpeg", "webp"}:
        raise HTTPException(400, "Unsupported export format")
    suffix = ".jpg" if fmt == "jpeg" else f".{fmt}"
    filename = f"photo-{uuid.uuid4().hex[:12]}{suffix}"
    media_api.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    path = (media_api.UPLOAD_DIR / filename).resolve()
    try:
        path.relative_to(media_api.UPLOAD_DIR.resolve())
    except (ValueError, RuntimeError):
        raise HTTPException(400, "Invalid filename") from None
    save_format = "JPEG" if fmt in {"jpg", "jpeg"} else fmt.upper()
    if save_format == "JPEG":
        image = image.convert("RGB")
    image.save(path, format=save_format)
    url = f"/api/v1/media/uploads/{filename}"
    project.preview_url = url
    project.updated_at = datetime.now()
    item = {
        "id": filename.rsplit(".", 1)[0],
        "name": project.name,
        "url": url,
        "type": MediaType.IMAGE.value,
        "project_id": project.id,
        "created_at": datetime.now().isoformat(),
    }
    store.media_library.append(item)
    await store.save_async()
    return {"url": url, "media": item, "project": project.model_dump(mode="json")}


@router.get("/brand-kit")
async def get_brand_kit(user: User = Depends(get_current_user)) -> dict[str, Any]:
    """Return the current workspace brand kit."""
    workspace_id = _default_workspace_id(user)
    team = store.teams[workspace_id]
    return {
        "primary_color": team.brand_kit.get("primary_color", "#EA6A3B"),
        "secondary_color": team.brand_kit.get("secondary_color", "#111827"),
        "font": team.brand_kit.get("font", "Inter"),
        "logo_url": team.brand_kit.get("logo_url"),
    }


@router.put("/brand-kit")
async def update_brand_kit(
    payload: dict[str, Any],
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Update the current workspace brand kit."""
    workspace_id = _default_workspace_id(user)
    require_team_access(user, workspace_id)
    team = store.teams[workspace_id]
    allowed = {"primary_color", "secondary_color", "font", "logo_url"}
    team.brand_kit.update({key: value for key, value in payload.items() if key in allowed})
    team.updated_at = datetime.now()
    await store.save_async()
    return await get_brand_kit(user)


@router.post("/edit")
async def edit_image(req: PhotoEditRequest) -> dict[str, Any]:
    """Apply editing operations and return a new served media URL."""
    try:
        image = await load_image(req.image_url, media_api.UPLOAD_DIR)
        edited, operations_applied = apply_edit_operations(image, req.operations)
        if not operations_applied:
            operations_applied = ["original"]
        edited_url = await save_png_artifact(
            edited,
            media_api.UPLOAD_DIR,
            prefix="edited",
        )
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except (ValueError, HTTPError) as exc:
        raise HTTPException(400, str(exc)) from exc

    return PhotoEditResult(
        original_url=req.image_url,
        edited_url=edited_url,
        operations_applied=operations_applied,
    ).model_dump()


@router.post("/remove-background")
async def remove_background(req: PhotoEditRequest) -> dict[str, Any]:
    """Remove image background and return a generated PNG URL."""
    try:
        image = await load_image(req.image_url, media_api.UPLOAD_DIR)
        edited = await ai_remove_background(image)
        edited_url = await save_png_artifact(
            edited,
            media_api.UPLOAD_DIR,
            prefix="no-bg",
        )
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except (ValueError, HTTPError, PhotoAIError) as exc:
        raise HTTPException(400, str(exc)) from exc
    return {
        "original_url": req.image_url,
        "edited_url": edited_url,
        "url": edited_url,
        "operations_applied": ["remove_background"],
    }


@router.post("/alt-text")
async def generate_alt_text(req: PhotoEditRequest) -> dict[str, Any]:
    """Generate alt text for an image with a local fallback."""
    try:
        image = await load_image(req.image_url, media_api.UPLOAD_DIR)
        language = _operation_language(req.operations)
        text = await ai_alt_text(image, language=language)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except (ValueError, HTTPError, PhotoAIError) as exc:
        raise HTTPException(400, str(exc)) from exc
    if not text:
        text = "Изображение для публикации в социальных сетях."
    return {"alt_text": text, "language": language}


@router.post("/smart-crop-all")
async def smart_crop_all(req: PhotoEditRequest) -> dict[str, Any]:
    """Create smart crops for all built-in platform presets."""
    try:
        image = await load_image(req.image_url, media_api.UPLOAD_DIR)
        presets = (await list_presets())["presets"]
        results: list[dict[str, Any]] = []
        for preset in presets:
            edited = smart_crop(
                image,
                target_width=int(preset["width"]),
                target_height=int(preset["height"]),
            )
            edited_url = await save_png_artifact(
                edited,
                media_api.UPLOAD_DIR,
                prefix=f"crop-{preset['platform']}",
            )
            results.append(
                {
                    **preset,
                    "edited_url": edited_url,
                    "url": edited_url,
                }
            )
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except (ValueError, HTTPError, PhotoAIError) as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"results": results}


@router.get("/presets")
async def list_presets() -> dict[str, Any]:
    """Platform-specific image presets."""
    return {
        "presets": [
            _preset("instagram", "Instagram Post", 1080, 1080, "1:1"),
            _preset("instagram", "Instagram Story", 1080, 1920, "9:16"),
            _preset("instagram", "Instagram Portrait", 1080, 1350, "4:5"),
            _preset("facebook", "Facebook Post", 1200, 630, "1.91:1"),
            _preset("facebook", "Facebook Cover", 820, 312, "2.63:1"),
            _preset("twitter", "Twitter Post", 1200, 675, "16:9"),
            _preset("linkedin", "LinkedIn Post", 1200, 627, "1.91:1"),
            _preset("youtube", "YouTube Thumbnail", 1280, 720, "16:9"),
            _preset("vk", "VK Post", 1000, 700, "10:7"),
            _preset("telegram", "Telegram Image", 1280, 720, "16:9"),
        ]
    }


def _preset(platform: str, name: str, width: int, height: int, ratio: str) -> dict[str, Any]:
    return {
        "platform": platform,
        "name": name,
        "width": width,
        "height": height,
        "ratio": ratio,
    }


def _operation_language(operations: list[dict[str, Any]]) -> str:
    for operation in operations:
        params = operation.get("params") or {}
        language = params.get("language") or operation.get("language")
        if isinstance(language, str) and language.strip():
            return language.strip()[:12]
    return "ru"


def _decode_data_url(data_url: str) -> Image.Image:
    header, sep, encoded = data_url.partition(",")
    if sep != "," or "base64" not in header.lower():
        raise HTTPException(400, "Expected base64 data URL")
    try:
        data = base64.b64decode(encoded, validate=True)
        with Image.open(io.BytesIO(data)) as image:
            return image.convert("RGBA")
    except Exception as exc:
        raise HTTPException(400, "Invalid image data") from exc
