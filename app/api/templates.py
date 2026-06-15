from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from app.models.enums import Platform, TemplateCategory
from app.models.template import CreateTemplateRequest, FillTemplateRequest, Template
from app.store import store
from app.utils.template_parser import fill_template, validate_template_fill

router = APIRouter(prefix="/templates", tags=["Templates"])


@router.get("", response_model=list[Template])
async def list_templates(
    category: TemplateCategory | None = None,
    platform: Platform | None = None,
    system_only: bool = False,
    user_only: bool = False,
    favorites_only: bool = False,
    search: str | None = None,
) -> Any:
    """List templates with filters."""
    templates = store.list_templates(
        category=category.value if category else None,
        platform=platform,
        system_only=system_only,
        user_only=user_only,
        favorites_only=favorites_only,
    )
    if search:
        q = search.lower()
        templates = [
            t for t in templates if q in t.title.lower() or q in t.content.lower()
        ]
    return templates


@router.get("/categories")
async def list_categories() -> Any:
    """List all template categories with counts."""
    all_templates = store.list_templates()
    counts: dict[str, int] = {}
    for t in all_templates:
        cat = t.category.value
        counts[cat] = counts.get(cat, 0) + 1
    return [
        {"category": cat.value, "label": _category_label(cat), "count": counts.get(cat.value, 0)}
        for cat in TemplateCategory
    ]


@router.get("/{template_id}", response_model=Template)
async def get_template(template_id: str) -> Any:
    """Get a single template."""
    tmpl = store.get_template(template_id)
    if not tmpl:
        raise HTTPException(404, "Template not found")
    return tmpl


@router.post("", response_model=Template, status_code=201)
async def create_template(req: CreateTemplateRequest) -> Any:
    """Create a new user template."""
    tmpl = Template(
        id="",
        title=req.title,
        content=req.content,
        category=req.category,
        platforms=req.platforms,
        placeholders=req.placeholders,
    )
    return store.create_template(tmpl)


@router.patch("/{template_id}", response_model=Template)
async def update_template(template_id: str, req: CreateTemplateRequest) -> Any:
    """Update a template."""
    tmpl = store.update_template(
        template_id,
        title=req.title,
        content=req.content,
        category=req.category,
        platforms=req.platforms,
        placeholders=req.placeholders,
    )
    if not tmpl:
        raise HTTPException(404, "Template not found")
    return tmpl


@router.delete("/{template_id}", status_code=204, response_model=None)
async def delete_template(template_id: str) -> None:
    """Delete a user template. System templates cannot be deleted."""
    if not store.delete_template(template_id):
        raise HTTPException(400, "Template not found or is a system template")


@router.post("/{template_id}/favorite", response_model=Template)
async def toggle_favorite(template_id: str) -> Any:
    """Toggle template favorite status."""
    tmpl = store.toggle_favorite(template_id)
    if not tmpl:
        raise HTTPException(404, "Template not found")
    return tmpl


@router.post("/fill")
async def fill_template_with_values(req: FillTemplateRequest) -> Any:
    """Fill a template with placeholder values and return ready content."""
    tmpl = store.get_template(req.template_id)
    if not tmpl:
        raise HTTPException(404, "Template not found")

    # Validate required fields
    required_keys = [p.key for p in tmpl.placeholders if p.required]
    missing = validate_template_fill(tmpl.content, req.values, required_keys)
    if missing:
        raise HTTPException(
            400,
            f"Missing required placeholders: {', '.join(missing)}",
        )

    filled = fill_template(tmpl.content, req.values)

    # Increment usage count
    tmpl.usage_count += 1
    await store.save_async()

    return {
        "content": filled,
        "template_id": tmpl.id,
        "platforms": [p.value for p in req.platforms or tmpl.platforms],
    }


def _category_label(cat: TemplateCategory) -> str:
    labels = {
        TemplateCategory.SELLING: "Продающие",
        TemplateCategory.INFORMATIONAL: "Информационные",
        TemplateCategory.ENTERTAINING: "Развлекательные",
        TemplateCategory.STORIES: "Stories / Reels",
        TemplateCategory.ANNOUNCEMENTS: "Анонсы событий",
        TemplateCategory.TESTIMONIALS: "Отзывы клиентов",
        TemplateCategory.BEHIND_SCENES: "За кулисами",
        TemplateCategory.EDUCATIONAL: "Образовательные",
        TemplateCategory.MOTIVATIONAL: "Мотивационные",
        TemplateCategory.SEASONAL: "Праздничные / Сезонные",
        TemplateCategory.CUSTOM: "Пользовательские",
    }
    return labels.get(cat, cat.value)
