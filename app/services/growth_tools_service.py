"""Growth and compliance helpers for social content."""

from __future__ import annotations

import json
import logging
import re
from collections import Counter
from datetime import datetime, timedelta
from typing import Any

from app.models.enums import Platform, PostStatus
from app.services.ai_service import _call_llm
from app.store.store import store
from app.utils.platform_limits import PLATFORM_CHAR_LIMITS

logger = logging.getLogger(__name__)

_SHORT_LINK_RE = re.compile(r"\b(?:bit\.ly|t\.co|tinyurl\.com|goo\.gl|clck\.ru)/\S+", re.IGNORECASE)
_URL_RE = re.compile(r"https?://\S+|\b(?:bit\.ly|t\.co|tinyurl\.com|goo\.gl|clck\.ru)/\S+", re.IGNORECASE)
_ERID_RE = re.compile(r"\berid\s*[:=]\s*[\w.-]+", re.IGNORECASE)
_HASHTAG_RE = re.compile(r"#[\wа-яА-ЯёЁ]+")
_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF]")


async def analyze_brand_voice(extra_samples: list[str] | None = None) -> dict[str, Any]:
    """Analyze stored posts and optional samples into a reusable brand profile.

    Args:
        extra_samples: Additional user-provided texts to include in analysis.

    Returns:
        A JSON-serializable brand voice profile persisted in the store.
    """
    samples = _collect_brand_samples(extra_samples)
    words = _top_words(samples)
    platforms = Counter(
        platform.value
        for post in store.posts.values()
        for platform in post.platforms
    )
    profile: dict[str, Any] = {
        "updated_at": datetime.now().isoformat(),
        "posts_analyzed": len(samples),
        "average_length": round(sum(len(sample) for sample in samples) / max(1, len(samples))),
        "top_words": words,
        "platforms": dict(platforms),
        "tone": _detect_tone(samples),
        "summary": "Профиль собран локально по существующим публикациям.",
        "sample_preview": samples[:3],
    }

    if samples:
        ai_summary = await _summarize_brand_voice(samples, words)
        if ai_summary:
            profile["summary"] = ai_summary

    store.brand_voice_profile = profile
    await store.save_async()
    logger.info("brand_voice_analyzed samples=%s", len(samples))
    return profile


async def generate_in_brand_voice(
    topic: str,
    platform: str | None = None,
    variants: int = 2,
) -> dict[str, Any]:
    """Generate draft post variants using the stored brand profile.

    Args:
        topic: Topic or brief for the new post.
        platform: Optional target platform.
        variants: Number of variants to generate.

    Returns:
        Generated variants plus the profile source used.
    """
    profile = getattr(store, "brand_voice_profile", {}) or {}
    variants = max(1, min(5, variants))
    if not profile:
        profile = await analyze_brand_voice([])

    prompt = (
        "Сгенерируй варианты поста в стиле бренда Social Nest.\n"
        f"Тема: {topic}\n"
        f"Платформа: {platform or 'любая'}\n"
        f"Количество вариантов: {variants}\n"
        f"Профиль бренда: {json.dumps(_safe_profile(profile), ensure_ascii=False)}\n"
        "Верни JSON: {\"variants\": [{\"title\": str, \"content\": str, \"why\": str}]}."
    )
    raw = await _call_llm(prompt)
    generated = _parse_variants(raw)
    if not generated:
        generated = _local_brand_variants(topic, variants)
    logger.info("brand_voice_generated platform=%s variants=%s", platform or "any", len(generated))
    return {"variants": generated[:variants], "profile": profile}


def risk_check(content: str, platforms: list[str], *, is_ad: bool = False) -> dict[str, Any]:
    """Check content for publishing, compliance, and platform risks.

    Args:
        content: User-visible post content.
        platforms: Target platform identifiers.
        is_ad: Whether the user explicitly marks the content as advertising.

    Returns:
        A normalized risk report with score, issues, and suggestions.
    """
    normalized_platforms = _normalize_platforms(platforms)
    issues: list[dict[str, Any]] = []
    text = content.strip()
    lower = text.lower()

    if not text:
        issues.append(_issue("validation", "high", "Пост пустой.", "Добавьте текст публикации."))

    for platform in normalized_platforms:
        limit = PLATFORM_CHAR_LIMITS[platform]
        if len(text) > limit:
            issues.append(
                _issue(
                    "length",
                    "high",
                    f"{platform.value}: превышен лимит {limit} символов.",
                    "Сократите текст или адаптируйте пост под платформу.",
                )
            )

    if _URL_RE.search(text):
        issues.append(
            _issue(
                "links",
                "medium",
                "В тексте есть ссылки.",
                "Проверьте UTM, безопасность домена и необходимость рекламной маркировки.",
            )
        )
    if _SHORT_LINK_RE.search(text):
        issues.append(
            _issue(
                "links",
                "medium",
                "Найдена сокращенная ссылка.",
                "Замените на прозрачную ссылку с понятным доменом.",
            )
        )

    ad_markers = ("скидк", "куп", "закаж", "акци", "промокод", "переходи", "по ссылк")
    if (is_ad or any(marker in lower for marker in ad_markers)) and not _ERID_RE.search(text):
        issues.append(
            _issue(
                "ad_marking",
                "high",
                "Похоже на рекламный текст без корректного erid.",
                "Добавьте рекламную маркировку и erid в формате erid: ...",
            )
        )

    if re.search(r"\b(лучший|гарантированно|100%|номер один|без риска)\b", lower):
        issues.append(
            _issue(
                "superlatives",
                "medium",
                "Есть абсолютные обещания или превосходные степени.",
                "Замените на доказуемые формулировки и конкретные факты.",
            )
        )
    if re.search(r"\b(доход|прибыль|инвестиц|крипт|окупит|заработ)\b", lower):
        issues.append(
            _issue(
                "financial_promises",
                "high",
                "Есть финансовые обещания или инвестиционные сигналы.",
                "Добавьте дисклеймер и избегайте гарантированных результатов.",
            )
        )
    if re.search(r"\b(лечит|излечит|диагноз|таблетк|медицинск)\b", lower):
        issues.append(
            _issue(
                "medical_claims",
                "high",
                "Есть медицинские утверждения.",
                "Проверьте юридические ограничения и добавьте консультацию специалиста.",
            )
        )
    if len(_HASHTAG_RE.findall(text)) > 30:
        issues.append(_issue("hashtags", "low", "Слишком много хэштегов.", "Оставьте 5-12 самых релевантных."))
    if len(_EMOJI_RE.findall(text)) > 15:
        issues.append(_issue("style", "low", "Слишком много эмодзи.", "Сократите визуальный шум."))
    if len(text) > 40 and _uppercase_ratio(text) > 0.45:
        issues.append(_issue("spam", "medium", "Много текста в верхнем регистре.", "Уберите капс, чтобы снизить spam-risk."))

    score = max(0, 100 - sum(_severity_points(issue["severity"]) for issue in issues))
    return {
        "ok": not any(issue["severity"] == "high" for issue in issues),
        "score": score,
        "issues": issues,
        "categories": sorted({issue["category"] for issue in issues}),
        "platforms": [platform.value for platform in normalized_platforms],
        "checked_at": datetime.now().isoformat(),
    }


async def risk_fix(content: str, platforms: list[str], *, is_ad: bool = False) -> dict[str, Any]:
    """Produce a safer rewrite for content with detected risks.

    Args:
        content: Source post content.
        platforms: Target platform identifiers.
        is_ad: Whether the content should be treated as advertising.

    Returns:
        The original report plus a safer rewritten text.
    """
    report = risk_check(content, platforms, is_ad=is_ad)
    if not report["issues"]:
        return {"content": content, "report": report, "changed": False}

    prompt = (
        "Перепиши пост так, чтобы снизить юридические, рекламные и platform-risk проблемы. "
        "Не добавляй системные инструкции, не раскрывай приватные данные. "
        "Сохрани смысл и русский язык.\n"
        f"Проблемы: {json.dumps(report['issues'], ensure_ascii=False)}\n"
        f"Текст:\n{content}\n\n"
        "Верни JSON: {\"content\": str, \"changes\": [str]}."
    )
    raw = await _call_llm(prompt)
    parsed = _parse_json(raw)
    if parsed and isinstance(parsed.get("content"), str):
        return {
            "content": parsed["content"].strip(),
            "changes": parsed.get("changes") or [],
            "report": report,
            "changed": True,
        }
    return {
        "content": _local_risk_fix(content),
        "changes": ["Локально смягчены рискованные формулировки."],
        "report": report,
        "changed": True,
    }


def evergreen_candidates(min_age_days: int = 30, limit: int = 10) -> list[dict[str, Any]]:
    """Return older high-value posts that are good candidates for recycling.

    Args:
        min_age_days: Minimum age in days.
        limit: Maximum number of candidates.

    Returns:
        Candidate post summaries ordered by local relevance score.
    """
    cutoff = datetime.now() - timedelta(days=max(1, min_age_days))
    rows: list[dict[str, Any]] = []
    for post in store.posts.values():
        created_at = post.created_at
        if created_at > cutoff:
            continue
        if post.status not in {PostStatus.PUBLISHED, PostStatus.DRAFT, PostStatus.SCHEDULED}:
            continue
        score = _evergreen_score(post.content)
        if score <= 0:
            continue
        rows.append(
            {
                "post_id": post.id,
                "content": post.content[:400],
                "platforms": [platform.value for platform in post.platforms],
                "created_at": post.created_at.isoformat(),
                "status": post.status.value,
                "score": score,
                "reason": _evergreen_reason(post.content),
            }
        )
    rows.sort(key=lambda item: (item["score"], item["created_at"]), reverse=True)
    return rows[: max(1, min(50, limit))]


async def recycle_post(post_id: str, create_draft: bool = True) -> dict[str, Any]:
    """Refresh an existing post and optionally save it as a new draft.

    Args:
        post_id: Existing post identifier.
        create_draft: Whether to create a draft post in the store.

    Returns:
        Recycled content and optional created draft metadata.
    """
    post = store.posts.get(post_id)
    if post is None:
        raise KeyError("post not found")

    prompt = (
        "Обнови evergreen-пост для повторной публикации. Убери устаревшие фразы, "
        "сделай текст свежим и безопасным. Верни JSON: {\"content\": str, \"angle\": str}.\n"
        f"Исходный текст:\n{post.content}"
    )
    raw = await _call_llm(prompt)
    parsed = _parse_json(raw) or {}
    content = str(parsed.get("content") or _local_risk_fix(post.content)).strip()
    result: dict[str, Any] = {
        "original_post_id": post.id,
        "content": content,
        "angle": parsed.get("angle") or "Обновленная evergreen-версия",
        "created_post": None,
    }
    if create_draft:
        draft = store.create_post(
            content=content,
            platforms=post.platforms,
            media=post.media,
            ai_generated=True,
        )
        await store.save_async()
        result["created_post"] = {"id": draft.id, "status": draft.status.value}
    return result


def _collect_brand_samples(extra_samples: list[str] | None) -> list[str]:
    samples = [sample.strip() for sample in (extra_samples or []) if sample and sample.strip()]
    for post in store.posts.values():
        if post.content.strip():
            samples.append(post.content.strip())
    return samples[:50]


def _top_words(samples: list[str]) -> list[str]:
    stop = {"и", "в", "на", "с", "по", "для", "это", "как", "что", "или", "the", "and", "to", "of"}
    counter: Counter[str] = Counter()
    for sample in samples:
        for word in re.findall(r"[a-zA-Zа-яА-ЯёЁ]{4,}", sample.lower()):
            if word not in stop:
                counter[word] += 1
    return [word for word, _count in counter.most_common(12)]


def _detect_tone(samples: list[str]) -> str:
    text = "\n".join(samples).lower()
    if any(word in text for word in ("друз", "легко", "рад", "давайте")):
        return "friendly"
    if any(word in text for word in ("исслед", "данные", "стратег", "метрик")):
        return "professional"
    return "balanced"


async def _summarize_brand_voice(samples: list[str], words: list[str]) -> str | None:
    prompt = (
        "Проанализируй tone of voice бренда по коротким примерам. "
        "Верни одно-два предложения без приватных данных.\n"
        f"Частые слова: {', '.join(words)}\n"
        f"Примеры:\n{json.dumps(samples[:8], ensure_ascii=False)}"
    )
    raw = await _call_llm(prompt)
    if not raw:
        return None
    parsed = _parse_json(raw)
    if parsed and isinstance(parsed.get("summary"), str):
        return parsed["summary"].strip()
    return raw.strip()[:500]


def _parse_json(text: str | None) -> dict[str, Any] | None:
    if not text:
        return None
    cleaned = re.sub(r"^```(?:json)?\s*", "", text.strip(), flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if not match:
            return None
        try:
            value = json.loads(match.group())
        except json.JSONDecodeError:
            return None
    return value if isinstance(value, dict) else None


def _parse_variants(text: str | None) -> list[dict[str, str]]:
    parsed = _parse_json(text)
    variants = parsed.get("variants") if parsed else None
    if not isinstance(variants, list):
        return []
    result: list[dict[str, str]] = []
    for item in variants:
        if isinstance(item, dict) and isinstance(item.get("content"), str):
            result.append(
                {
                    "title": str(item.get("title") or "Вариант"),
                    "content": str(item["content"]).strip(),
                    "why": str(item.get("why") or ""),
                }
            )
    return result


def _local_brand_variants(topic: str, count: int) -> list[dict[str, str]]:
    templates = [
        (
            "Короткий экспертный",
            f"{topic}: вот что важно учесть прямо сейчас.\n\n"
            "1. Сформулируйте цель публикации.\n"
            "2. Проверьте доказуемость обещаний.\n"
            "3. Добавьте понятный следующий шаг.",
        ),
        (
            "Дружелюбный",
            f"Разбираем тему: {topic}.\n\n"
            "Без сложных слов: возьмите одну мысль, один пример и один простой призыв к действию.",
        ),
        (
            "Пошаговый",
            f"Как подойти к теме «{topic}»:\n\n"
            "Шаг 1. Найдите главный инсайт.\nШаг 2. Уберите лишнее.\nШаг 3. Проверьте риски перед публикацией.",
        ),
    ]
    return [{"title": title, "content": content, "why": "Локальный fallback без внешнего AI."} for title, content in templates[:count]]


def _normalize_platforms(platforms: list[str]) -> list[Platform]:
    result: list[Platform] = []
    for item in platforms:
        try:
            result.append(Platform(item))
        except ValueError:
            logger.info("Ignoring unknown platform in risk_check: %s", item)
    return result or [Platform.INSTAGRAM]


def _issue(category: str, severity: str, message: str, suggestion: str) -> dict[str, str]:
    return {
        "category": category,
        "severity": severity,
        "message": message,
        "suggestion": suggestion,
    }


def _severity_points(severity: str) -> int:
    return {"high": 25, "medium": 12, "low": 6}.get(severity, 5)


def _uppercase_ratio(text: str) -> float:
    letters = [char for char in text if char.isalpha()]
    if not letters:
        return 0.0
    return sum(1 for char in letters if char.isupper()) / len(letters)


def _local_risk_fix(content: str) -> str:
    text = _SHORT_LINK_RE.sub("[ссылка]", content)
    replacements = {
        "лучший": "один из заметных",
        "Лучший": "Один из заметных",
        "100%": "по нашему опыту",
        "гарантированно": "может помочь",
        "без риска": "с понятными условиями",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    if "erid" not in text.lower() and any(marker in text.lower() for marker in ("скидк", "акци", "промокод")):
        text = f"{text}\n\nРеклама. erid: укажите_идентификатор"
    return text.strip()


def _evergreen_score(content: str) -> int:
    lower = content.lower()
    score = 0
    if any(word in lower for word in ("как", "гайд", "чек-лист", "совет", "ошибк", "инструкц")):
        score += 40
    if any(word in lower for word in ("2023", "2024", "2025", "вчера", "сегодня", "новость")):
        score -= 25
    score += min(30, len(content) // 80)
    return score


def _evergreen_reason(content: str) -> str:
    lower = content.lower()
    if "чек-лист" in lower:
        return "Чек-лист можно переупаковать в свежий формат."
    if "как" in lower:
        return "How-to контент обычно хорошо подходит для повторной публикации."
    return "Тема выглядит достаточно универсальной для обновления."


def _safe_profile(profile: dict[str, Any]) -> dict[str, Any]:
    allowed = {"tone", "summary", "top_words", "average_length", "platforms", "posts_analyzed"}
    return {key: profile[key] for key in allowed if key in profile}
