"""Tests for importable release-grade n8n workflow templates."""

from __future__ import annotations

import json
from pathlib import Path

WORKFLOW_DIR = Path("docs/n8n")


def _load_workflow(filename: str) -> dict:
    return json.loads((WORKFLOW_DIR / filename).read_text(encoding="utf-8"))


def test_release_workflow_exports_exist_and_are_inactive() -> None:
    expected = {
        "hf-saas-video-job.json": "hf-saas-video-job",
        "hf-saas-newsroom-job.json": "hf-saas-newsroom-job",
        "hf-saas-blog-factory-job.json": "hf-saas-blog-factory-job",
    }

    for filename, webhook_path in expected.items():
        workflow = _load_workflow(filename)
        nodes = workflow["nodes"]
        webhook_nodes = [node for node in nodes if node["type"] == "n8n-nodes-base.webhook"]

        assert workflow["active"] is False
        assert webhook_nodes
        assert webhook_nodes[0]["parameters"]["path"] == webhook_path
        assert any(node["type"] == "n8n-nodes-base.respondToWebhook" for node in nodes)
        assert "YOUR_" not in json.dumps(workflow)


def test_video_workflow_is_hybrid_and_uses_safe_backend_fallback() -> None:
    workflow = _load_workflow("hf-saas-video-job.json")
    node_names = {node["name"] for node in workflow["nodes"]}
    workflow_text = json.dumps(workflow)

    assert {
        "Validate Secret",
        "Validate Approved Script",
        "Route Hybrid Video Mode",
        "Submit Premium Runway Job",
        "Free Video Fallback",
        "Callback Success",
    }.issubset(node_names)
    assert "internalEndpoints.freeVideo" in workflow_text
    assert "$env.RUNWAY_API_KEY" in workflow_text
    assert "$env.STABILITY_API_KEY" in workflow_text


def test_newsroom_and_blog_workflows_create_review_ready_outputs() -> None:
    newsroom = _load_workflow("hf-saas-newsroom-job.json")
    blog = _load_workflow("hf-saas-blog-factory-job.json")
    newsroom_names = {node["name"] for node in newsroom["nodes"]}
    blog_names = {node["name"] for node in blog["nodes"]}

    assert {
        "Normalize Sources",
        "Score And Dedupe Items",
        "Create News Drafts",
        "Callback Newsroom Result",
    }.issubset(newsroom_names)
    assert {
        "Normalize Content Plan Request",
        "Generate Content Plan",
        "Generate Illustrations",
        "Create Approval Tasks",
        "Callback Blog Factory Result",
    }.issubset(blog_names)


def test_long_running_workflows_return_accepted_before_heavy_work() -> None:
    expected_edges = {
        "hf-saas-video-job.json": ("Validate Approved Script", "Return Accepted", "Route Hybrid Video Mode"),
        "hf-saas-newsroom-job.json": ("Validate Secret", "Return Accepted", "Collect News Sources"),
        "hf-saas-blog-factory-job.json": ("Validate Secret", "Return Accepted", "Generate Content Plan"),
    }

    for filename, (source, accepted, next_node) in expected_edges.items():
        workflow = _load_workflow(filename)
        nodes = {node["name"]: node for node in workflow["nodes"]}
        connections = workflow["connections"]

        assert nodes[accepted]["type"] == "n8n-nodes-base.respondToWebhook"
        assert nodes[accepted]["parameters"]["options"]["responseCode"] == 202
        assert accepted in {edge["node"] for edge in connections[source]["main"][0]}
        assert next_node in {edge["node"] for edge in connections[accepted]["main"][0]}
