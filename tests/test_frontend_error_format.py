from __future__ import annotations

import json
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND_DIR = ROOT / "frontend"
APP_HTML = ROOT / "frontend" / "app.html"

FRONTEND_TEXT_SUFFIXES = {".css", ".html", ".js"}
MOJIBAKE_GENERAL_STARTERS = {"\u0412", "\u0413", "\u0420", "\u0421", "\u0422", "\u0432"}
MOJIBAKE_CONTINUATION_CHARS = set(bytes(range(0x80, 0xC0)).decode("cp1251", errors="ignore")) | {chr(i) for i in range(0x80, 0xA0)}
MOJIBAKE_EMOJI_START = "\u0440\u045f"


def _mojibake_offsets(text: str) -> list[int]:
    return [
        index
        for index in range(len(text) - 1)
        if (
            text[index] in MOJIBAKE_GENERAL_STARTERS
            and text[index + 1] in MOJIBAKE_CONTINUATION_CHARS
            or text[index : index + 2] == MOJIBAKE_EMOJI_START
        )
    ]


class FrontendEncodingTests(unittest.TestCase):
    def test_frontend_assets_keep_russian_text_utf8(self):
        offenders = []
        for path in sorted(FRONTEND_DIR.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in FRONTEND_TEXT_SUFFIXES:
                continue
            text = path.read_text(encoding="utf-8")
            for index in _mojibake_offsets(text)[:3]:
                context = text[max(0, index - 24) : index + 48].encode("unicode_escape").decode("ascii")
                offenders.append(f"{path.relative_to(ROOT).as_posix()}:{index}:{context}")

        self.assertEqual([], offenders)
        html = APP_HTML.read_text(encoding="utf-8")
        for expected in ("Применить", "Платформа", "Подключить Telegram", "Экспертный", "Ошибка запроса", "Лайки"):
            self.assertIn(expected, html)


class FrontendErrorFormatTests(unittest.TestCase):
    def _run_formatter(self, body: str) -> str:
        html = APP_HTML.read_text(encoding="utf-8")
        match = re.search(
            r"const formatApiError = raw => \{(?P<body>.*?)\n  \};",
            html,
            flags=re.S,
        )
        parse_match = re.search(
            r"const parseApiError = raw => \{(?P<body>.*?)\n  \};",
            html,
            flags=re.S,
        )
        copy_match = re.search(
            r"const apiErrorCopy = \{(?P<body>.*?)\n  \};",
            html,
            flags=re.S,
        )
        self.assertIsNotNone(match, "formatApiError helper is missing")
        self.assertIsNotNone(parse_match, "parseApiError helper is missing")
        self.assertIsNotNone(copy_match, "apiErrorCopy map is missing")
        script = (
            "const parseApiError = raw => {" + parse_match.group("body") + "\n};\n" + "const apiErrorCopy = {" + copy_match.group("body") + "\n};\n"
            "const formatApiError = raw => {" + match.group("body") + "\n};\n" + f"process.stdout.write(formatApiError({json.dumps(body)}));"
        )
        result = subprocess.run(  # noqa: S603
            ["node", "-e", script],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        return result.stdout

    def test_structured_fastapi_error_does_not_render_object_object(self):
        formatted = self._run_formatter(
            json.dumps(
                {
                    "detail": {
                        "message": "n8n webhook returned an error",
                        "status_code": 404,
                        "body": {"message": "webhook is not registered"},
                    }
                }
            )
        )

        self.assertNotIn("[object Object]", formatted)
        self.assertIn("n8n webhook returned an error", formatted)
        self.assertIn("404", formatted)
        self.assertIn("webhook is not registered", formatted)


class FrontendN8nArtifactTests(unittest.TestCase):
    def _run_artifact_helper(self, job: dict) -> dict:
        html = APP_HTML.read_text(encoding="utf-8")
        match = re.search(
            r"const n8nDisplayArtifacts = job => \{(?P<body>.*?)\n  \};",
            html,
            flags=re.S,
        )
        self.assertIsNotNone(match, "n8nDisplayArtifacts helper is missing")
        script = "const n8nDisplayArtifacts = job => {" + match.group("body") + "\n};\n" + f"process.stdout.write(JSON.stringify(n8nDisplayArtifacts({json.dumps(job)})));"
        result = subprocess.run(  # noqa: S603
            ["node", "-e", script],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        return json.loads(result.stdout)

    def test_n8n_artifact_helper_reads_normalized_job_fields(self):
        artifacts = self._run_artifact_helper(
            {
                "video": {"url": "/api/v1/n8n/files/video/sample.mp4"},
                "contentPlanRows": [
                    {
                        "title": "Launch post",
                        "postText": "Body",
                        "imageUrl": "/api/v1/n8n/files/image/post.svg",
                    }
                ],
                "rssItems": [{"title": "RSS item", "source": "Feed"}],
                "createdPosts": [
                    {
                        "postId": "post-1",
                        "status": "waiting_review",
                        "imageUrl": "/api/v1/n8n/files/image/post.svg",
                    }
                ],
                "warnings": ["HF free quota unavailable; local fallback used"],
                "events": [{"stage": "raw"}],
            }
        )

        self.assertEqual(artifacts["video"]["url"], "/api/v1/n8n/files/video/sample.mp4")
        self.assertEqual(artifacts["contentPlanRows"][0]["title"], "Launch post")
        self.assertEqual(
            artifacts["contentPlanRows"][0]["imageUrl"],
            "/api/v1/n8n/files/image/post.svg",
        )
        self.assertEqual(artifacts["rssItems"][0]["source"], "Feed")
        self.assertEqual(artifacts["createdPosts"][0]["postId"], "post-1")
        self.assertEqual(
            artifacts["createdPosts"][0]["imageUrl"],
            "/api/v1/n8n/files/image/post.svg",
        )
        self.assertIn("local fallback", artifacts["warnings"][0])

    def test_n8n_artifact_helper_reads_video_from_callback_result(self):
        artifacts = self._run_artifact_helper(
            {
                "status": "completed",
                "result": {
                    "videoUrl": "/api/v1/n8n/files/video/callback.mp4",
                    "filename": "callback.mp4",
                    "aiProvider": "free-local",
                    "model": "ffmpeg-title-card",
                    "warnings": ["Generated by fallback"],
                },
            }
        )

        self.assertEqual(artifacts["video"]["url"], "/api/v1/n8n/files/video/callback.mp4")
        self.assertEqual(artifacts["video"]["filename"], "callback.mp4")
        self.assertEqual(artifacts["video"]["provider"], "free-local")
        self.assertIn("Generated by fallback", artifacts["warnings"])

    def test_n8n_content_plan_table_exposes_editorial_fields(self):
        html = APP_HTML.read_text(encoding="utf-8")

        for expected in ("Когда", "Формат", "CTA", "Хештеги", "row.hook", "row.hashtags"):
            self.assertIn(expected, html)

    def test_n8n_content_plan_table_exposes_generated_images(self):
        html = APP_HTML.read_text(encoding="utf-8")

        self.assertIn("row.imageUrl", html)
        self.assertIn("post.imageUrl", html)
        self.assertIn("Сгенерировать картинки к постам", html)
        self.assertIn("n8nForms.blog_factory.imageStyle", html)
        self.assertIn("imageStyle: form.imageStyle", html)
        self.assertIn("Фотореализм", html)


class FrontendAdminCockpitTests(unittest.TestCase):
    def test_owner_admin_exposes_latency_and_error_drilldowns(self):
        html = APP_HTML.read_text(encoding="utf-8")

        for expected in (
            "API latency",
            "Usage trend",
            "Recent errors",
            "adminLatency",
            "adminUsageByDay",
            "adminRecentErrors",
            "p95_ms",
            "error_rate",
            "duration_ms",
            "feature_usage_detail",
        ):
            self.assertIn(expected, html)

    def test_owner_admin_exposes_ai_provider_key_controls(self):
        html = APP_HTML.read_text(encoding="utf-8")

        for expected in (
            "AI provider keys",
            "/admin/ai-tokens",
            "adminAiTokens",
            "adminAiTokenStatus",
            "saveAdminAiTokens",
            "clearAdminAiToken",
            "Hugging Face image key",
            "OpenRouter API key",
            "Applies to every user immediately.",
        ):
            self.assertIn(expected, html)

    def test_autopilot_exposes_blog_factory_result_table(self):
        html = APP_HTML.read_text(encoding="utf-8")

        for expected in (
            "n8nBlogFactoryJob",
            "n8nBlogFactoryRows",
            "autopilot content-plan result",
            "Результат фабрики контента",
            "Платформа",
            "Время",
            "Текст",
            "Картинка",
            "row.post_text",
            "row.image_url",
        ):
            self.assertIn(expected, html)

    def test_owner_admin_exposes_error_journal_and_ai_settings(self):
        html = APP_HTML.read_text(encoding="utf-8")

        for expected in (
            "Error journal",
            "AI request stats",
            "AI default settings",
            "adminErrorJournal",
            "adminAiStats",
            "adminAiDefaults",
            "/admin/errors",
            "/admin/ai-stats",
            "/admin/ai-settings",
            "saveAdminAiSettings",
            "loadAdminErrors",
        ):
            self.assertIn(expected, html)

    def test_frontend_uses_central_api_fetch_for_app_requests(self):
        html = APP_HTML.read_text(encoding="utf-8")

        self.assertIn("const apiFetch", html)
        self.assertIn("notifyApiError", html)
        self.assertNotIn("fetch(BASE + '/media/upload'", html)
        self.assertNotIn("fetch(BASE + '/ai-studio/video-from-clip'", html)
        self.assertNotIn("fetch(`/api/v1/canva", html)


class FrontendN8nWorkflowDefaultsTests(unittest.TestCase):
    def test_frontend_fallback_workflows_use_production_urls(self):
        html = APP_HTML.read_text(encoding="utf-8")
        fallback_match = re.search(
            r"const n8nFallbackWorkflows = \[(?P<body>.*?)\n  \];",
            html,
            flags=re.S,
        )
        self.assertIsNotNone(fallback_match, "n8n fallback workflow list is missing")
        fallback_body = fallback_match.group("body")

        self.assertIn("/webhook/hf-saas-video-job", fallback_body)
        self.assertIn("/webhook/hf-saas-newsroom-job", fallback_body)
        self.assertIn("/webhook/social-nest/content-plan", fallback_body)
        self.assertNotIn("/webhook-test/", fallback_body)

    def test_ai_studio_n8n_video_displays_result_player(self):
        html = APP_HTML.read_text(encoding="utf-8")

        for expected in (
            "n8nStudioVideoResult",
            "n8nStudioVideoWarnings",
            "n8nStudioVideoStatus",
            '<video v-if="n8nStudioVideoResult?.url"',
            ':src="n8nStudioVideoResult.url"',
            "pollN8nJob(r.job?.jobId)",
        ):
            self.assertIn(expected, html)


class FrontendAiSettingsTests(unittest.TestCase):
    def test_frontend_exposes_ai_setting_guides_and_custom_wishes(self):
        html = APP_HTML.read_text(encoding="utf-8")

        for expected in (
            "aiSettingPresets",
            "aiPresetGuide",
            "customWishes",
            "setting_instructions",
            "settingInstructions",
            "/ai/settings-presets",
        ):
            self.assertIn(expected, html)


class FrontendWorkingControlsTests(unittest.TestCase):
    def test_history_import_and_media_upload_controls_are_wired(self):
        html = APP_HTML.read_text(encoding="utf-8")

        for expected in (
            "importHistoricalPosts",
            "/posts/import-history",
            "historyImport",
            "required_connections",
            "uploadPostMedia",
            "/media/upload",
            "newPost.media",
            'type="file"',
            "serviceSetupMessage",
            "openTwitterAuth",
            "openFacebookAuth",
        ):
            self.assertIn(expected, html)

        self.assertNotIn("В полной версии — загрузка фото/видео", html)

    def test_sidebar_uses_compact_owner_navigation_groups(self):
        html = APP_HTML.read_text(encoding="utf-8")

        self.assertIn("compactNavPageIds", html)
        self.assertIn("{ title:'Start'", html)
        self.assertIn("{ title:'AI'", html)
        self.assertIn("{ title:'Growth'", html)
        self.assertIn("{ title:'Manage'", html)
        self.assertNotIn("{ title:'Assets'", html)

    def test_media_tools_expose_generated_outputs(self):
        html = APP_HTML.read_text(encoding="utf-8")

        for expected in (
            "photoEdit.lastEditedUrl",
            "photoEdit.imageUrl = r.edited_url",
            "wmApply.resultUrl",
            "wmApply.image_url = r.watermarked_url",
            "generatedReportFiles",
            "downloadGeneratedReport",
            "r.report?.file_url",
            "application/pdf",
        ):
            self.assertIn(expected, html)

    def test_settings_export_buttons_download_real_files(self):
        html = APP_HTML.read_text(encoding="utf-8")

        for expected in (
            '@click="exportDataJson"',
            '@click="exportPostsCsv"',
            "downloadBlob",
            "social-nest-export.json",
            "social-nest-posts.csv",
            "text/csv;charset=utf-8",
        ):
            self.assertIn(expected, html)


if __name__ == "__main__":
    unittest.main()
