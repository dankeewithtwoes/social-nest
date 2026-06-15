"""OpenRouter free model routing configuration."""

from __future__ import annotations

OPENROUTER_BEST_FREE_MODEL = "nvidia/nemotron-3-super-120b-a12b:free"
OPENROUTER_VISUAL_FREE_MODEL = OPENROUTER_BEST_FREE_MODEL

OPENROUTER_TOP_FREE_MODELS: tuple[str, ...] = (
    OPENROUTER_BEST_FREE_MODEL,
    "nex-agi/nex-n2-pro:free",
    "liquid/lfm-2.5-1.2b-instruct:free",
    "google/gemma-4-31b-it:free",
    "google/gemma-4-26b-a4b-it:free",
)


def is_free_openrouter_model(model: str) -> bool:
    """Return whether a model id is guaranteed to use OpenRouter free inference."""
    normalized = model.strip().lower()
    known_free = {item.lower() for item in OPENROUTER_TOP_FREE_MODELS}
    return normalized in known_free or normalized.endswith(":free")
