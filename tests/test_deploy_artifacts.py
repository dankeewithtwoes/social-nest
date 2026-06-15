"""Deployment artifact checks for the Social Nest production host."""

from __future__ import annotations

from pathlib import Path


def test_production_compose_and_caddy_target_nip_domain() -> None:
    compose = Path("docker-compose.prod.yml").read_text(encoding="utf-8")
    caddyfile = Path("deploy/Caddyfile").read_text(encoding="utf-8")

    assert "socialnest.84.22.151.30.nip.io" in compose
    assert "socialnest.84.22.151.30.nip.io" in caddyfile
    assert "reverse_proxy app:8000" in caddyfile
    assert '"80:80"' in compose
    assert "DEBUG=false" in compose


def test_deploy_runbook_mentions_n8n_import_and_secret_rotation() -> None:
    runbook = Path("docs/deploy/socialnest-nip-io.md").read_text(encoding="utf-8")

    assert "docs/n8n/hf-saas-video-job.json" in runbook
    assert "docs/n8n/hf-saas-newsroom-job.json" in runbook
    assert "docs/n8n/hf-saas-blog-factory-job.json" in runbook
    assert "N8N_WEBHOOK_SECRET" in runbook
    assert "Rotate" in runbook
