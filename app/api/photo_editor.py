"""Built-in Photo Editor — basic image editing (stub, covered by Canva integration)."""
from __future__ import annotations

from fastapi import APIRouter

from app.models.features import PhotoEditRequest, PhotoEditResult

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
    {"id": "flip", "name": "Flip", "params": ["direction"]},  # horizontal/vertical
    {"id": "filter", "name": "Apply Filter", "params": ["name"]},
    {"id": "text", "name": "Add Text", "params": ["text", "x", "y", "font_size", "color"]},
    {"id": "sticker", "name": "Add Sticker", "params": ["sticker_id", "x", "y", "scale"]},
    {"id": "border", "name": "Add Border", "params": ["width", "color", "radius"]},
]


@router.get("/capabilities")
async def get_capabilities():
    """List available editing operations and filters."""
    return {
        "filters": AVAILABLE_FILTERS,
        "operations": AVAILABLE_OPERATIONS,
        "note": "Stub: photo editing is handled client-side or via Canva integration. "
                "This endpoint describes available operations for future server-side processing.",
    }


@router.post("/edit")
async def edit_image(req: PhotoEditRequest):
    """Apply editing operations to an image (stub — returns original)."""
    ops_applied = [op.get("type", "unknown") for op in req.operations]
    return PhotoEditResult(
        original_url=req.image_url,
        edited_url=req.image_url,  # stub
        operations_applied=ops_applied,
    ).model_dump() | {
        "note": "Stub: the photo editor is covered by Canva integration. "
                "For basic editing, use the client-side canvas editor. "
                "Server-side Pillow processing will be added in v3.0+.",
    }


@router.get("/presets")
async def list_presets():
    """Platform-specific image presets (crop sizes)."""
    return {
        "presets": [
            {"platform": "instagram", "name": "Instagram Post", "width": 1080, "height": 1080, "ratio": "1:1"},
            {"platform": "instagram", "name": "Instagram Story", "width": 1080, "height": 1920, "ratio": "9:16"},
            {"platform": "instagram", "name": "Instagram Portrait", "width": 1080, "height": 1350, "ratio": "4:5"},
            {"platform": "facebook", "name": "Facebook Post", "width": 1200, "height": 630, "ratio": "1.91:1"},
            {"platform": "facebook", "name": "Facebook Cover", "width": 820, "height": 312, "ratio": "2.63:1"},
            {"platform": "twitter", "name": "Twitter Post", "width": 1200, "height": 675, "ratio": "16:9"},
            {"platform": "linkedin", "name": "LinkedIn Post", "width": 1200, "height": 627, "ratio": "1.91:1"},
            {"platform": "youtube", "name": "YouTube Thumbnail", "width": 1280, "height": 720, "ratio": "16:9"},
            {"platform": "vk", "name": "VK Post", "width": 1000, "height": 700, "ratio": "10:7"},
            {"platform": "telegram", "name": "Telegram Image", "width": 1280, "height": 720, "ratio": "16:9"},
        ]
    }
