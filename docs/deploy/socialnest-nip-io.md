# Deploy Social Nest to socialnest.84.22.151.30.nip.io

This runbook deploys the FastAPI app behind Caddy on port 80 and connects it to
production n8n webhooks.

## 1. Rotate Secrets

Rotate any root password, API token, or screenshot-exposed secret before release.
Use fresh values for `SITE_API_TOKEN`, `N8N_WEBHOOK_SECRET`, `HF_API_TOKEN`, and
provider keys.

## 2. Server Files

Copy the repository to the server and create `.env` from `.env.example`.
Production minimum:

```env
DEBUG=false
AI_MOCK=false
CANVA_MOCK=false
OWNER_EMAIL=owner@example.com
SITE_API_TOKEN=<fresh-site-token>
N8N_WEBHOOK_SECRET=<fresh-n8n-secret>
N8N_VIDEO_WEBHOOK_URL=https://curious-gray-n8n.duckdns.org:8443/webhook/hf-saas-video-job
N8N_NEWSROOM_WEBHOOK_URL=https://curious-gray-n8n.duckdns.org:8443/webhook/hf-saas-newsroom-job
N8N_BLOG_FACTORY_WEBHOOK_URL=https://curious-gray-n8n.duckdns.org:8443/webhook/social-nest/content-plan
N8N_SOCIAL_PUBLISH_WEBHOOK_URL=https://curious-gray-n8n.duckdns.org:8443/webhook/hf-saas-social-publish-job
```

If the app is served only over plain HTTP, set `COOKIE_SECURE=false` so login
cookies are accepted by the browser. Prefer HTTPS and leave this unset for the
final public release.

Start:

```bash
docker compose -f docker-compose.prod.yml up -d --build
curl -f http://socialnest.84.22.151.30.nip.io/health
```

## 3. n8n Import

Import these workflows into n8n and keep them inactive for the first test pass:

- `docs/n8n/hf-saas-video-job.json`
- `docs/n8n/hf-saas-newsroom-job.json`
- `docs/n8n/hf-saas-blog-factory-job.json`

Set n8n environment variables:

```env
SITE_API_TOKEN=<same-fresh-site-token>
N8N_WEBHOOK_SECRET=<same-fresh-n8n-secret>
N8N_BLOCK_ENV_ACCESS_IN_NODE=false
RUNWAY_API_KEY=<optional-premium-video-key>
STABILITY_API_KEY=<optional-premium-image-key>
```

Test with `/webhook-test/...` while the workflow is listening. After validation,
activate each workflow and use the `/webhook/...` production URLs in Social Nest.

## 4. Release QA

- Open `http://socialnest.84.22.151.30.nip.io/app`.
- Register or login as `OWNER_EMAIL`.
- Open Owner admin and confirm release score is 100 when production webhook URLs
  are configured.
- Launch video, newsroom, and blog factory jobs from Social Nest.
- Confirm `/api/v1/n8n/jobs` shows callbacks and artifacts.
