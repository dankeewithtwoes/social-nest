import asyncio
import base64
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.api import n8n
from app.config import AppSettings
from app.store.store import store


class N8nApiTests(unittest.TestCase):
    def test_production_webhook_urls_are_registered_by_default(self):
        expected = {
            "social_publish": "https://curious-gray-n8n.duckdns.org:8443/webhook/hf-saas-social-publish-job",
            "newsroom": "https://curious-gray-n8n.duckdns.org:8443/webhook/hf-saas-newsroom-job",
            "blog_factory": "https://curious-gray-n8n.duckdns.org:8443/webhook/social-nest/content-plan",
            "video": "https://curious-gray-n8n.duckdns.org:8443/webhook/hf-saas-video-job",
        }

        fields = AppSettings.model_fields
        actual = {
            "social_publish": fields["n8n_social_publish_webhook_url"].default,
            "newsroom": fields["n8n_newsroom_webhook_url"].default,
            "blog_factory": fields["n8n_blog_factory_webhook_url"].default,
            "video": fields["n8n_video_webhook_url"].default,
        }

        self.assertEqual(actual, expected)

    def test_social_publish_workflow_is_registered_for_production(self):
        workflow = n8n._public_workflow("social_publish")

        self.assertEqual(workflow["id"], "social_publish")
        self.assertEqual(workflow["type"], "social_publish")
        self.assertTrue(workflow["releaseReady"])
        self.assertEqual(workflow["releaseWarnings"], [])

        payload = n8n.build_launch_payload(
            workflow_id="social_publish",
            user_id="user-1",
            project_id="project-1",
            site_base_url="https://social.example",
            callback_url="https://social.example/api/v1/n8n/callback",
            payload={"postId": "post-1", "platforms": ["telegram"], "mode": "manual"},
            n8n_secret="secret-token",
            site_api_token="site-token",
        )

        self.assertTrue(payload["jobId"].startswith("social_publish_"))
        self.assertEqual(payload["payload"]["postId"], "post-1")
        self.assertEqual(payload["modelHints"]["publisher"], "n8n-social-publisher")

    def test_internal_artifact_upload_persists_safe_public_file(self):
        async def run_test():
            tmpdir = Path(tempfile.mkdtemp())
            original_image_dir = n8n.N8N_IMAGE_DIR
            original_video_dir = n8n.N8N_VIDEO_DIR
            original_site_token = n8n.SITE_API_TOKEN
            original_n8n_secret = n8n.N8N_WEBHOOK_SECRET
            try:
                n8n.N8N_IMAGE_DIR = tmpdir / "images"
                n8n.N8N_VIDEO_DIR = tmpdir / "video"
                n8n.N8N_IMAGE_DIR.mkdir(parents=True)
                n8n.N8N_VIDEO_DIR.mkdir(parents=True)
                n8n.SITE_API_TOKEN = "site-token"
                n8n.N8N_WEBHOOK_SECRET = "n8n-secret"
                request = SimpleNamespace(headers={"x-n8n-secret": "n8n-secret"})
                request.json = AsyncMock(
                    return_value={
                        "jobId": "job-1",
                        "kind": "image",
                        "filename": "../frame.png",
                        "contentBase64": base64.b64encode(b"fake-png").decode(),
                        "contentType": "image/png",
                    }
                )

                result = await n8n.internal_n8n_artifact_upload(request)
            finally:
                n8n.N8N_IMAGE_DIR = original_image_dir
                n8n.N8N_VIDEO_DIR = original_video_dir
                n8n.SITE_API_TOKEN = original_site_token
                n8n.N8N_WEBHOOK_SECRET = original_n8n_secret

            self.assertTrue(result["ok"])
            self.assertEqual(result["artifact"]["kind"], "image")
            self.assertTrue(result["artifact"]["url"].startswith("/api/v1/n8n/files/image/"))
            self.assertNotIn("..", result["artifact"]["filename"])
            self.assertTrue((tmpdir / "images" / result["artifact"]["filename"]).exists())

        asyncio.run(run_test())

    def test_build_launch_payload_matches_n8n_contract(self):
        payload = n8n.build_launch_payload(
            workflow_id="blog_factory",
            user_id="user-1",
            project_id="project-1",
            site_base_url="https://social.example",
            callback_url="https://social.example/api/v1/n8n/callback",
            payload={"topic": "AI news", "days": 3, "generateImages": True, "imageStyle": "photoreal"},
            n8n_secret="secret-token",
            site_api_token="site-token",
        )

        self.assertEqual(payload["userId"], "user-1")
        self.assertEqual(payload["projectId"], "project-1")
        self.assertEqual(payload["callbackUrl"], "https://social.example/api/v1/n8n/callback")
        self.assertEqual(payload["siteBaseUrl"], "https://social.example")
        self.assertEqual(payload["payload"]["topic"], "AI news")
        self.assertEqual(payload["payload"]["days"], 3)
        self.assertTrue(payload["payload"]["generateImages"])
        self.assertEqual(payload["payload"]["imageStyle"], "photoreal")
        self.assertEqual(payload["n8nSecret"], "secret-token")
        self.assertEqual(payload["siteApiToken"], "site-token")
        self.assertTrue(payload["jobId"].startswith("blog_factory_"))
        self.assertEqual(payload["idempotencyKey"], payload["jobId"])
        self.assertEqual(payload["internalEndpoints"]["contentFactory"], "https://social.example/api/internal/content/factory/generate")
        self.assertEqual(payload["internalEndpoints"]["videoScriptPreview"], "https://social.example/api/internal/video/script-preview")
        self.assertTrue(payload["errorHandling"]["enabled"])
        self.assertEqual(payload["modelHints"]["image"], "local-svg-card")

    def test_build_launch_payload_marks_strict_free_mode_without_hf_token(self):
        payload = n8n.build_launch_payload(
            workflow_id="video",
            user_id="user-1",
            project_id="project-1",
            site_base_url="https://social.example",
            callback_url="https://social.example/api/v1/n8n/callback",
            payload={"topic": "Video"},
            n8n_secret="secret-token",
            site_api_token="site-token",
            hf_free_only=True,
            model_hints={"text": "Qwen/Qwen2.5-72B-Instruct", "video": "ffmpeg-title-card"},
        )

        self.assertTrue(payload["freeOnly"])
        self.assertEqual(payload["aiProvider"], "openrouter-free")
        self.assertEqual(payload["modelHints"]["text"], n8n.HF_TEXT_MODEL)
        self.assertEqual(payload["modelHints"]["video"], "ffmpeg-title-card")
        self.assertEqual(payload["schemaVersion"], "openrouter-script-to-video-v1")
        self.assertTrue(payload["approval"]["requiredBeforeRun"])
        self.assertFalse(payload["approval"]["approved"])
        self.assertNotIn("hfApiToken", payload)
        self.assertNotIn("hf_api_token", payload)

    def test_unsafe_text_model_is_forced_to_free_openrouter_model(self):
        self.assertEqual(n8n._safe_hf_generation_model("Qwen/Qwen2.5-72B-Instruct"), n8n.HF_TEXT_MODEL)
        self.assertEqual(n8n._safe_hf_chat_model("Qwen/Qwen2.5-72B-Instruct"), n8n.HF_CHAT_MODEL)

    def test_build_launch_payload_omits_empty_secret_fields(self):
        payload = n8n.build_launch_payload(
            workflow_id="video",
            user_id="user-1",
            project_id="project-1",
            site_base_url="https://social.example",
            callback_url="https://social.example/api/v1/n8n/callback",
            payload={"topic": "Video"},
            n8n_secret="",
            site_api_token=None,
        )

        self.assertNotIn("n8nSecret", payload)
        self.assertNotIn("siteApiToken", payload)

    def test_public_workflow_marks_test_webhooks_as_not_release_ready(self):
        original_url = n8n.N8N_WORKFLOWS["video"]["url"]
        try:
            n8n.N8N_WORKFLOWS["video"]["url"] = "https://example.test/webhook-test/video"
            workflow = n8n._public_workflow("video")
        finally:
            n8n.N8N_WORKFLOWS["video"]["url"] = original_url

        self.assertFalse(workflow["releaseReady"])
        self.assertIn("test webhook", workflow["releaseWarnings"][0].lower())

    def test_debug_payload_redacts_tokens_and_secrets(self):
        debug_payload = n8n._redact_n8n_debug_value(
            {
                "launchPayload": {
                    "n8nSecret": "secret-token",
                    "siteApiToken": "site-token",
                    "idempotencyKey": "job-1",
                },
                "headers": {
                    "Authorization": "Bearer abc123",
                    "Content-Type": "application/json",
                },
            }
        )

        self.assertEqual(debug_payload["launchPayload"]["n8nSecret"], "[redacted]")
        self.assertEqual(debug_payload["launchPayload"]["siteApiToken"], "[redacted]")
        self.assertEqual(debug_payload["launchPayload"]["idempotencyKey"], "job-1")
        self.assertEqual(debug_payload["headers"]["Authorization"], "[redacted]")
        self.assertEqual(debug_payload["headers"]["Content-Type"], "application/json")

    def test_normalize_job_for_display_extracts_artifacts(self):
        job = {
            "jobId": "blog_factory_123",
            "status": "waiting_review",
            "events": [
                {
                    "stage": "free_video_generated",
                    "result": {
                        "videoUrl": "/api/v1/n8n/files/video/sample.mp4",
                        "filename": "sample.mp4",
                        "model": "ffmpeg-title-card",
                        "aiProvider": "free-local",
                        "sizeBytes": 1234,
                    },
                },
                {
                    "contentPlan": {
                        "plan": [
                            {
                                "day": 1,
                                "date": "2026-05-20",
                                "title": "Launch post",
                                "platform": "telegram",
                                "post_text": "Post body",
                                "image_prompt": "A clean launch image",
                                "imageUrl": "/api/v1/n8n/files/image/post.svg",
                                "status": "waiting_review",
                            }
                        ]
                    }
                },
                {
                    "stage": "news_collected",
                    "result": {
                        "items": [
                            {
                                "title": "RSS item",
                                "source": "Example Feed",
                                "url": "https://example.com/rss-item",
                                "summary": "Short summary",
                                "published_at": "2026-05-19T10:00:00",
                            }
                        ]
                    },
                },
                {"warnings": ["HF free quota unavailable; local fallback used"]},
            ],
        }

        normalized = n8n.normalize_n8n_job_for_display(job)

        self.assertEqual(normalized["video"]["url"], "/api/v1/n8n/files/video/sample.mp4")
        self.assertEqual(normalized["video"]["model"], "ffmpeg-title-card")
        self.assertEqual(normalized["contentPlanRows"][0]["title"], "Launch post")
        self.assertEqual(normalized["contentPlanRows"][0]["postText"], "Post body")
        self.assertEqual(normalized["contentPlanRows"][0]["imageUrl"], "/api/v1/n8n/files/image/post.svg")
        self.assertEqual(normalized["rssItems"][0]["title"], "RSS item")
        self.assertEqual(normalized["rssItems"][0]["source"], "Example Feed")
        self.assertIn("HF free quota unavailable", normalized["warnings"][0])

    def test_normalize_job_limits_content_rows_to_requested_days(self):
        job = {
            "jobId": "blog_factory_123",
            "events": [
                {
                    "launchPayload": {
                        "payload": {"topic": "AI news", "days": 2},
                    }
                },
                {
                    "contentPlan": {
                        "plan": [
                            {"day": 1, "title": "Day 1", "post_text": "Text 1"},
                            {"day": 2, "title": "Day 2", "post_text": "Text 2"},
                            {"day": 3, "title": "Day 3", "post_text": "Text 3"},
                            {"day": 4, "title": "Day 4", "post_text": "Text 4"},
                        ]
                    }
                },
            ],
        }

        normalized = n8n.normalize_n8n_job_for_display(job)

        self.assertEqual(len(normalized["contentPlanRows"]), 2)
        self.assertEqual([row["day"] for row in normalized["contentPlanRows"]], [1, 2])

    def test_strict_free_only_hides_old_hf_402_warning_noise(self):
        original_free_only = n8n.HF_FREE_ONLY
        try:
            n8n.HF_FREE_ONLY = True
            normalized = n8n.normalize_n8n_job_for_display(
                {
                    "jobId": "blog_factory_402",
                    "events": [
                        {
                            "warnings": [
                                "Hugging Face free/serverless returned HTTP 402; local fallback used."
                            ]
                        },
                        {"statusCode": 402},
                    ],
                }
            )
        finally:
            n8n.HF_FREE_ONLY = original_free_only

        self.assertEqual(normalized["warnings"], [])

    def test_hf_free_status_warning_prefers_local_fallback_for_paid_or_busy_states(self):
        self.assertIn("local fallback", n8n._hf_free_status_warning(402))
        self.assertIn("local fallback", n8n._hf_free_status_warning(429))
        self.assertIn("local fallback", n8n._hf_free_status_warning(503))
        self.assertEqual(n8n._hf_free_status_warning(200), "")

    def test_strict_free_only_skips_openrouter_calls_and_uses_quiet_fallback(self):
        async def run_test():
            original_free_only = n8n.HF_FREE_ONLY
            original_token = store.ai_tokens.get("openrouter_api_key")
            try:
                n8n.HF_FREE_ONLY = True
                store.ai_tokens["openrouter_api_key"] = "sk-or-test"
                text, warnings, provider = await n8n._call_hf_free_text("Write about AI")
                data, chat_warnings, chat_provider = await n8n._call_hf_chat_json("{}", model=n8n.HF_CHAT_MODEL)
                image, image_warnings = await n8n._try_generate_hf_content_image("AI image", job_id="job", index=1)
            finally:
                n8n.HF_FREE_ONLY = original_free_only
                store.ai_tokens["openrouter_api_key"] = original_token

            self.assertIn("Write about AI", text)
            self.assertEqual(warnings, [])
            self.assertEqual(provider, "free-local")
            self.assertIsNone(data)
            self.assertEqual(chat_warnings, [])
            self.assertEqual(chat_provider, "free-local")
            self.assertIsNone(image)
            self.assertEqual(image_warnings, [])

        asyncio.run(run_test())

    def test_strict_free_only_content_plan_has_no_openrouter_warning(self):
        async def run_test():
            original_free_only = n8n.HF_FREE_ONLY
            original_token = store.ai_tokens.get("openrouter_api_key")
            try:
                n8n.HF_FREE_ONLY = True
                store.ai_tokens["openrouter_api_key"] = "sk-or-test"
                plan, warnings, provider = await n8n._build_hf_first_content_plan(
                    {"topic": "AI для салона красоты", "days": 2}
                )
            finally:
                n8n.HF_FREE_ONLY = original_free_only
                store.ai_tokens["openrouter_api_key"] = original_token

            self.assertEqual(len(plan["plan"]), 2)
            self.assertEqual(warnings, [])
            self.assertEqual(provider, "free-local")

        asyncio.run(run_test())

    def test_free_video_text_uses_payload_and_script(self):
        text = n8n._build_free_video_text(
            {
                "payload": {"topic": "банан показывает 67"},
                "script": {
                    "summary": "клубника танцует",
                    "scenes": [{"subtitle": "сцена один"}, {"visual": "сцена два"}],
                },
            }
        )

        self.assertIn("банан", text)
        self.assertIn("клубника", text)
        self.assertLessEqual(len(text), 430)

    def test_video_launch_requires_approved_script(self):
        error = n8n._video_launch_validation_error(
            {
                "topic": "Demo video",
                "script": {"scenes": [{"title": "Scene"}]},
                "scriptApproved": False,
            }
        )

        self.assertIsNotNone(error)
        assert error is not None
        self.assertEqual(error["code"], "video_script_not_approved")

        ok = n8n._video_launch_validation_error(
            {
                "topic": "Demo video",
                "scriptApproved": True,
                "script": {"scenes": [{"title": "Scene"}]},
            }
        )
        self.assertIsNone(ok)

    def test_hf_video_script_preview_preserves_style_tone_references(self):
        async def run_test():
            hf_result = {
                "title": "AI launch",
                "summary": "A crisp launch story",
                "style": "documentary",
                "tone": "спокойный образовательный",
                "scenes": [
                    {
                        "title": "Open",
                        "scriptSegment": "AI для салона красоты помогает администратору.",
                        "visualDescription": "Reception desk with AI dashboard",
                        "runwayPrompt": "slow push in, beauty salon, AI dashboard",
                        "stabilityPrompt": "photorealistic beauty salon AI dashboard",
                        "duration": 5,
                    }
                ],
            }
            with patch("app.api.n8n._call_hf_chat_json", new=AsyncMock(return_value=(hf_result, [], "openrouter-free"))):
                script, warnings, provider = await n8n._build_hf_video_script_preview(
                    {
                        "topic": "AI для салона красоты",
                        "style": "documentary",
                        "tone": "спокойный образовательный",
                        "referenceText": "Салон премиум-класса, без шаблонных кадров",
                        "referenceUrls": ["https://example.com/ref"],
                        "imagePrompt": "premium salon dashboard reference frame",
                    }
                )

            self.assertEqual(provider, "openrouter-free")
            self.assertEqual(warnings, [])
            self.assertEqual(script["schemaVersion"], "openrouter-script-to-video-v1")
            self.assertEqual(script["style"], "documentary")
            self.assertEqual(script["tone"], "спокойный образовательный")
            self.assertEqual(script["references"]["urls"], ["https://example.com/ref"])
            self.assertIn("beauty salon", script["scenes"][0]["videoPrompt"])
            self.assertIn("photorealistic", script["scenes"][0]["imagePrompt"])

        asyncio.run(run_test())

    def test_local_content_plan_rows_are_generated_for_blog_factory_payload(self):
        plan = n8n._build_local_content_plan(
            {
                "topic": "AI for small business",
                "days": 3,
                "startDate": "2026-05-20",
                "rubric": "Blog",
                "postStyle": "личная история",
                "tone": "дружелюбный",
                "generateImages": True,
            }
        )

        rows = plan["plan"]
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["date"], "2026-05-20")
        self.assertEqual(rows[0]["rubric"], "Blog")
        self.assertEqual(rows[0]["postStyle"], "личная история")
        self.assertEqual(rows[0]["tone"], "дружелюбный")
        self.assertIn("AI for small business", rows[0]["post_text"])
        self.assertIn("hook", rows[0])
        self.assertIn("cta", rows[0])
        self.assertIn("hashtags", rows[0])
        self.assertGreater(len(rows[0]["post_text"]), 220)
        self.assertTrue(rows[0]["image_prompt"])

    def test_openrouter_content_plan_replaces_template_with_ready_posts(self):
        async def run_test():
            hf_result = {
                "posts": [
                    {
                        "title": "AI без хаоса",
                        "platform": "telegram",
                        "format": "обычный пост",
                        "hook": "AI полезен, когда у него есть понятная задача.",
                        "post_text": "AI полезен, когда у него есть понятная задача. Возьмите один повторяющийся процесс, опишите вход, результат и критерий качества. После этого проверьте, сколько времени команда экономит за неделю.",
                        "cta": "Напишите, какой процесс вы автоматизируете первым.",
                        "hashtags": ["AI", "автоматизация", "бизнес"],
                        "image_prompt": "photorealistic small business team using AI dashboard",
                    }
                ]
            }
            with patch("app.api.n8n._call_hf_chat_json", new=AsyncMock(return_value=(hf_result, [], "openrouter-free"))):
                plan, warnings, provider = await n8n._build_hf_first_content_plan(
                    {"topic": "AI для малого бизнеса", "days": 1, "imageStyle": "photoreal"}
                )
            row = plan["plan"][0]
            self.assertEqual(provider, "openrouter-free")
            self.assertFalse(warnings)
            self.assertEqual(row["text_provider"], "openrouter-free")
            self.assertEqual(row["title"], "AI без хаоса")
            self.assertIn("Возьмите один повторяющийся процесс", row["post_text"])
            self.assertEqual(row["image_prompt"], "photorealistic small business team using AI dashboard")

        asyncio.run(run_test())

    def test_openrouter_content_plan_does_not_repeat_single_post_for_many_days(self):
        async def run_test():
            hf_result = {
                "posts": [
                    {
                        "title": "Only OpenRouter post",
                        "platform": "telegram",
                        "post_text": "Ready post about AI for dentists",
                        "image_prompt": "dentist using AI planning dashboard",
                    }
                ]
            }
            with patch("app.api.n8n._call_hf_chat_json", new=AsyncMock(return_value=(hf_result, [], "openrouter-free"))):
                plan, warnings, provider = await n8n._build_hf_first_content_plan(
                    {"topic": "AI для стоматологии", "days": 3, "imageStyle": "photoreal"}
                )

            rows = plan["plan"]
            self.assertEqual(provider, "openrouter-free")
            self.assertEqual(len(rows), 3)
            self.assertEqual(rows[0]["title"], "Only OpenRouter post")
            self.assertNotEqual(rows[1]["title"], "Only OpenRouter post")
            self.assertIn("AI для стоматологии", rows[1]["post_text"])
            self.assertIn("OpenRouter returned 1 post", warnings[0])

        asyncio.run(run_test())

    def test_content_plan_rows_get_real_image_urls_with_local_fallback(self):
        async def run_test():
            tmpdir = Path("data") / "n8n_test_images"
            tmpdir.mkdir(parents=True, exist_ok=True)
            original_dir = n8n.N8N_IMAGE_DIR
            original_token = store.ai_tokens.get("openrouter_api_key")
            original_free_only = n8n.HF_FREE_ONLY
            try:
                n8n.N8N_IMAGE_DIR = tmpdir
                store.ai_tokens["openrouter_api_key"] = ""
                n8n.HF_FREE_ONLY = False
                plan = n8n._build_local_content_plan(
                    {
                        "topic": "AI for small business",
                        "days": 1,
                        "startDate": "2026-05-20",
                        "rubric": "Blog",
                        "generateImages": True,
                    }
                )
                plan, warnings = await n8n._attach_content_plan_images(
                    plan,
                    {"topic": "AI for small business"},
                    job_id="blog_factory_test",
                )
            finally:
                n8n.N8N_IMAGE_DIR = original_dir
                store.ai_tokens["openrouter_api_key"] = original_token
                n8n.HF_FREE_ONLY = original_free_only

            row = plan["plan"][0]
            self.assertTrue(row["imageUrl"].startswith("/api/v1/n8n/files/image/"))
            self.assertEqual(row["image_provider"], "free-local")
            self.assertTrue((tmpdir / row["image"]["filename"]).exists())
            self.assertEqual(warnings, ["OPENROUTER_API_KEY is not set; local image fallback used."])

        asyncio.run(run_test())

    def test_openrouter_content_image_does_not_call_legacy_http_provider(self):
        async def run_test():
            original_token = store.ai_tokens.get("openrouter_api_key")
            original_free_only = n8n.HF_FREE_ONLY
            try:
                store.ai_tokens["openrouter_api_key"] = "sk-or-token"
                n8n.HF_FREE_ONLY = False
                with patch("app.api.n8n.get_http_client") as fake_client:
                    image, warnings = await n8n._try_generate_hf_content_image(
                        "image prompt",
                        job_id="job",
                        index=1,
                    )
                    fake_client.assert_not_called()
            finally:
                store.ai_tokens["openrouter_api_key"] = original_token
                n8n.HF_FREE_ONLY = original_free_only

            self.assertIsNone(image)
            self.assertEqual(warnings, ["OpenRouter image binary generation is not available; local image fallback used."])

        asyncio.run(run_test())

    def test_content_plan_rows_create_readable_draft_posts(self):
        plan = {
            "plan": [
                {
                    "day": 1,
                    "date": "2026-05-20",
                    "publish_time": "10:00",
                    "title": "AI для малого бизнеса: быстрый старт",
                    "platform": "telegram",
                    "format": "Короткий пост",
                    "hook": "AI уже экономит время в ежедневных задачах.",
                    "post_text": "Текст поста с нормальной структурой и пользой.",
                    "cta": "Сохраните чеклист и попробуйте один пункт сегодня.",
                    "hashtags": ["AI", "бизнес"],
                    "status": "waiting_review",
                    "imageUrl": "/api/v1/n8n/files/image/post.svg",
                }
            ]
        }
        created = []

        def fake_create_post(**kwargs):
            created.append(kwargs)
            post = SimpleNamespace(
                id="post-1",
                media=[],
                tg_photo_url=None,
                vk_photo_url=None,
                fb_photo_url=None,
                li_image_url=None,
                max_photo_url=None,
            )
            post.model_dump = lambda: {
                "id": "post-1",
                "content": kwargs["content"],
                "platforms": [platform.value for platform in kwargs["platforms"]],
                "review_status": kwargs["review_status"],
                "media": [
                    media.model_dump() if hasattr(media, "model_dump") else media
                    for media in post.media
                ],
            }
            return post

        original = n8n.store.create_post
        original_save = n8n.store.save
        try:
            n8n.store.create_post = fake_create_post
            n8n.store.save = lambda: None
            posts = n8n._create_content_plan_draft_posts(
                plan,
                user_id="user-1",
                project_id="project-1",
            )
        finally:
            n8n.store.create_post = original
            n8n.store.save = original_save

        self.assertEqual(len(posts), 1)
        self.assertIn("AI для малого бизнеса", created[0]["content"])
        self.assertIn("#AI #бизнес", created[0]["content"])
        self.assertEqual(created[0]["review_status"], "waiting_review")
        self.assertEqual(posts[0]["imageUrl"], "/api/v1/n8n/files/image/post.svg")
        self.assertEqual(posts[0]["post"]["media"][0]["url"], "/api/v1/n8n/files/image/post.svg")
        self.assertEqual(posts[0]["postId"], "post-1")

    def test_content_factory_only_returns_text_plan(self):
        class FakeRequest:
            headers = {"x-n8n-secret": "n8n-secret"}

            async def json(self):
                return {
                    "jobId": "blog_factory_test",
                    "userId": "user-1",
                    "projectId": "project-1",
                    "contentPlan": {
                        "plan": [
                            {
                                "day": 1,
                                "title": "Launch post",
                                "post_text": "Ready post body",
                                "image_prompt": "Generate an image",
                            }
                        ]
                    },
                    "payload": {"days": 1, "generateImages": True},
                }

        async def fail_attach(*args, **kwargs):
            raise AssertionError("content factory must not generate images")

        original_site_token = n8n.SITE_API_TOKEN
        original_n8n_secret = n8n.N8N_WEBHOOK_SECRET
        try:
            n8n.SITE_API_TOKEN = "site-token"
            n8n.N8N_WEBHOOK_SECRET = "n8n-secret"
            with patch("app.api.n8n._attach_content_plan_images", new=fail_attach), patch(
                "app.api.n8n._create_content_plan_draft_posts",
                side_effect=AssertionError("content factory must not create posts"),
            ):
                result = asyncio.run(n8n.internal_content_factory_generate(FakeRequest()))
        finally:
            n8n.SITE_API_TOKEN = original_site_token
            n8n.N8N_WEBHOOK_SECRET = original_n8n_secret

        self.assertTrue(result["ok"])
        self.assertEqual(result["stage"], "content_plan_ready")
        self.assertEqual(result["createdPosts"], [])
        self.assertNotIn("imageUrl", result["contentPlanRows"][0])

    def test_blog_factory_launch_does_not_pre_generate_content(self):
        class FakeResponse:
            status_code = 200
            text = '{"status":"accepted"}'

            def json(self):
                return {"status": "accepted"}

        class FakeClient:
            async def post(self, *args, **kwargs):
                return FakeResponse()

        async def fail_plan(*args, **kwargs):
            raise AssertionError("launch must let n8n generate the content plan")

        async def run_test():
            req = n8n.N8NLaunchRequest(
                site_base_url="http://social.example",
                project_id="project-1",
                payload={"topic": "Audi launch", "days": 1, "generateImages": True},
            )
            with patch("app.api.n8n._build_hf_first_content_plan", new=fail_plan):
                with patch("app.api.n8n.get_http_client", return_value=FakeClient()):
                    result = await n8n.launch_n8n_workflow(
                        "blog_factory",
                        req,
                        SimpleNamespace(),
                        user=SimpleNamespace(id="user-1"),
                    )
            self.assertTrue(result["ok"])
            self.assertEqual(result["n8nResponse"]["status"], "accepted")

        asyncio.run(run_test())

    def test_ai_studio_video_result_is_preferred_when_available(self):
        project = SimpleNamespace(
            id="studio-1",
            status="ready",
            video_url="/api/v1/ai-studio/files/video/generated.mp4",
            model_dump=lambda: {
                "id": "studio-1",
                "status": "ready",
                "video_url": "/api/v1/ai-studio/files/video/generated.mp4",
                "scenes": [{"image_url": "/img.png"}],
            },
        )

        async def run_test():
            with patch("app.services.ai_studio_service.create_video_project", new=AsyncMock(return_value=project)):
                result = await n8n._try_generate_studio_video(
                    {
                        "jobId": "video_123",
                        "userId": "user-1",
                        "projectId": "project-1",
                        "payload": {
                            "topic": "Launch video",
                            "videoPrompt": "cinematic SaaS launch",
                            "numFrames": 48,
                            "fps": 8,
                        },
                    }
                )
            self.assertIsNotNone(result)
            assert result is not None
            self.assertEqual(result["videoUrl"], "/api/v1/ai-studio/files/video/generated.mp4")
            self.assertEqual(result["model"], "ai-studio-openrouter-local-slideshow")
            self.assertIn("studioProject", result)

        import asyncio

        asyncio.run(run_test())

    def test_internal_auth_accepts_n8n_secret_header(self):
        original_site_token = n8n.SITE_API_TOKEN
        original_n8n_secret = n8n.N8N_WEBHOOK_SECRET
        try:
            n8n.SITE_API_TOKEN = "site-token"
            n8n.N8N_WEBHOOK_SECRET = "n8n-secret"
            request = SimpleNamespace(headers={"x-n8n-secret": "n8n-secret"})

            self.assertTrue(n8n._internal_auth_is_valid(request))
        finally:
            n8n.SITE_API_TOKEN = original_site_token
            n8n.N8N_WEBHOOK_SECRET = original_n8n_secret


if __name__ == "__main__":
    unittest.main()
