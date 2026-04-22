"""App configuration via environment variables."""
from __future__ import annotations
import os
from pathlib import Path

# Load .env if present
_env_file = Path(__file__).parent.parent / ".env"
if _env_file.exists():
    for _line in _env_file.read_text(encoding="utf-8").splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _, _v = _line.partition("=")
            os.environ.setdefault(_k.strip(), _v.strip())

# ── Paths ─────────────────────────────────────────────────────
BASE_DIR  = Path(__file__).parent.parent
DATA_DIR  = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)

# ── AI ────────────────────────────────────────────────────────
AI_MOCK          = os.getenv("AI_MOCK", "true").lower() == "true"
OPENAI_API_KEY   = os.getenv("OPENAI_API_KEY", "")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
AI_MODEL         = os.getenv("AI_MODEL", "gpt-4o-mini")   # or claude-sonnet-4-6

# ── Free AI APIs ─────────────────────────────────────────────
GEMINI_API_KEY   = os.getenv("GEMINI_API_KEY", "")
GROQ_API_KEY     = os.getenv("GROQ_API_KEY", "")
HF_API_TOKEN     = os.getenv("HF_API_TOKEN", "")

# ── Canva ─────────────────────────────────────────────────────
CANVA_CLIENT_ID     = os.getenv("CANVA_CLIENT_ID", "")
CANVA_CLIENT_SECRET = os.getenv("CANVA_CLIENT_SECRET", "")
CANVA_REDIRECT_URI  = os.getenv("CANVA_REDIRECT_URI", "http://localhost:8000/canva-callback")
CANVA_MOCK          = os.getenv("CANVA_MOCK", "true").lower() == "true"
CANVA_API_BASE      = "https://api.canva.com/rest/v1"
CANVA_AUTH_URL      = "https://www.canva.com/api/oauth/authorize"
CANVA_TOKEN_URL     = "https://api.canva.com/rest/v1/oauth/token"
CANVA_SCOPES        = "design:content:read design:content:write design:meta:read asset:read asset:write"

# ── Social OAuth (all stubs for MVP) ──────────────────────────
TWITTER_CLIENT_ID     = os.getenv("TWITTER_CLIENT_ID", "")
TWITTER_CLIENT_SECRET = os.getenv("TWITTER_CLIENT_SECRET", "")
INSTAGRAM_CLIENT_ID   = os.getenv("INSTAGRAM_CLIENT_ID", "")
LINKEDIN_CLIENT_ID    = os.getenv("LINKEDIN_CLIENT_ID", "")
LINKEDIN_CLIENT_SECRET = os.getenv("LINKEDIN_CLIENT_SECRET", "")
TELEGRAM_BOT_TOKEN    = os.getenv("TELEGRAM_BOT_TOKEN", "")
FACEBOOK_APP_ID       = os.getenv("FACEBOOK_APP_ID", "")
FACEBOOK_APP_SECRET   = os.getenv("FACEBOOK_APP_SECRET", "")
VK_APP_ID             = os.getenv("VK_APP_ID", "")
VK_APP_SECRET         = os.getenv("VK_APP_SECRET", "")
VK_SERVICE_KEY        = os.getenv("VK_SERVICE_KEY", "")
MAX_BOT_TOKEN         = os.getenv("MAX_BOT_TOKEN", "")
YOUTUBE_CLIENT_ID     = os.getenv("YOUTUBE_CLIENT_ID", "")
YOUTUBE_CLIENT_SECRET = os.getenv("YOUTUBE_CLIENT_SECRET", "")

# ── Scheduler ─────────────────────────────────────────────────
SCHEDULER_INTERVAL_SEC = int(os.getenv("SCHEDULER_INTERVAL_SEC", "30"))

# ── Server ────────────────────────────────────────────────────
HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "8000"))
