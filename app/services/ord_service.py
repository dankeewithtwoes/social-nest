"""ORD creative registration and ad marking helpers."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime
from typing import Any

from app.models.ord import OrdCreative
from app.models.post import Post
from app.store.store import store


def is_mock() -> bool:
    """Return whether ORD registration uses the local mock provider."""
    return True


def _new_erid() -> str:
    return f"2Vtzq{uuid.uuid4().hex[:10]}"


async def register_creative(
    post: Post,
    *,
    advertiser_name: str,
    advertiser_inn: str,
    contract_number: str | None = None,
    contract_date: str | None = None,
) -> OrdCreative:
    """Register a post as an advertising creative and attach the ERID."""
    existing = next(
        (
            creative
            for creative in store.ord_creatives.values()
            if creative.post_id == post.id and creative.team_id == post.team_id
        ),
        None,
    )
    if existing is not None:
        return existing

    creative = OrdCreative(
        id=uuid.uuid4().hex[:12],
        team_id=post.team_id,
        post_id=post.id,
        erid=_new_erid(),
        advertiser_name=advertiser_name,
        advertiser_inn=advertiser_inn,
        contract_number=contract_number,
        contract_date=contract_date,
        description=post.content[:500],
    )
    store.ord_creatives[creative.id] = creative
    post.is_ad = True
    post.erid = creative.erid
    post.ad_advertiser_name = advertiser_name
    post.ad_advertiser_inn = advertiser_inn
    await store.save_async()
    return creative


async def ensure_creative_for_post(post: Post) -> OrdCreative | None:
    """Create a creative for an ad post when advertiser data is available."""
    if not post.is_ad:
        return None
    existing = next(
        (
            creative
            for creative in store.ord_creatives.values()
            if creative.post_id == post.id and creative.team_id == post.team_id
        ),
        None,
    )
    if existing is not None:
        post.erid = existing.erid
        return existing
    if post.ad_advertiser_name and post.ad_advertiser_inn:
        return await register_creative(
            post,
            advertiser_name=post.ad_advertiser_name,
            advertiser_inn=post.ad_advertiser_inn,
        )
    return None


async def ensure_ad_marked(post: Post) -> None:
    """Append required ad marker text to a post before publishing."""
    creative = await ensure_creative_for_post(post)
    erid = post.erid or (creative.erid if creative else None)
    if not post.is_ad or not erid:
        return
    lower = post.content.lower()
    marker_bits = []
    if "реклама" not in lower and "advertisement" not in lower:
        advertiser = post.ad_advertiser_name or (creative.advertiser_name if creative else "")
        inn = post.ad_advertiser_inn or (creative.advertiser_inn if creative else "")
        legal = "Реклама"
        if advertiser:
            legal += f". {advertiser}"
        if inn:
            legal += f", ИНН {inn}"
        marker_bits.append(legal)
    if "erid" not in lower:
        marker_bits.append(f"erid: {erid}")
    if marker_bits:
        post.content = f"{post.content.rstrip()}\n\n" + "\n".join(marker_bits)


def creatives_for_workspace(team_id: str) -> list[OrdCreative]:
    """Return registered creatives for a workspace."""
    rows = [creative for creative in store.ord_creatives.values() if creative.team_id == team_id]
    rows.sort(key=lambda item: item.registered_at, reverse=True)
    return rows


def monthly_report(team_id: str, month: str) -> dict[str, Any]:
    """Return a JSON ERIR-style report for a workspace and month."""
    rows = [
        creative
        for creative in creatives_for_workspace(team_id)
        if creative.registered_at.strftime("%Y-%m") == month
    ]
    return {
        "month": month,
        "total": len(rows),
        "creatives": [creative.model_dump(mode="json") for creative in rows],
    }


def monthly_report_csv(team_id: str, month: str) -> str:
    """Return a CSV ERIR-style report for a workspace and month."""
    output = io.StringIO()
    writer = csv.DictWriter(
        output,
        fieldnames=[
            "erid",
            "post_id",
            "advertiser_name",
            "advertiser_inn",
            "contract_number",
            "registered_at",
        ],
    )
    writer.writeheader()
    for creative in monthly_report(team_id, month).get("creatives", []):
        row = dict(creative)
        writer.writerow(
            {
                "erid": row.get("erid"),
                "post_id": row.get("post_id"),
                "advertiser_name": row.get("advertiser_name"),
                "advertiser_inn": row.get("advertiser_inn"),
                "contract_number": row.get("contract_number") or "",
                "registered_at": row.get("registered_at") or datetime.now().isoformat(),
            }
        )
    return output.getvalue()
