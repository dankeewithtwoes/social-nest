"""White-label analytics reports with downloadable PDF output."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.config import DATA_DIR
from app.models.enums import Platform
from app.models.features import CreateReportRequest, GeneratedReport, ReportConfig
from app.models.post import Post
from app.store.store import store

router = APIRouter(prefix="/reports", tags=["reports"])
REPORT_DIR = DATA_DIR / "reports"


@router.get("/configs")
async def list_report_configs() -> dict[str, Any]:
    configs = sorted(store.report_configs.values(), key=lambda item: item.created_at, reverse=True)
    return {"configs": [config.model_dump() for config in configs]}


@router.post("/configs")
async def create_report_config(req: CreateReportRequest) -> dict[str, Any]:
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
    await store.save_async()
    return config.model_dump()


@router.get("/configs/{config_id}")
async def get_report_config(config_id: str) -> dict[str, Any]:
    config = store.report_configs.get(config_id)
    if not config:
        raise HTTPException(404, "Report config not found")
    return config.model_dump()


@router.delete("/configs/{config_id}")
async def delete_report_config(config_id: str) -> dict[str, Any]:
    if config_id not in store.report_configs:
        raise HTTPException(404, "Report config not found")
    store.report_configs.pop(config_id)
    await store.save_async()
    return {"ok": True}


@router.post("/generate/{config_id}")
async def generate_report(config_id: str) -> dict[str, Any]:
    """Generate analytics JSON and a branded PDF file."""
    config = store.report_configs.get(config_id)
    if not config:
        raise HTTPException(404, "Report config not found")

    report_data = _build_report_data(config)
    report_id = uuid.uuid4().hex[:12]
    filepath = (REPORT_DIR / f"{report_id}.pdf").resolve()
    try:
        filepath.relative_to(REPORT_DIR.resolve())
    except (ValueError, RuntimeError):
        raise HTTPException(400, "Invalid report path") from None

    await asyncio.to_thread(REPORT_DIR.mkdir, parents=True, exist_ok=True)
    await asyncio.to_thread(_write_report_pdf, filepath, report_data)

    report = GeneratedReport(
        id=report_id,
        config_id=config_id,
        file_url=f"/api/v1/reports/download/{report_id}",
        generated_at=datetime.now(),
    )

    return {
        "report": report.model_dump(),
        "data": report_data,
    }


@router.get("/download/{report_id}")
async def download_report(report_id: str) -> FileResponse:
    """Download a previously generated PDF report."""
    if Path(report_id).name != report_id:
        raise HTTPException(400, "Invalid report id")
    filepath = (REPORT_DIR / f"{report_id}.pdf").resolve()
    try:
        filepath.relative_to(REPORT_DIR.resolve())
    except (ValueError, RuntimeError):
        raise HTTPException(400, "Invalid report id") from None
    if not filepath.exists() or not filepath.is_file():
        raise HTTPException(404, "Report not found")
    return FileResponse(filepath, media_type="application/pdf", filename=f"{report_id}.pdf")


def _build_report_data(config: ReportConfig) -> dict[str, Any]:
    platforms = config.platforms or list(Platform)
    end_date = datetime.now()
    start_date = end_date - timedelta(days=config.period_days)
    posts_in_period = [
        post
        for post in store.posts.values()
        if post.created_at >= start_date
        and any(platform in post.platforms for platform in platforms)
    ]

    platform_rows = [_platform_row(platform, posts_in_period) for platform in platforms]
    total_reach = sum(row["reach"] for row in platform_rows)
    total_engagement = sum(
        row["likes"] + row["comments"] + row["shares"]
        for row in platform_rows
    )
    avg_engagement_rate = (
        round(total_engagement / total_reach * 100, 2)
        if total_reach
        else 0.0
    )

    return {
        "company_name": config.company_name or "Social Nest",
        "brand_color": config.brand_color,
        "logo_url": config.logo_url,
        "period": {
            "start": start_date.strftime("%Y-%m-%d"),
            "end": end_date.strftime("%Y-%m-%d"),
            "days": config.period_days,
        },
        "summary": {
            "total_posts": len(posts_in_period),
            "total_reach": total_reach,
            "total_engagement": total_engagement,
            "avg_engagement_rate": avg_engagement_rate,
            "follower_growth": 0,
            "data_source": "connected_platform_analytics_and_local_posts",
        },
        "by_platform": platform_rows,
        "top_posts": _top_posts(posts_in_period),
        "recommendations": _recommendations(posts_in_period, platform_rows),
    }


def _platform_row(platform: Platform, posts: list[Post]) -> dict[str, Any]:
    matching_posts = [post for post in posts if platform in post.platforms]
    analytics = [
        item
        for post in matching_posts
        for item in post.analytics
        if item.platform == platform
    ]
    likes = sum(item.likes for item in analytics)
    comments = sum(item.comments for item in analytics)
    shares = sum(item.shares for item in analytics)
    reach = sum(item.reached_audience or item.views or 0 for item in analytics)
    engagement_rate = round((likes + comments + shares) / reach * 100, 2) if reach else 0.0
    return {
        "platform": platform.value,
        "posts": len(matching_posts),
        "reach": reach,
        "likes": likes,
        "comments": comments,
        "shares": shares,
        "engagement_rate": engagement_rate,
    }


def _top_posts(posts: list[Post]) -> list[dict[str, Any]]:
    def engagement(post: Post) -> int:
        return sum(item.likes + item.comments + item.shares for item in post.analytics)

    return [
        {
            "content": post.content[:100],
            "platforms": [platform.value for platform in post.platforms],
            "engagement": engagement(post),
            "date": post.created_at.strftime("%Y-%m-%d"),
        }
        for post in sorted(posts, key=engagement, reverse=True)[:5]
    ]


def _recommendations(posts: list[Post], rows: list[dict[str, Any]]) -> list[str]:
    if not posts:
        return [
            "Connect social accounts or import history to unlock richer analytics.",
            "Publish at least 5 posts in the selected period before comparing platforms.",
        ]
    best = max(rows, key=lambda row: row["engagement_rate"], default=None)
    recommendations = ["Keep review-ready drafts for every RSS/autopilot item before publishing."]
    if best and best["engagement_rate"] > 0:
        recommendations.append(
            f"Prioritize {best['platform']} content: it has the strongest engagement rate."
        )
    else:
        recommendations.append("Collect platform analytics to calculate engagement quality.")
    return recommendations


def _write_report_pdf(filepath: Path, report_data: dict[str, Any]) -> None:
    styles = getSampleStyleSheet()
    document = SimpleDocTemplate(str(filepath), pagesize=A4, title="Social Nest Report")
    story = [
        Paragraph(f"{report_data['company_name']} Analytics Report", styles["Title"]),
        Spacer(1, 12),
        Paragraph(
            f"Period: {report_data['period']['start']} - {report_data['period']['end']}",
            styles["Normal"],
        ),
        Spacer(1, 18),
        Paragraph("Summary", styles["Heading2"]),
        _table(
            [
                ["Metric", "Value"],
                ["Total posts", str(report_data["summary"]["total_posts"])],
                ["Total reach", str(report_data["summary"]["total_reach"])],
                ["Total engagement", str(report_data["summary"]["total_engagement"])],
                ["Average engagement rate", f"{report_data['summary']['avg_engagement_rate']}%"],
            ]
        ),
        Spacer(1, 18),
        Paragraph("Platform breakdown", styles["Heading2"]),
        _table(
            [["Platform", "Posts", "Reach", "Likes", "Comments", "Shares", "ER"]]
            + [
                [
                    row["platform"],
                    str(row["posts"]),
                    str(row["reach"]),
                    str(row["likes"]),
                    str(row["comments"]),
                    str(row["shares"]),
                    f"{row['engagement_rate']}%",
                ]
                for row in report_data["by_platform"]
            ]
        ),
        Spacer(1, 18),
        Paragraph("Recommendations", styles["Heading2"]),
    ]
    for recommendation in report_data["recommendations"]:
        story.append(Paragraph(f"- {recommendation}", styles["Normal"]))
    document.build(story)


def _table(rows: list[list[str]]) -> Table:
    table = Table(rows, hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#111827")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CBD5E1")),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    return table
