"""AI service with centralized OpenRouter text generation.

All hosted text AI calls use OpenRouter free model candidates. Legacy provider
helper names remain as compatibility wrappers and route through OpenRouter.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import re
from typing import Any

import httpx

from app.config import AI_MOCK
from app.constants.ai_prompts import (
    build_adapt_prompt,
    build_generate_prompt,
    build_hashtags_prompt,
    build_ideas_prompt,
    build_improve_prompt,
)
from app.constants.ai_setting_presets import build_selected_ai_setting_instructions
from app.constants.openrouter_models import (
    OPENROUTER_BEST_FREE_MODEL,
    OPENROUTER_TOP_FREE_MODELS,
    OPENROUTER_VISUAL_FREE_MODEL,
    is_free_openrouter_model,
)
from app.exceptions import AIAPIError
from app.models.ai import (
    AIAdaptRequest,
    AIGenerationRequest,
    AIGenerationResponse,
    AIHashtagsRequest,
    AIIdeasRequest,
    AIIdeasResponse,
    AIImproveRequest,
    ContentIdea,
)
from app.models.ai_settings import AIRequestSettings
from app.models.enums import Platform
from app.services.ai_http import ai_request
from app.services.ai_request_builder import (
    build_chat_payload,
    build_prompt_with_settings,
    sanitize_custom_ai_wishes,
    sanitize_legacy_setting_instructions,
)
from app.services.http_client import get_http_client
from app.store.store import get_store

logger = logging.getLogger(__name__)

# ── HTTP client ────────────────────────────────────────────────


def _get_client() -> httpx.AsyncClient:
    return get_http_client()


# ── Legacy text provider wrappers ──────────────────────────────


async def _call_gemini(
    prompt: str,
    *,
    settings: AIRequestSettings | None = None,
    request_type: str = "posts",
) -> str | None:
    """Compatibility wrapper routed through OpenRouter."""
    logger.info("Legacy Gemini helper routed through OpenRouter request_type=%s", request_type)
    return await _call_openrouter(prompt, settings=settings, request_type=request_type)


# ── OpenRouter API ─────────────────────────────────────────────


async def _call_groq(
    prompt: str,
    *,
    settings: AIRequestSettings | None = None,
    request_type: str = "posts",
) -> str | None:
    """Compatibility wrapper routed through OpenRouter."""
    logger.info("Legacy Groq helper routed through OpenRouter request_type=%s", request_type)
    return await _call_openrouter(prompt, settings=settings, request_type=request_type)


# ── OpenRouter API ────────────────────────────────────────────


def _openrouter_models() -> list[str]:
    """Return ordered project-pinned free OpenRouter model candidates."""
    models = [model for model in OPENROUTER_TOP_FREE_MODELS if is_free_openrouter_model(model)]
    if not models or models[0] != OPENROUTER_BEST_FREE_MODEL:
        logger.error("Configured OpenRouter free models are invalid")
    return models


def _openrouter_model() -> str:
    """Return the preferred free OpenRouter model for compatibility callers."""
    return _openrouter_models()[0]


async def _call_openrouter(
    prompt: str,
    *,
    settings: AIRequestSettings | None = None,
    request_type: str = "posts",
) -> str | None:
    """Call OpenRouter chat completions. Returns raw text or None on failure."""
    api_key = get_store().get_ai_token("openrouter_api_key")
    if not api_key:
        logger.warning("OPENROUTER_API_KEY not set, skipping OpenRouter")
        return None
    for model in _openrouter_models():
        payload: dict[str, Any] | None = None
        try:
            payload = build_chat_payload(
                model=model,
                prompt=prompt,
                request_type=request_type,
                system_prompt=("You are a professional SMM strategist and copywriter. Always answer with strict JSON in Russian."),
                settings=settings,
                max_tokens=4096,
                response_format={"type": "json_object"},
            )
            return await _send_openrouter_payload(api_key, payload)
        except AIAPIError as exc:
            if exc.status_code in {400, 429} and payload and "response_format" in payload:
                retry_payload = dict(payload)
                retry_payload.pop("response_format", None)
                try:
                    logger.info(
                        "OpenRouter model rejected response_format; retrying plain chat model=%s",
                        model,
                    )
                    return await _send_openrouter_payload(api_key, retry_payload)
                except Exception as retry_exc:
                    logger.warning(
                        "OpenRouter plain chat retry failed model=%s type=%s",
                        model,
                        type(retry_exc).__name__,
                    )
            else:
                logger.warning("OpenRouter free model failed model=%s type=%s", model, type(exc).__name__)
        except Exception as exc:
            logger.warning("OpenRouter free model failed model=%s type=%s", model, type(exc).__name__)
    logger.error("OpenRouter API error type=all_free_models_failed")
    return None


async def _send_openrouter_payload(api_key: str, payload: dict[str, Any]) -> str:
    """Send one OpenRouter chat completion payload and return message content."""
    resp = await ai_request(
        provider="openrouter",
        method="POST",
        url="https://openrouter.ai/api/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "HTTP-Referer": "https://socialnest.84.22.151.30.nip.io",
            "X-Title": "Social Nest",
        },
        json_data=payload,
        max_attempts=3,
    )
    data = resp.json()
    return data["choices"][0]["message"]["content"]


async def _call_openrouter_visual_text(
    prompt: str,
    *,
    image_data_url: str | None = None,
    request_type: str = "profile_analysis",
) -> str | None:
    """Call the dedicated free OpenRouter visual model for image/photo tasks."""
    api_key = get_store().get_ai_token("openrouter_api_key")
    if not api_key:
        logger.warning("OPENROUTER_API_KEY not set, skipping OpenRouter visual model")
        return None
    try:
        payload = build_chat_payload(
            model=OPENROUTER_VISUAL_FREE_MODEL,
            prompt=prompt,
            request_type=request_type,
            system_prompt=("You are a careful visual content assistant for social media. Use only user-provided image/prompt information and return concise, useful text."),
            max_tokens=1200,
        )
        if image_data_url:
            payload["messages"][1]["content"] = [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": image_data_url}},
            ]
        resp = await ai_request(
            provider="openrouter",
            method="POST",
            url="https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "HTTP-Referer": "https://socialnest.84.22.151.30.nip.io",
                "X-Title": "Social Nest Visual AI",
            },
            json_data=payload,
            max_attempts=3,
        )
        data = resp.json()
        return data["choices"][0]["message"]["content"]
    except Exception as exc:
        logger.warning("OpenRouter visual model failed type=%s", type(exc).__name__)
        return None


# ── Legacy Qwen wrapper ────────────────────────────────────────


async def _call_qwen(
    prompt: str,
    *,
    settings: AIRequestSettings | None = None,
    request_type: str = "posts",
) -> str | None:
    """Compatibility wrapper routed through OpenRouter."""
    logger.info("Legacy Qwen helper routed through OpenRouter request_type=%s", request_type)
    return await _call_openrouter(prompt, settings=settings, request_type=request_type)


# ── JSON parsing helper ────────────────────────────────────────


def _parse_json(text: str | None) -> dict[str, Any] | None:
    """Extract JSON from LLM response (handles markdown code blocks)."""
    if not text:
        return None
    # Strip markdown code fences if present
    cleaned = re.sub(r"^```(?:json)?\s*\n?", "", text.strip())
    cleaned = re.sub(r"\n?```\s*$", "", cleaned)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        # Try to find JSON object in text
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if match:
            try:
                return json.loads(match.group())
            except json.JSONDecodeError:
                pass
    logger.warning(f"Failed to parse JSON from LLM response: {text[:200]}")
    return None


def _plain_text_variants(text: str | None) -> list[str]:
    """Convert a non-JSON OpenRouter answer into displayable post variants."""
    if not text or not text.strip():
        return []
    cleaned = re.sub(r"^```(?:text|markdown)?\s*\n?", "", text.strip())
    cleaned = re.sub(r"\n?```\s*$", "", cleaned).strip()
    matches = re.findall(
        r"(?:^|\n)\s*(?:вариант|variant)\s*\d+\s*[:.\-]\s*(.*?)(?=(?:\n\s*(?:вариант|variant)\s*\d+\s*[:.\-])|\Z)",
        cleaned,
        flags=re.IGNORECASE | re.DOTALL,
    )
    variants = [match.strip(" \n-") for match in matches if match.strip(" \n-")]
    return variants[:3] if variants else [cleaned]


# ── Combined OpenRouter caller ─────────────────────────────────


async def _call_llm(prompt: str) -> str | None:
    """Call the shared OpenRouter text path and let callers handle fallback."""
    return await _call_openrouter(prompt)


# ── Mock generators ─────────────────────────────────────────────


def _mock_post_variants(topic: str, count: int = 3) -> list[str]:
    templates = [
        f"🔥 {topic} — то, о чём сейчас говорят все!\n\nВот почему это важно для вас...\n\n#тренды #актуально",
        f"💡 Знаете ли вы, что {topic}?\n\n5 фактов, которые изменят ваш взгляд:\n1. Это проще, чем кажется\n2. Результат виден через неделю\n3. 90% людей делают это неправильно\n4. Есть секретный лайфхак\n5. Начать можно прямо сейчас\n\nСохраняйте! 🔖",
        f"📌 {topic}\n\nМы провели исследование и выяснили:\n→ Это работает в 3 раза лучше\n→ Результаты стабильные\n→ Подходит для новичков\n\nХотите узнать больше? Напишите «ДА» в комментариях 👇",
    ]
    return templates[:count]


def _mock_hashtags(count: int = 10) -> list[str]:
    tags = [
        "#бизнес",
        "#маркетинг",
        "#smm",
        "#контент",
        "#продвижение",
        "#соцсети",
        "#digital",
        "#онлайн",
        "#успех",
        "#мотивация",
        "#лайфхак",
        "#советы",
        "#рост",
        "#развитие",
        "#тренды",
        "#2026",
        "#предприниматель",
        "#стартап",
        "#фриланс",
        "#копирайтинг",
    ]
    return random.sample(tags, min(count, len(tags)))


def _mock_content_ideas(niche: str, count: int = 7) -> list[ContentIdea]:
    types = ["selling", "informational", "entertaining", "educational", "motivational"]
    ideas = []
    for i in range(1, count + 1):
        ideas.append(
            ContentIdea(
                day=i,
                topic=f"{niche}: тема дня {i}",
                content_type=random.choice(types),
                description=f"Расскажите о {niche} с точки зрения {'новичка' if i % 2 == 0 else 'эксперта'}. Используйте {'карусель' if i % 3 == 0 else 'одну картинку'}.",
                recommended_platform=random.choice(list(Platform)),
            )
        )
    return ideas


# ── Public API ───────────────────────────────────────────────────


async def generate_post(request: AIGenerationRequest) -> AIGenerationResponse:
    """Generate post variants from a topic."""
    if AI_MOCK:
        await asyncio.sleep(1.5)
        topic = request.topic or request.input or "интересная тема"
        variants = _mock_post_variants(topic)
        hashtags = _mock_hashtags(10) if request.add_hashtags else []
        cta = "Переходите по ссылке в шапке профиля! 👆" if request.add_cta else None
        return AIGenerationResponse(variants=variants, hashtags=hashtags, suggested_cta=cta)

    topic = request.topic or request.input or "интересная тема"
    selected_instructions = build_selected_ai_setting_instructions(
        [
            ("tone", request.tone),
            ("goal", request.goal),
            ("post_style", request.post_style),
            ("length", request.length),
            *[("platform", platform) for platform in request.platforms],
        ]
    )
    safe_setting_instructions = [
        *selected_instructions,
        *sanitize_legacy_setting_instructions(request.setting_instructions),
    ]
    safe_custom_wishes = sanitize_custom_ai_wishes(request.custom_ai_wishes)
    prompt = build_generate_prompt(
        topic=topic,
        platforms=request.platforms,
        tone=request.tone,
        goal=request.goal,
        length=request.length,
        add_emojis=request.add_emojis,
        add_hashtags=request.add_hashtags,
        add_cta=request.add_cta,
        setting_instructions=safe_setting_instructions,
        custom_ai_wishes=safe_custom_wishes,
    )
    prompt = build_prompt_with_settings(
        prompt,
        request_type=request.settings.domain if request.settings else "posts",
        settings=request.settings,
    )

    raw = await _call_llm(prompt)
    parsed = _parse_json(raw)

    if parsed and parsed.get("variants"):
        return AIGenerationResponse(
            variants=parsed.get("variants", []),
            hashtags=parsed.get("hashtags", []),
            suggested_cta=parsed.get("suggested_cta"),
        )

    variants = _plain_text_variants(raw)
    if variants:
        logger.info("OpenRouter returned plain text for generate_post; using it as variants")
        return AIGenerationResponse(variants=variants)

    # Fallback to mock
    logger.warning("LLM failed, using mock for generate_post")
    variants = _mock_post_variants(topic)
    hashtags = _mock_hashtags(10) if request.add_hashtags else []
    cta = "Переходите по ссылке в шапке профиля! 👆" if request.add_cta else None
    return AIGenerationResponse(variants=variants, hashtags=hashtags, suggested_cta=cta)


async def adapt_post(request: AIAdaptRequest) -> AIGenerationResponse:
    """Adapt a post from one platform to another."""
    if AI_MOCK:
        await asyncio.sleep(1)
        adapted = f"[Адаптировано для {request.to_platform.value}]\n\n{request.content[:200]}"
        return AIGenerationResponse(variants=[adapted])

    prompt = build_adapt_prompt(request.content, request.from_platform, request.to_platform)
    raw = await _call_llm(prompt)
    parsed = _parse_json(raw)

    if parsed and parsed.get("variants"):
        return AIGenerationResponse(
            variants=parsed.get("variants", []),
            hashtags=parsed.get("hashtags", []),
            suggested_cta=parsed.get("suggested_cta"),
        )

    variants = _plain_text_variants(raw)
    if variants:
        logger.info("OpenRouter returned plain text for adapt_post; using it as variants")
        return AIGenerationResponse(variants=variants)

    logger.warning("LLM failed, using mock for adapt_post")
    adapted = f"[Адаптировано для {request.to_platform.value}]\n\n{request.content[:200]}"
    return AIGenerationResponse(variants=[adapted])


async def improve_post(request: AIImproveRequest) -> AIGenerationResponse:
    """Improve existing post content."""
    if AI_MOCK:
        await asyncio.sleep(1)
        improved = f"✨ {request.content}\n\n[Улучшено: {', '.join(request.improvements)}]"
        return AIGenerationResponse(variants=[improved])

    prompt = build_improve_prompt(request.content, request.improvements)
    raw = await _call_llm(prompt)
    parsed = _parse_json(raw)

    if parsed and parsed.get("variants"):
        return AIGenerationResponse(
            variants=parsed.get("variants", []),
            hashtags=parsed.get("hashtags", []),
            suggested_cta=parsed.get("suggested_cta"),
        )

    variants = _plain_text_variants(raw)
    if variants:
        logger.info("OpenRouter returned plain text for improve_post; using it as variants")
        return AIGenerationResponse(variants=variants)

    logger.warning("LLM failed, using mock for improve_post")
    improved = f"✨ {request.content}\n\n[Улучшено: {', '.join(request.improvements)}]"
    return AIGenerationResponse(variants=[improved])


async def generate_ideas(request: AIIdeasRequest) -> AIIdeasResponse:
    """Generate content plan ideas."""
    if AI_MOCK:
        await asyncio.sleep(2)
        count = 7 if request.period == "week" else 30
        ideas = _mock_content_ideas(request.niche, count)
        return AIIdeasResponse(ideas=ideas)

    prompt = build_ideas_prompt(request.niche, request.period)
    raw = await _call_llm(prompt)
    parsed = _parse_json(raw)

    if parsed and "ideas" in parsed:
        ideas = []
        for item in parsed["ideas"]:
            try:
                ideas.append(
                    ContentIdea(
                        day=item.get("day", 1),
                        topic=item.get("topic", ""),
                        content_type=item.get("content_type", "informational"),
                        description=item.get("description", ""),
                        recommended_platform=item.get("recommended_platform", "instagram"),
                    )
                )
            except Exception:  # noqa: S112
                continue
        if ideas:
            return AIIdeasResponse(ideas=ideas)

    logger.warning("LLM failed, using mock for generate_ideas")
    count = 7 if request.period == "week" else 30
    return AIIdeasResponse(ideas=_mock_content_ideas(request.niche, count))


async def generate_hashtags(request: AIHashtagsRequest) -> list[str]:
    """Generate relevant hashtags for content through OpenRouter."""
    if AI_MOCK:
        await asyncio.sleep(0.5)
        counts = {
            Platform.INSTAGRAM: 25,
            Platform.TWITTER: 3,
            Platform.LINKEDIN: 5,
            Platform.TELEGRAM: 7,
            Platform.FACEBOOK: 7,
        }
        return _mock_hashtags(counts.get(request.platform, 10))

    prompt = build_hashtags_prompt(request.content, request.platform)

    raw = await _call_llm(prompt)
    parsed = _parse_json(raw)

    if parsed and "hashtags" in parsed:
        return parsed["hashtags"]

    logger.warning("OpenRouter failed, using mock for hashtags")
    counts = {
        Platform.INSTAGRAM: 25,
        Platform.TWITTER: 3,
        Platform.LINKEDIN: 5,
        Platform.TELEGRAM: 7,
        Platform.FACEBOOK: 7,
    }
    return _mock_hashtags(counts.get(request.platform, 10))
