"""White-label Analytics Reports — branded PDF report generation (stub)."""
from __future__ import annotations

import random
import uuid
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, HTTPException

from app.models.enums import Platform
from app.models.features import CreateReportRequest, GeneratedReport, ReportConfig
from app.store.store import store

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("/configs")
async def list_report_configs():
    configs = sorted(store.report_configs.values(), key=lambda c: c.created_at, reverse=True)
    return {"configs": [c.model_dump() for c in configs]}


@router.post("/configs")
async def create_report_config(req: CreateReportRequest):
    config = ReportConfig(
        id=uuid.uuid4().hex[:12],
        name=req.name,
        logo_url=req.logo_url,
        brand_color=req.brand_color,
        company_name=req.company_name,
        platforms=req.platforms,
        period_days=req.period_days,
    )
    store.report_configs[config.id] = config
    store.save()
    return config.model_dump()


@router.get("/configs/{config_id}")
async def get_report_config(config_id: str):
    config = store.report_configs.get(config_id)
    if not config:
        raise HTTPException(404, "Report config not found")
    return config.model_dump()


@router.delete("/configs/{config_id}")
async def delete_report_config(config_id: str):
    if config_id not in store.report_configs:
        raise HTTPException(404, "Report config not found")
    store.report_configs.pop(config_id)
    store.save()
    return {"ok": True}


@router.post("/generate/{config_id}")
async def generate_report(config_id: str):
    """Generate a branded analytics report (stub — returns mock data)."""
    config = store.report_configs.get(config_id)
    if not config:
        raise HTTPException(404, "Report config not found")

    platforms = config.platforms or list(Platform)
    end_date = datetime.now()
    start_date = end_date - timedelta(days=config.period_days)

    # Collect post stats for the period
    posts_in_period = [
        p for p in store.posts.values()
        if p.created_at >= start_date
    ]

    # Generate mock report data
    report_data = {
        "company_name": config.company_name,
        "brand_color": config.brand_color,
        "logo_url": config.logo_url,
        "period": {
            "start": start_date.strftime("%Y-%m-%d"),
            "end": end_date.strftime("%Y-%m-%d"),
            "days": config.period_days,
        },
        "summary": {
            "total_posts": len(posts_in_period),
            "total_reach": random.randint(5000, 50000),
            "total_engagement": random.randint(500, 5000),
            "avg_engagement_rate": round(random.uniform(2.0, 8.0), 2),
            "follower_growth": random.randint(50, 500),
        },
        "by_platform": [
            {
                "platform": pl.value,
                "posts": random.randint(2, 20),
                "reach": random.randint(1000, 10000),
                "likes": random.randint(100, 1000),
                "comments": random.randint(10, 200),
                "shares": random.randint(5, 100),
                "engagement_rate": round(random.uniform(1.5, 7.0), 2),
            }
            for pl in platforms
        ],
        "top_posts": [
            {
                "content": p.content[:100],
                "platforms": [pl.value for pl in p.platforms],
                "engagement": random.randint(50, 500),
                "date": p.created_at.strftime("%Y-%m-%d"),
            }
            for p in sorted(posts_in_period, key=lambda x: x.created_at, reverse=True)[:5]
        ],
        "recommendations": [
            "Increase posting frequency on Instagram — high engagement potential",
            "Best performing content type: educational posts",
            "Consider posting more on Tuesdays and Thursdays (peak engagement days)",
        ],
    }

    report = GeneratedReport(
        id=uuid.uuid4().hex[:12],
        config_id=config_id,
        file_url=f"/api/v1/reports/download/{uuid.uuid4().hex[:12]}",
        generated_at=datetime.now(),
    )

    return {
        "report": report.model_dump(),
        "data": report_data,
        "note": "Stub: in production, a branded PDF will be generated using the report data. "
                "Currently returns raw JSON data that can be rendered client-side.",
    }


@router.get("/download/{report_id}")
async def download_report(report_id: str):
    """Download generated report (stub)."""
    return {
        "note": "Stub: PDF generation will be implemented using ReportLab or WeasyPrint. "
                "For now, use /generate endpoint to get report data in JSON format.",
        "report_id": report_id,
    }
