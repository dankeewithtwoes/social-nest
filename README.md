# Social Nest

Social Nest is a FastAPI application for planning, generating, publishing, and analyzing social media content. The frontend is plain HTML/CSS/JavaScript served by the backend.

## Stack

- Python 3.12
- FastAPI and Uvicorn
- Pydantic Settings (secrets use `SecretStr`)
- Plain frontend in `frontend/`
- JSON persistence in `data/store.json`
- Ruff + mypy + pytest for quality

## Quick Start

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
# or install dev deps too:
pip install pytest pytest-asyncio httpx ruff mypy
```

### Makefile shortcuts

```bash
make test       # pytest
make lint       # ruff check
make format     # ruff format
make typecheck  # mypy
make run        # uvicorn dev server
```

## Run Locally

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open:

- App: http://127.0.0.1:8000
- API docs: http://127.0.0.1:8000/docs
- Health check: http://127.0.0.1:8000/health

## Configuration

Copy `.env.example` to `.env` and fill only the integrations you use. The app works in mock mode by default:

```env
AI_MOCK=true
CANVA_MOCK=true
```

Useful production values:

```env
DEBUG=false
AI_MOCK=false
CANVA_MOCK=false
```

`DEBUG=release`, `DEBUG=production`, and `DEBUG=prod` are also accepted as `false`.

### n8n + Hugging Face Workflows

n8n automations live inside the product areas that use them: AI Studio for
video, Autopilot for content plans, and RSS for newsroom/RSS drafts. The browser
never receives Hugging Face credentials; n8n calls backend-owned helper
endpoints for AI text/video work. If Hugging Face serverless calls are
rate-limited, unavailable, or return a billing/credits error, the backend records
a warning and returns a local fallback result.

Video jobs are a two-step flow: the site first asks the backend/HF for a script
preview with scenes, image prompts, style, tone, and references; n8n launch is
blocked until the user approves that script. Production importable workflows live
in `docs/n8n/hf-saas-video-job.json`, `docs/n8n/hf-saas-newsroom-job.json`, and
`docs/n8n/hf-saas-blog-factory-job.json`.

Configure the production server with real secrets in the process environment or
`.env` file only:

```env
AI_MOCK=false
HF_FREE_ONLY=false
HF_API_TOKEN=hf_...
SITE_API_TOKEN=change-me-site-token
N8N_WEBHOOK_SECRET=change-me-n8n-secret
OWNER_EMAIL=owner@example.com
N8N_SOCIAL_PUBLISH_WEBHOOK_URL=https://curious-gray-n8n.duckdns.org:8443/webhook/hf-saas-social-publish-job
N8N_NEWSROOM_WEBHOOK_URL=https://curious-gray-n8n.duckdns.org:8443/webhook/hf-saas-newsroom-job
N8N_BLOG_FACTORY_WEBHOOK_URL=https://curious-gray-n8n.duckdns.org:8443/webhook/social-nest/content-plan
N8N_VIDEO_WEBHOOK_URL=https://curious-gray-n8n.duckdns.org:8443/webhook/hf-saas-video-job
```

Use the same `N8N_WEBHOOK_SECRET` in n8n for `x-n8n-secret` callbacks. Rotate any
token that was pasted into chat or screenshots before deploying.
Production uses active n8n webhook URLs (`/webhook/...`) after each workflow is
published. `.env.example` keeps `/webhook-test/...` examples for local workflow
editor checks; test URLs are reported as not release-ready in the owner admin.

## Project Layout

```text
app/
  api/          FastAPI routers
  constants/    Prompt and preset data
  models/       Pydantic models
  services/     Business logic, external API clients, shared HTTP client
  store/        JSON-backed app state (with asyncio.Lock for async safety)
  utils/        Shared helpers
frontend/       Static frontend and OAuth callback pages
tests/          pytest suite (conftest.py with isolated store fixtures)
pyproject.toml  Unified config for ruff, pytest, mypy
Makefile        Common dev tasks
requirements.txt
.env.example
```

## Quality & Security Improvements

- **Shared HTTP client** with connection pooling (`app/services/http_client.py`)
- **Path traversal protection** in file-serving endpoints (`ai_images`, `ai_studio`)
- **XSS prevention** via `html.escape` in bio-link preview generator
- **Secure cookies** (`secure=True` in production)
- **CORS hardened** — no longer combines `allow_origins=["*"]` with credentials
- **Config secrets** use Pydantic `SecretStr` to avoid accidental logging
- **Store layer** has `asyncio.Lock` for safe concurrent writes
- **Global exception handler** exposes details only in debug mode

Generated files, runtime data, local secrets, virtual environments, package-manager caches, presentations, and scratch documents are intentionally ignored.
