"""Bio Link (Linktree) — mini landing page builder."""
from __future__ import annotations

import html
import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException

from app.models.features import (
    BioBlock,
    BioBlockType,
    BioPage,
    CreateBioPageRequest,
    UpdateBioPageRequest,
)
from app.store.store import store

router = APIRouter(prefix="/biolink", tags=["biolink"])


@router.get("/pages")
async def list_pages() -> Any:
    pages = sorted(store.bio_pages.values(), key=lambda p: p.created_at, reverse=True)
    return {"pages": [p.model_dump() for p in pages]}


@router.post("/pages")
async def create_page(req: CreateBioPageRequest) -> Any:
    # Check unique username
    for p in store.bio_pages.values():
        if p.username == req.username:
            raise HTTPException(400, f"Username '{req.username}' already taken")

    page = BioPage(
        id=uuid.uuid4().hex[:12],
        username=req.username,
        title=req.title,
        bio=req.bio,
    )
    store.bio_pages[page.id] = page
    await store.save_async()
    return page.model_dump()


@router.get("/pages/{page_id}")
async def get_page(page_id: str) -> Any:
    page = store.bio_pages.get(page_id)
    if not page:
        raise HTTPException(404, "Page not found")
    return page.model_dump()


@router.patch("/pages/{page_id}")
async def update_page(page_id: str, req: UpdateBioPageRequest) -> Any:
    page = store.bio_pages.get(page_id)
    if not page:
        raise HTTPException(404, "Page not found")
    if req.title is not None:
        page.title = req.title
    if req.bio is not None:
        page.bio = req.bio
    if req.theme_color is not None:
        page.theme_color = req.theme_color
    if req.background_color is not None:
        page.background_color = req.background_color
    page.updated_at = datetime.now()
    await store.save_async()
    return page.model_dump()


@router.delete("/pages/{page_id}")
async def delete_page(page_id: str) -> Any:
    if page_id not in store.bio_pages:
        raise HTTPException(404, "Page not found")
    store.bio_pages.pop(page_id)
    await store.save_async()
    return {"ok": True}


# ── Blocks ───────────────────────────────────────────────────

@router.post("/pages/{page_id}/blocks")
async def add_block(page_id: str, type: BioBlockType, title: str | None = None, url: str | None = None, icon: str | None = None) -> Any:
    page = store.bio_pages.get(page_id)
    if not page:
        raise HTTPException(404, "Page not found")

    block = BioBlock(
        id=uuid.uuid4().hex[:8],
        type=type,
        title=title,
        url=url,
        icon=icon,
        order=len(page.blocks),
    )
    page.blocks.append(block)
    page.updated_at = datetime.now()
    await store.save_async()
    return block.model_dump()


@router.delete("/pages/{page_id}/blocks/{block_id}")
async def remove_block(page_id: str, block_id: str) -> Any:
    page = store.bio_pages.get(page_id)
    if not page:
        raise HTTPException(404, "Page not found")
    page.blocks = [b for b in page.blocks if b.id != block_id]
    # Re-order
    for i, b in enumerate(page.blocks):
        b.order = i
    page.updated_at = datetime.now()
    await store.save_async()
    return {"ok": True}


@router.post("/pages/{page_id}/blocks/reorder")
async def reorder_blocks(page_id: str, block_ids: list[str]) -> Any:
    """Reorder blocks by providing a list of block IDs in desired order."""
    page = store.bio_pages.get(page_id)
    if not page:
        raise HTTPException(404, "Page not found")

    block_map = {b.id: b for b in page.blocks}
    new_blocks = []
    for i, bid in enumerate(block_ids):
        if bid in block_map:
            block_map[bid].order = i
            new_blocks.append(block_map[bid])
    page.blocks = new_blocks
    page.updated_at = datetime.now()
    await store.save_async()
    return {"ok": True}


@router.get("/pages/{page_id}/preview")
async def preview_page(page_id: str) -> Any:
    """Generate HTML preview for the bio page."""
    page = store.bio_pages.get(page_id)
    if not page:
        raise HTTPException(404, "Page not found")

    blocks_html = ""
    for block in sorted(page.blocks, key=lambda b: b.order):
        safe_title = html.escape(block.title or "")
        safe_url = html.escape(block.url or "#")
        if block.type == BioBlockType.LINK:
            blocks_html += f'<a href="{safe_url}" class="block">{safe_title or "Link"}</a>\n'
        elif block.type == BioBlockType.BUTTON:
            blocks_html += f'<a href="{safe_url}" class="button">{safe_title or "Button"}</a>\n'
        elif block.type == BioBlockType.TEXT:
            blocks_html += f'<p class="text">{safe_title}</p>\n'
        else:
            fallback = html.escape(block.type.value)
            blocks_html += f'<div class="block">{safe_title or fallback}</div>\n'

    safe_title = html.escape(page.title)
    safe_bio = html.escape(page.bio or "")
    safe_bg = html.escape(page.background_color or "#ffffff")
    safe_theme = html.escape(page.theme_color or "#000000")

    html_content = f"""<!DOCTYPE html>
<html>
<head><title>{safe_title}</title>
<style>
body {{
    font-family: sans-serif; background: {safe_bg};
    display: flex; justify-content: center; padding: 40px 20px;
}}
.container {{ max-width: 400px; text-align: center; }}
h1 {{ color: {safe_theme}; }}
.block, .button {{
    display: block; padding: 14px 20px; margin: 10px 0;
    background: white; border-radius: 12px; text-decoration: none;
    color: #333; box-shadow: 0 2px 8px rgba(0,0,0,0.1);
}}
.button {{ background: {safe_theme}; color: white; }}
.text {{ color: #666; }}
</style></head>
<body><div class="container">
<h1>{safe_title}</h1>
<p>{safe_bio}</p>
{blocks_html}
</div></body></html>"""

    return {"html": html_content, "url": f"/bio/{page.username}"}


@router.get("/pages/{page_id}/analytics")
async def page_analytics(page_id: str) -> Any:
    """Mock analytics for bio page."""
    page = store.bio_pages.get(page_id)
    if not page:
        raise HTTPException(404, "Page not found")
    import random
    return {
        "total_views": random.randint(100, 5000),
        "total_clicks": page.total_clicks or random.randint(50, 2000),
        "click_rate": round(random.uniform(0.2, 0.6), 2),
        "top_block": page.blocks[0].title if page.blocks else None,
        "by_block": [
            {"block_id": b.id, "title": b.title, "clicks": random.randint(10, 500)}
            for b in page.blocks
        ],
    }
