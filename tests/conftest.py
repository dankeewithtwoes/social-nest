"""Pytest fixtures and configuration for Social Nest."""

from __future__ import annotations

import asyncio
import sys

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.store.store import AppStore

# Raw store module (bypassing __init__.py re-export).
_store_module = sys.modules["app.store.store"]

# Modules that are known to import ``store`` directly.
_STORE_CONSUMERS = [
    "app.api.accounts",
    "app.api.auth",
    "app.api.posts",
    "app.api.workspace",
    "app.api.team",
    "app.api.scheduler",
    "app.api.templates",
    "app.api.integrations",
    "app.api.autopilot",
    "app.api.rss",
    "app.api.hashtags",
    "app.api.watermark",
    "app.api.media",
    "app.api.inbox",
    "app.api.mentions",
    "app.api.best_time",
    "app.api.reports",
    "app.api.biolink",
    "app.api.analytics",
    "app.api.admin",
    "app.api.bulk",
    "app.api.calendar",
    "app.api.photo_editor",
    "app.api.notifications",
    "app.api.ab_testing",
    "app.api.canva",
    "app.api.ai_images",
    "app.api.ai_studio",
    "app.api.ai",
    "app.api.n8n",
    "app.services.post_service",
    "app.services.scheduler_service",
    "app.services.stats_collector",
]


@pytest.fixture
def client() -> TestClient:
    """FastAPI synchronous test client."""
    return TestClient(app)


@pytest.fixture
def isolated_store(monkeypatch: pytest.MonkeyPatch) -> AppStore:
    """Provide a fresh isolated AppStore that does not touch disk."""
    fresh = AppStore.__new__(AppStore)
    fresh._lock = asyncio.Lock()
    fresh.posts = {}
    fresh.templates = {}
    fresh.accounts = {}
    fresh.canva_designs = {}
    fresh.settings = fresh.settings.__class__() if hasattr(fresh, "settings") else None  # type: ignore[assignment]
    fresh.vk_token = ""
    fresh.vk_user_id = 0
    fresh.tg_bot_token = ""
    fresh.tg_channels = []
    fresh.fb_user_token = ""
    fresh.fb_pages = []
    fresh.twitter_access_token = ""
    fresh.twitter_refresh_token = ""
    fresh.li_access_token = ""
    fresh.li_person_id = ""
    fresh.li_organizations = []
    fresh.max_bot_token = ""
    fresh.max_channels = []
    fresh.yt_access_token = ""
    fresh.yt_refresh_token = ""
    fresh.yt_channel_id = ""
    fresh.canva_token = None
    fresh.canva_user = None
    fresh.canva_state = ""
    fresh.users = {}
    fresh.sessions = {}
    fresh.teams = {}
    fresh.team_memberships = {}
    fresh.team_invites = {}
    fresh.projects = {}
    fresh.proposals = {}
    fresh.team_members = {}
    fresh.post_comments = {}
    fresh.activity_log = []
    fresh.usage_events = []
    fresh.hashtag_sets = {}
    fresh.generated_images = {}
    fresh.rss_feeds = {}
    fresh.monitor_keywords = {}
    fresh.mentions = {}
    fresh.bio_pages = {}
    fresh.watermark_presets = {}
    fresh.webhooks = {}
    fresh.inbox_messages = {}
    fresh.ab_tests = {}
    fresh.report_configs = {}
    fresh.auto_post_campaigns = {}
    fresh.ai_tokens = {}

    # Force debug mode so TestClient accepts cookies over HTTP.
    from app.config import AppSettings

    _test_settings = AppSettings(debug=True)
    monkeypatch.setattr("app.config.settings", _test_settings)
    monkeypatch.setattr("app.main.settings", _test_settings)
    monkeypatch.setattr("app.api.auth.settings", _test_settings)

    # Override the global store in the raw module.
    monkeypatch.setattr(_store_module, "store", fresh)

    # Patch any already-imported consumer modules.
    for mod_name in _STORE_CONSUMERS:
        mod = sys.modules.get(mod_name)
        if mod is not None and hasattr(mod, "store"):
            monkeypatch.setattr(mod, "store", fresh)

    return fresh  # type: ignore[return-value]
