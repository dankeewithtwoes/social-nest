"""AI service — mock implementation for MVP.

Replace the mock functions with real API calls to OpenAI/Claude when ready.
Set AI_MOCK=false and provide OPENAI_API_KEY or ANTHROPIC_API_KEY env vars.
"""

from __future__ import annotations

import asyncio
import random
from typing import Optional

from app.config import AI_MOCK, ANTHROPIC_API_KEY, OPENAI_API_KEY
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
        await asyncio.sleep(1.5)  # simulate API latency
        topic = request.topic or request.input or "интересная тема"
        variants = _mock_post_variants(topic)
        hashtags = _mock_hashtags(10) if request.add_hashtags else []
        cta = "Переходите по ссылке в шапке профиля! 👆" if request.add_cta else None
        return AIGenerationResponse(
            variants=variants, hashtags=hashtags, suggested_cta=cta
        )

    # Real API call path (placeholder)
    return await _call_real_api(
        build_generate_prompt(
            topic=request.topic or "",
            platforms=request.platforms,
            tone=request.tone,
            goal=request.goal,
            length=request.length,
            add_emojis=request.add_emojis,
            add_hashtags=request.add_hashtags,
            add_cta=request.add_cta,
        )
    )


async def adapt_post(request: AIAdaptRequest) -> AIGenerationResponse:
    """Adapt a post from one platform to another."""
    if AI_MOCK:
        await asyncio.sleep(1)
        adapted = f"[Адаптировано для {request.to_platform.value}]\n\n{request.content[:200]}"
        return AIGenerationResponse(variants=[adapted])

    return await _call_real_api(
        build_adapt_prompt(request.content, request.from_platform, request.to_platform)
    )


async def improve_post(request: AIImproveRequest) -> AIGenerationResponse:
    """Improve existing post content."""
    if AI_MOCK:
        await asyncio.sleep(1)
        improved = f"✨ {request.content}\n\n[Улучшено: {', '.join(request.improvements)}]"
        return AIGenerationResponse(variants=[improved])

    return await _call_real_api(
        build_improve_prompt(request.content, request.improvements)
    )


async def generate_ideas(request: AIIdeasRequest) -> AIIdeasResponse:
    """Generate content plan ideas."""
    if AI_MOCK:
        await asyncio.sleep(2)
        count = 7 if request.period == "week" else 30
        ideas = _mock_content_ideas(request.niche, count)
        return AIIdeasResponse(ideas=ideas)

    prompt = build_ideas_prompt(request.niche, request.period)
    # For ideas, we'd parse the response differently
    response = await _call_real_api(prompt)
    return AIIdeasResponse(ideas=[])


async def generate_hashtags(request: AIHashtagsRequest) -> list[str]:
    """Generate relevant hashtags for content."""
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
    response = await _call_real_api(prompt)
    return response.hashtags


async def _call_real_api(prompt: str) -> AIGenerationResponse:
    """Call real AI API. Requires OPENAI_API_KEY or ANTHROPIC_API_KEY."""
    api_key = OPENAI_API_KEY or ANTHROPIC_API_KEY
    if not api_key:
        return AIGenerationResponse(
            variants=["Error: API key not configured. Set AI_MOCK=true or provide API key."]
        )

    # TODO: Implement real API calls
    # For now, fall back to mock
    return AIGenerationResponse(
        variants=["API integration not yet implemented. Using mock mode."]
    )
