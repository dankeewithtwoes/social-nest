"""Application settings.

The project mostly reads uppercase constants from this module.  Internally we
keep a single typed settings object and expose compatibility aliases for the
older services.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

TRUE_VALUES = {"1", "true", "yes", "y", "on", "dev", "debug", "development"}
FALSE_VALUES = {"0", "false", "no", "n", "off", "prod", "production", "release"}


def _parse_boolish(value: Any) -> Any:
    """Accept common deployment labels in boolean env vars."""
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in TRUE_VALUES:
            return True
        if normalized in FALSE_VALUES:
            return False
    return value


class AppSettings(BaseSettings):
    """Typed runtime configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    base_dir: Path = Field(default_factory=lambda: Path(__file__).resolve().parent.parent)

    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    debug: bool = False
    cookie_secure: bool | None = None

    ai_mock: bool = True
    ai_model: str = "google/gemma-4-31b-it:free"
    openai_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None
    hf_api_token: SecretStr | None = None
    openrouter_api_key: SecretStr | None = None
    hf_free_only: bool = False
    site_api_token: str | None = None
    n8n_webhook_secret: str | None = None
    n8n_request_timeout_sec: int = Field(default=45, ge=5, le=300)
    n8n_social_publish_webhook_url: str = (
        "https://curious-gray-n8n.duckdns.org:8443/webhook/hf-saas-social-publish-job"
    )
    n8n_newsroom_webhook_url: str = (
        "https://curious-gray-n8n.duckdns.org:8443/webhook/hf-saas-newsroom-job"
    )
    n8n_blog_factory_webhook_url: str = (
        "https://curious-gray-n8n.duckdns.org:8443/webhook/social-nest/content-plan"
    )
    n8n_video_webhook_url: str = (
        "https://curious-gray-n8n.duckdns.org:8443/webhook/hf-saas-video-job"
    )
    owner_email: str | None = None

    canva_mock: bool = True
    canva_client_id: str | None = None
    canva_client_secret: SecretStr | None = None
    canva_redirect_uri: str = "http://localhost:8000/canva-callback"
    canva_api_base: str = "https://api.canva.com/rest/v1"
    canva_auth_url: str = "https://www.canva.com/api/oauth/authorize"
    canva_token_url: str = "https://api.canva.com/rest/v1/oauth/token"
    canva_scopes: str = (
        "design:content:read design:content:write design:meta:read "
        "asset:read asset:write"
    )

    twitter_client_id: str | None = None
    twitter_client_secret: SecretStr | None = None
    linkedin_client_id: str | None = None
    linkedin_client_secret: SecretStr | None = None
    telegram_bot_token: SecretStr | None = None
    facebook_app_id: str | None = None
    facebook_app_secret: SecretStr | None = None
    vk_app_id: str | None = None
    vk_app_secret: SecretStr | None = None
    vk_service_key: SecretStr | None = None
    max_bot_token: SecretStr | None = None
    youtube_client_id: str | None = None
    youtube_client_secret: SecretStr | None = None

    scheduler_interval_sec: int = Field(default=30, ge=5)

    @field_validator(
        "debug",
        "cookie_secure",
        "ai_mock",
        "canva_mock",
        "hf_free_only",
        mode="before",
    )
    @classmethod
    def parse_boolish(cls, value: Any) -> Any:
        return _parse_boolish(value)


settings = AppSettings()

BASE_DIR = settings.base_dir
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True, parents=True)

AI_MOCK = settings.ai_mock
AI_MODEL = settings.ai_model
OPENAI_API_KEY = settings.openai_api_key
ANTHROPIC_API_KEY = settings.anthropic_api_key
GEMINI_API_KEY = settings.gemini_api_key
GROQ_API_KEY = settings.groq_api_key
HF_API_TOKEN = settings.hf_api_token
OPENROUTER_API_KEY = settings.openrouter_api_key
HF_FREE_ONLY = settings.hf_free_only
SITE_API_TOKEN = settings.site_api_token
N8N_WEBHOOK_SECRET = settings.n8n_webhook_secret
N8N_REQUEST_TIMEOUT_SEC = settings.n8n_request_timeout_sec
N8N_SOCIAL_PUBLISH_WEBHOOK_URL = settings.n8n_social_publish_webhook_url
N8N_VIDEO_WEBHOOK_URL = settings.n8n_video_webhook_url
N8N_NEWSROOM_WEBHOOK_URL = settings.n8n_newsroom_webhook_url
N8N_BLOG_FACTORY_WEBHOOK_URL = settings.n8n_blog_factory_webhook_url
OWNER_EMAIL = settings.owner_email

CANVA_MOCK = settings.canva_mock
CANVA_CLIENT_ID = settings.canva_client_id
CANVA_CLIENT_SECRET = settings.canva_client_secret
CANVA_REDIRECT_URI = settings.canva_redirect_uri
CANVA_API_BASE = settings.canva_api_base
CANVA_AUTH_URL = settings.canva_auth_url
CANVA_TOKEN_URL = settings.canva_token_url
CANVA_SCOPES = settings.canva_scopes

TWITTER_CLIENT_ID = settings.twitter_client_id
TWITTER_CLIENT_SECRET = settings.twitter_client_secret
LINKEDIN_CLIENT_ID = settings.linkedin_client_id
LINKEDIN_CLIENT_SECRET = settings.linkedin_client_secret
TELEGRAM_BOT_TOKEN = settings.telegram_bot_token
FACEBOOK_APP_ID = settings.facebook_app_id
FACEBOOK_APP_SECRET = settings.facebook_app_secret
VK_APP_ID = settings.vk_app_id
VK_APP_SECRET = settings.vk_app_secret
VK_SERVICE_KEY = settings.vk_service_key
MAX_BOT_TOKEN = settings.max_bot_token
YOUTUBE_CLIENT_ID = settings.youtube_client_id
YOUTUBE_CLIENT_SECRET = settings.youtube_client_secret

SCHEDULER_INTERVAL_SEC = settings.scheduler_interval_sec
