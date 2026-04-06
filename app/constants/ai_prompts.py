from app.models.enums import ContentLength, Platform, PostGoal, ToneOfVoice

TONE_LABELS: dict[ToneOfVoice, str] = {
    ToneOfVoice.PROFESSIONAL: "Профессиональный",
    ToneOfVoice.FRIENDLY: "Дружелюбный",
    ToneOfVoice.HUMOROUS: "Юмористический",
    ToneOfVoice.INSPIRING: "Вдохновляющий",
    ToneOfVoice.PROVOCATIVE: "Провокационный",
    ToneOfVoice.EXPERT: "Экспертный",
    ToneOfVoice.CASUAL: "Casual",
}

GOAL_LABELS: dict[PostGoal, str] = {
    PostGoal.SELL: "Продать",
    PostGoal.INFORM: "Информировать",
    PostGoal.ENTERTAIN: "Развлечь",
    PostGoal.ENGAGE: "Вовлечь",
    PostGoal.EDUCATE: "Обучить",
}

LENGTH_LABELS: dict[ContentLength, str] = {
    ContentLength.SHORT: "Короткий",
    ContentLength.MEDIUM: "Средний",
    ContentLength.LONG: "Длинный",
}


def build_generate_prompt(
    topic: str,
    platforms: list[Platform],
    tone: ToneOfVoice,
    goal: PostGoal,
    length: ContentLength,
    add_emojis: bool,
    add_hashtags: bool,
    add_cta: bool,
) -> str:
    return f"""Ты — эксперт по SMM и копирайтингу. Напиши пост для социальных сетей.

Тема: {topic}
Платформы: {', '.join(p.value for p in platforms)}
Тональность: {TONE_LABELS[tone]}
Цель поста: {GOAL_LABELS[goal]}
Длина: {LENGTH_LABELS[length]}

Требования:
- Учитывай лимиты символов для каждой платформы
- {'Добавь уместные эмодзи' if add_emojis else 'Без эмодзи'}
- {'Добавь 5-10 релевантных хештегов' if add_hashtags else 'Без хештегов'}
- {'Добавь призыв к действию' if add_cta else ''}
- Начни с цепляющего hook

Сгенерируй 3 разных варианта поста. Ответ в формате JSON:
{{"variants": ["вариант1", "вариант2", "вариант3"], "hashtags": ["хештег1", "хештег2"], "suggested_cta": "призыв к действию"}}
"""


def build_adapt_prompt(
    content: str,
    from_platform: Platform,
    to_platform: Platform,
) -> str:
    return f"""Адаптируй этот пост с {from_platform.value} для {to_platform.value}.

Оригинал:
{content}

Учти:
- Лимиты символов {to_platform.value}
- Особенности аудитории {to_platform.value}
- Стиль общения на {to_platform.value}
- Формат хештегов для {to_platform.value}

Верни JSON: {{"variants": ["адаптированный вариант"]}}
"""


def build_improve_prompt(content: str, improvements: list[str]) -> str:
    return f"""Улучши этот пост:
{content}

Что нужно сделать:
{chr(10).join(f'- {i}' for i in improvements)}

Верни JSON: {{"variants": ["улучшенный вариант"]}}
"""


def build_ideas_prompt(niche: str, period: str) -> str:
    count = "7 постов" if period == "week" else "30 постов"
    return f"""Сгенерируй контент-план на {'неделю' if period == 'week' else 'месяц'} ({count}) для ниши "{niche}".

Для каждого поста укажи:
- day: номер дня (int)
- topic: тема
- content_type: тип контента (selling/informational/entertaining/educational/motivational)
- description: краткое описание
- recommended_platform: рекомендуемая платформа (twitter/instagram/linkedin/telegram/facebook)

Верни JSON: {{"ideas": [...]}}
"""


def build_hashtags_prompt(content: str, platform: Platform) -> str:
    counts = {
        Platform.INSTAGRAM: "20-30",
        Platform.TWITTER: "2-3",
        Platform.LINKEDIN: "3-5",
        Platform.TELEGRAM: "5-10",
        Platform.FACEBOOK: "5-10",
        Platform.VK: "5-10",
        Platform.MAX: "5-10",
        Platform.YOUTUBE: "10-15",
    }
    return f"""Проанализируй этот пост и сгенерируй релевантные хештеги для {platform.value}:

{content}

Требования:
- Микс популярных и нишевых хештегов
- Количество: {counts.get(platform, '5-10')} хештегов

Верни JSON: {{"hashtags": ["#хештег1", "#хештег2", ...]}}
"""
