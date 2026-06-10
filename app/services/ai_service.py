"""AI service — real integrations with free APIs.

- Google Gemini (gemini-2.0-flash) — text generation, adaptation, improvement, ideas
- HuggingFace Qwen (Qwen2.5-72B-Instruct) — text generation (alternative)
- Groq (llama-3.3-70b-versatile) — hashtag generation (fast)
- Falls back to mock if API keys are not set or on errors.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import re
from typing import Any

import httpx

from app.config import AI_MOCK, GEMINI_API_KEY, GROQ_API_KEY
from app.constants.ai_prompts import (
    build_adapt_prompt,
    build_generate_prompt,
    build_hashtags_prompt,
    build_ideas_prompt,
    build_improve_prompt,
)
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
from app.models.enums import Platform
from app.services.http_client import get_http_client
from app.store.store import get_store

logger = logging.getLogger(__name__)

# ── HTTP client ────────────────────────────────────────────────

def _get_client() -> httpx.AsyncClient:
    return get_http_client()


# ── Gemini API ─────────────────────────────────────────────────

async def _call_gemini(prompt: str) -> str | None:
    """Call Google Gemini API. Returns raw text or None on failure."""
    if not GEMINI_API_KEY:
        logger.warning("GEMINI_API_KEY not set, falling back to mock")
        return None
    try:
        client = _get_client()
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={GEMINI_API_KEY.get_secret_value()}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.9,
                "maxOutputTokens": 4096,
                "responseMimeType": "application/json",
            },
        }
        # Retry up to 2 times on rate limit (429)
        for attempt in range(3):
            resp = await client.post(url, json=payload)
            if resp.status_code == 429 and attempt < 2:
                wait = 2 ** (attempt + 1)
                logger.warning(f"Gemini 429, retrying in {wait}s (attempt {attempt + 1})")
                await asyncio.sleep(wait)
                continue
            break
        resp.raise_for_status()
        data = resp.json()
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        return text
    except Exception as e:
        logger.error(f"Gemini API error: {e}")
        return None


# ── Groq API ───────────────────────────────────────────────────

async def _call_groq(prompt: str) -> str | None:
    """Call Groq API (llama-3.3-70b). Returns raw text or None on failure."""
    if not GROQ_API_KEY:
        logger.warning("GROQ_API_KEY not set, falling back to mock")
        return None
    try:
        client = _get_client()
        resp = await client.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {GROQ_API_KEY.get_secret_value()}"},
            json={
                "model": "llama-3.3-70b-versatile",
                "messages": [
                    {"role": "system", "content": "Ты — SMM эксперт. Всегда отвечай строго в формате JSON."},
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.7,
                "max_tokens": 2048,
                "response_format": {"type": "json_object"},
            },
        )
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"]
    except Exception as e:
        logger.error(f"Groq API error: {e}")
        return None


# ── HuggingFace Qwen API ──────────────────────────────────────

async def _call_qwen(prompt: str) -> str | None:
    """Call Qwen2.5-72B-Instruct via HuggingFace Inference API. Returns raw text or None."""
    hf_token = get_store().get_ai_token("hf_api_token")
    if not hf_token:
        logger.warning("HF_API_TOKEN not set, skipping Qwen")
        return None
    try:
        client = _get_client()
        resp = await client.post(
            "https://router.huggingface.co/hf-inference/models/Qwen/Qwen2.5-72B-Instruct",
            headers={"Authorization": f"Bearer {hf_token}"},
            json={
                "inputs": f"<|im_start|>system\nТы — профессиональный SMM-эксперт и копирайтер. Всегда отвечай строго в формате JSON на русском языке.<|im_end|>\n<|im_start|>user\n{prompt}<|im_end|>\n<|im_start|>assistant\n",
                "parameters": {
                    "max_new_tokens": 4096,
                    "temperature": 0.8,
                    "return_full_text": False,
                },
            },
        )
        if resp.status_code == 503:
            logger.warning("Qwen model loading, retrying in 10s")
            await asyncio.sleep(10)
            resp = await client.post(
                "https://router.huggingface.co/hf-inference/models/Qwen/Qwen2.5-72B-Instruct",
                headers={"Authorization": f"Bearer {hf_token}"},
                json={
                    "inputs": f"<|im_start|>system\nТы — профессиональный SMM-эксперт и копирайтер. Всегда отвечай строго в формате JSON на русском языке.<|im_end|>\n<|im_start|>user\n{prompt}<|im_end|>\n<|im_start|>assistant\n",
                    "parameters": {
                        "max_new_tokens": 4096,
                        "temperature": 0.8,
                        "return_full_text": False,
                    },
                },
            )
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, list) and data:
            return data[0].get("generated_text", "")
        return None
    except Exception as e:
        logger.error(f"Qwen API error: {e}")
        return None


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


# ── Combined caller (Gemini -> Groq fallback) ──────────────────

async def _call_llm(prompt: str) -> str | None:
    """Try Gemini first, fall back to Qwen, then Groq for text generation."""
    result = await _call_gemini(prompt)
    if result:
        return result
    logger.info("Gemini unavailable, trying Qwen as fallback")
    result = await _call_qwen(prompt)
    if result:
        return result
    logger.info("Qwen unavailable, trying Groq as fallback")
    return await _call_groq(prompt)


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
        "#бизнес", "#маркетинг", "#smm", "#контент",
        "#продвижение", "#соцсети", "#digital", "#онлайн",
        "#успех", "#мотивация", "#лайфхак", "#советы",
        "#рост", "#развитие", "#тренды", "#2026",
        "#предприниматель", "#стартап", "#фриланс", "#копирайтинг",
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
                description=f"Расскажите о {niche} с точки зрения {'новичка' if i % 2 == 0 else 'эксперта'}. "
                f"Используйте {'карусель' if i % 3 == 0 else 'одну картинку'}.",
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
        return AIGenerationResponse(
            variants=variants, hashtags=hashtags, suggested_cta=cta
        )

    topic = request.topic or request.input or "интересная тема"
    prompt = build_generate_prompt(
        topic=topic,
        platforms=request.platforms,
        tone=request.tone,
        goal=request.goal,
        length=request.length,
        add_emojis=request.add_emojis,
        add_hashtags=request.add_hashtags,
        add_cta=request.add_cta,
        setting_instructions=request.setting_instructions,
        custom_ai_wishes=request.custom_ai_wishes,
    )

    raw = await _call_llm(prompt)
    parsed = _parse_json(raw)

    if parsed and parsed.get("variants"):
        return AIGenerationResponse(
            variants=parsed.get("variants", []),
            hashtags=parsed.get("hashtags", []),
            suggested_cta=parsed.get("suggested_cta"),
        )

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
                ideas.append(ContentIdea(
                    day=item.get("day", 1),
                    topic=item.get("topic", ""),
                    content_type=item.get("content_type", "informational"),
                    description=item.get("description", ""),
                    recommended_platform=item.get("recommended_platform", "instagram"),
                ))
            except Exception:  # noqa: S112
                continue
        if ideas:
            return AIIdeasResponse(ideas=ideas)

    logger.warning("LLM failed, using mock for generate_ideas")
    count = 7 if request.period == "week" else 30
    return AIIdeasResponse(ideas=_mock_content_ideas(request.niche, count))


async def generate_hashtags(request: AIHashtagsRequest) -> list[str]:
    """Generate relevant hashtags for content. Uses Groq for speed."""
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

    # Try Groq first (faster for simple tasks)
    raw = await _call_groq(prompt)
    parsed = _parse_json(raw)

    if parsed and "hashtags" in parsed:
        return parsed["hashtags"]

    # Fallback to Gemini
    raw = await _call_gemini(prompt)
    parsed = _parse_json(raw)

    if parsed and "hashtags" in parsed:
        return parsed["hashtags"]

    logger.warning("Both Groq and Gemini failed, using mock for hashtags")
    counts = {
        Platform.INSTAGRAM: 25,
        Platform.TWITTER: 3,
        Platform.LINKEDIN: 5,
        Platform.TELEGRAM: 7,
        Platform.FACEBOOK: 7,
    }
    return _mock_hashtags(counts.get(request.platform, 10))
