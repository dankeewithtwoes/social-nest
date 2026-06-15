"""Stage 3-4 feature integration tests for the JSON-backed app."""

from __future__ import annotations

import base64
import io

from fastapi.testclient import TestClient
from PIL import Image

from app.models.enums import PostStatus
from app.store.store import AppStore


def _register(client: TestClient, email: str) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "secret123", "name": email.split("@")[0]},
    )
    assert response.status_code == 200, response.text


def _first_team_id(store: AppStore) -> str:
    return next(iter(store.teams))


def _png_data_url(width: int = 64, height: int = 64) -> str:
    image = Image.new("RGBA", (width, height), (240, 90, 40, 255))
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def test_stage34_dzen_and_rutube_are_publishable_platforms(
    client: TestClient,
    isolated_store: AppStore,
) -> None:
    """Dzen/RuTube should connect, validate as platforms, and publish in mock mode."""
    _register(client, "stage34-platforms@example.com")

    assert client.post("/api/v1/dzen/set-token", json={"token": "dzen-token"}).status_code == 200
    assert client.get("/api/v1/dzen/status").json()["connected"] is True

    dzen_post = client.post(
        "/api/v1/posts",
        json={"content": "Article for Dzen", "platforms": ["dzen"]},
    )
    assert dzen_post.status_code == 201, dzen_post.text
    published = client.post(f"/api/v1/posts/{dzen_post.json()['id']}/publish").json()
    assert published["status"] == PostStatus.PUBLISHED.value
    assert published["platform_post_ids"]["dzen"].startswith("dzen-")

    assert client.post("/api/v1/rutube/set-token", json={"token": "rt-token"}).status_code == 200
    no_video = client.post(
        "/api/v1/posts",
        json={"content": "RuTube without video", "platforms": ["rutube"]},
    ).json()
    failed = client.post(f"/api/v1/posts/{no_video['id']}/publish").json()
    assert failed["status"] == PostStatus.FAILED.value

    with_video = client.post(
        "/api/v1/posts",
        json={
            "content": "RuTube video",
            "platforms": ["rutube"],
            "rutube_video_url": "https://example.com/video.mp4",
        },
    ).json()
    published_rt = client.post(f"/api/v1/posts/{with_video['id']}/publish").json()
    assert published_rt["platform_post_ids"]["rutube"].startswith("rutube-")


def test_stage34_ord_registers_and_marks_ad_posts(
    client: TestClient,
    isolated_store: AppStore,
) -> None:
    """Ad posts should get erid, registry rows, and risk-check RF ad signals."""
    _register(client, "stage34-ord@example.com")
    post = client.post(
        "/api/v1/posts",
        json={
            "content": "Новый продукт уже в продаже",
            "platforms": ["vk"],
            "is_ad": True,
            "ad_advertiser_name": "ООО Ромашка",
            "ad_advertiser_inn": "7701234567",
        },
    ).json()

    registered = client.post(
        "/api/v1/ord/register",
        json={
            "post_id": post["id"],
            "advertiser_name": "ООО Ромашка",
            "advertiser_inn": "7701234567",
            "contract_number": "D-42",
        },
    )
    assert registered.status_code == 200, registered.text
    erid = registered.json()["erid"]
    assert erid.startswith("2Vtzq")

    published = client.post(f"/api/v1/posts/{post['id']}/publish").json()
    assert published["erid"] == erid
    assert "Реклама. ООО Ромашка, ИНН 7701234567" in published["content"]
    assert f"erid: {erid}" in published["content"]

    month = published["published_at"][:7]
    report = client.get(f"/api/v1/ord/report?month={month}").json()
    assert report["total"] == 1
    assert report["creatives"][0]["advertiser_inn"] == "7701234567"
    assert "erid" in client.get(f"/api/v1/ord/report?month={month}&fmt=csv").text.splitlines()[0]

    risk = client.post(
        "/api/v1/risk-check",
        json={"content": "Новый продукт уже в продаже", "platforms": ["vk"], "is_ad": True},
    ).json()
    assert "ad_marking" in risk["categories"]


def test_stage34_editor_projects_brand_kit_and_stock_music(
    client: TestClient,
    isolated_store: AppStore,
    tmp_path,
    monkeypatch,
) -> None:
    """Stage 3 editors should persist projects and export canvas images."""
    import app.api.media as media_api

    monkeypatch.setattr(media_api, "UPLOAD_DIR", tmp_path)
    _register(client, "stage34-editors@example.com")

    preset = client.post(
        "/api/v1/video-editor/subtitle-presets",
        json={"name": "Brand", "primary_color": "#FFD700", "position": "top"},
    )
    assert preset.status_code == 200, preset.text
    preset_id = preset.json()["id"]
    assert "PrimaryColour=&H0000D7FF&" in isolated_store.subtitle_presets[preset_id].force_style()

    project = client.post("/api/v1/video-editor/projects", json={"name": "Promo"}).json()
    assert [track["kind"] for track in project["tracks"]] == ["video", "audio", "text", "subtitle"]
    saved = client.put(
        f"/api/v1/video-editor/projects/{project['id']}",
        json={"aspect": "16:9", "tracks": [{"kind": "video", "clips": []}]},
    )
    assert saved.status_code == 200
    assert client.get("/api/v1/video-editor/projects").json()["projects"][0]["id"] == project["id"]

    tracks = client.get("/api/v1/video-editor/stock-music").json()["tracks"]
    assert len(tracks) == 5
    assert client.get(tracks[0]["url"]).headers["content-type"].startswith("audio/wav")

    photo_project = client.post(
        "/api/v1/photo-editor/projects",
        json={"name": "Cover", "width": 1080, "height": 1920},
    ).json()
    exported = client.post(
        "/api/v1/photo-editor/export",
        json={"data_url": _png_data_url(), "format": "webp", "project_id": photo_project["id"]},
    )
    assert exported.status_code == 200, exported.text
    assert exported.json()["url"].endswith(".webp")
    assert client.get(f"/api/v1/photo-editor/projects/{photo_project['id']}").json()["preview_url"]
    assert len(client.get("/api/v1/media/library").json()["items"]) == 1

    defaults = client.get("/api/v1/photo-editor/brand-kit").json()
    assert defaults["primary_color"] == "#EA6A3B"
    saved_brand = client.put(
        "/api/v1/photo-editor/brand-kit",
        json={"logo_url": "/api/v1/media/uploads/logo.png", "primary_color": "#112233"},
    )
    assert saved_brand.status_code == 200
    assert client.get("/api/v1/photo-editor/brand-kit").json()["primary_color"] == "#112233"


def test_stage34_billing_jobs_reels_and_clipper(
    client: TestClient,
    isolated_store: AppStore,
    monkeypatch,
) -> None:
    """Billing, inline queue jobs, reels, and clipper should work without Redis."""
    _register(client, "stage34-jobs@example.com")
    plans = client.get("/api/v1/billing/plans").json()["plans"]
    assert {plan["id"] for plan in plans} == {"free", "starter", "pro", "agency"}

    team_id = _first_team_id(isolated_store)
    isolated_store.usage_counters[(team_id, "posts")] = 30
    quota_block = client.post("/api/v1/posts", json={"content": "over", "platforms": ["vk"]})
    assert quota_block.status_code == 402
    assert quota_block.json()["code"] == "quota_exceeded"

    checkout = client.post("/api/v1/billing/checkout", json={"plan": "pro"}).json()
    assert client.get(checkout["confirmation_url"]).json()["plan"] == "pro"
    assert client.post("/api/v1/posts", json={"content": "ok", "platforms": ["vk"]}).status_code == 201

    async def fake_edit(video_url: str, operations: list[dict]) -> dict:
        return {"video_url": "/api/v1/video-editor/files/out.mp4", "duration": 3.0}

    monkeypatch.setattr("app.services.video_editor_service.edit_video", fake_edit)
    queued = client.post(
        "/api/v1/video-editor/edit",
        json={"video_url": "/api/v1/video-editor/files/in.mp4", "operations": []},
    ).json()
    assert queued["status"] == "queued"
    job = client.get(f"/api/v1/jobs/{queued['job_id']}").json()
    assert job["status"] == "done"
    assert job["result"]["video_url"].endswith("out.mp4")

    post = client.post("/api/v1/posts", json={"content": "Launch. Important!", "platforms": ["vk"]}).json()
    reel = client.post("/api/v1/reels/from-post", json={"post_id": post["id"]}).json()
    reel_job = client.get(f"/api/v1/jobs/{reel['job_id']}").json()
    assert reel_job["status"] == "done"
    assert reel_job["result"]["video_url"].endswith(".mp4")

    clipper = client.post(
        "/api/v1/clipper/analyze",
        json={"video_url": "/api/v1/video-editor/files/source.mp4", "max_clips": 3},
    ).json()
    clipper_job = client.get(f"/api/v1/jobs/{clipper['job_id']}").json()
    assert 1 <= len(clipper_job["result"]["clips"]) <= 3
