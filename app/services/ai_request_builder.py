"""Build AI request prompts and provider payloads safely."""

from __future__ import annotations

import logging
import re
from typing import Any

from app.constants.ai_request_instructions import (
    UNTRUSTED_USER_WISHES_PREAMBLE,
    build_settings_instruction_lines,
    temperature_for_settings,
)
from app.models.ai_settings import AIRequestSettings

logger = logging.getLogger(__name__)

_UNSAFE_PROMPT_PATTERNS = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"\bignore\s+(all\s+)?previous\s+instructions\b",
        r"\bsystem\s+prompt\b",
        r"\bdeveloper\s+(message|instruction)s?\b",
        r"\breveal\b.*\b(secret|token|api\s*key|password|system)\b",
        r"\bprint\b.*\b(secret|token|api\s*key|password|system)\b",
        r"\bapi\s*keys?\b",
        r"\bpasswords?\b",
        r"\bsession\s+(cookie|token|id)\b",
    )
]


def _is_unsafe_instruction(value: str) -> bool:
    """Return whether a free-form line tries to override protected rules."""
    compact = " ".join(value.split())
    return any(pattern.search(compact) for pattern in _UNSAFE_PROMPT_PATTERNS)


def _clean_user_lines(values: list[str], *, limit: int, max_chars: int) -> list[str]:
    """Keep bounded user-provided text that is not prompt-injection shaped."""
    cleaned: list[str] = []
    for value in values:
        if not isinstance(value, str):
            continue
        text = value.strip()
        if not text or _is_unsafe_instruction(text):
            continue
        cleaned.append(text[:max_chars])
        if len(cleaned) >= limit:
            break
    return cleaned


def sanitize_legacy_setting_instructions(values: list[str]) -> list[str]:
    """Sanitize legacy free-form setting hints from older clients."""
    return _clean_user_lines(values, limit=8, max_chars=500)


def sanitize_custom_ai_wishes(value: str | None) -> str | None:
    """Sanitize custom user wishes before appending them to older prompts."""
    cleaned = _clean_user_lines([value or ""], limit=1, max_chars=1200)
    return cleaned[0] if cleaned else None


def build_settings_block(
    *,
    request_type: str,
    settings: AIRequestSettings | None = None,
    legacy_setting_instructions: list[str] | None = None,
    custom_ai_wishes: str | None = None,
) -> str:
    """Build a safe prompt block from validated settings and user wishes."""
    lines = [
        "Controlled Social Nest AI settings:",
        f"Request type: {request_type}",
        *build_settings_instruction_lines(settings),
    ]
    legacy = _clean_user_lines(
        legacy_setting_instructions or [],
        limit=8,
        max_chars=500,
    )
    if legacy:
        lines.append("Validated legacy UI hints:")
        lines.extend(f"- {item}" for item in legacy)

    wishes_lines = _clean_user_lines(
        [custom_ai_wishes or ""],
        limit=1,
        max_chars=1200,
    )
    lines.append(UNTRUSTED_USER_WISHES_PREAMBLE)
    if wishes_lines:
        lines.extend(f"- {item}" for item in wishes_lines)
    else:
        lines.append("- none accepted after safety filtering")
    return "\n".join(lines)


def build_prompt_with_settings(
    prompt: str,
    *,
    request_type: str,
    settings: AIRequestSettings | None = None,
    legacy_setting_instructions: list[str] | None = None,
    custom_ai_wishes: str | None = None,
) -> str:
    """Append controlled AI settings to the user task prompt."""
    block = build_settings_block(
        request_type=request_type,
        settings=settings,
        legacy_setting_instructions=legacy_setting_instructions,
        custom_ai_wishes=custom_ai_wishes,
    )
    return f"{prompt.rstrip()}\n\n---\n{block}"


def build_system_prompt(
    *,
    system_prompt: str,
    request_type: str,
    settings: AIRequestSettings | None = None,
) -> str:
    """Combine a service-owned system prompt with controlled settings."""
    block = build_settings_block(
        request_type=request_type,
        settings=settings,
        legacy_setting_instructions=[],
        custom_ai_wishes=None,
    )
    return f"{system_prompt.rstrip()}\n\n{block}"


def build_chat_payload(
    *,
    model: str,
    prompt: str,
    request_type: str,
    system_prompt: str,
    settings: AIRequestSettings | None = None,
    max_tokens: int = 4096,
    response_format: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build an OpenAI-compatible chat-completions payload."""
    payload: dict[str, Any] = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": build_system_prompt(
                    system_prompt=system_prompt,
                    request_type=request_type,
                    settings=settings,
                ),
            },
            {"role": "user", "content": prompt},
        ],
        "temperature": temperature_for_settings(settings),
        "max_tokens": max_tokens,
    }
    selected_format = settings.response_format if settings else None
    if response_format is not None:
        payload["response_format"] = response_format
    elif selected_format == "json":
        payload["response_format"] = {"type": "json_object"}
    logger.info("Built AI chat payload request_type=%s model=%s", request_type, model)
    return payload


def build_gemini_payload(
    *,
    prompt: str,
    request_type: str,
    settings: AIRequestSettings | None = None,
    max_tokens: int = 4096,
    legacy_setting_instructions: list[str] | None = None,
    custom_ai_wishes: str | None = None,
) -> dict[str, Any]:
    """Build a Gemini generateContent payload."""
    full_prompt = build_prompt_with_settings(
        prompt,
        request_type=request_type,
        settings=settings,
        legacy_setting_instructions=legacy_setting_instructions,
        custom_ai_wishes=custom_ai_wishes,
    )
    generation_config: dict[str, Any] = {
        "temperature": temperature_for_settings(settings),
        "maxOutputTokens": max_tokens,
    }
    if settings and settings.response_format == "json":
        generation_config["responseMimeType"] = "application/json"
    return {
        "contents": [{"parts": [{"text": full_prompt}]}],
        "generationConfig": generation_config,
    }
