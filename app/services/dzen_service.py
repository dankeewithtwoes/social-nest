"""Dzen publishing adapter."""

from __future__ import annotations

import hashlib
from typing import Any


def is_mock() -> bool:
    """Return whether Dzen publishing is running in mock mode."""
    return True


async def verify_token(token: str) -> dict[str, Any]:
    """Verify a Dzen token and return channel metadata."""
    digest = hashlib.blake2s(token.encode(), digest_size=8).hexdigest()[:8]
    return {"id": f"dzen-{digest}", "name": "Dzen Channel"}


async def publish_article(token: str, content: str) -> dict[str, Any]:
    """Publish an article-like post to Dzen."""
    digest = hashlib.blake2s(f"{token}:{content}".encode(), digest_size=8).hexdigest()[:12]
    return {"id": f"dzen-post-{digest}", "status": "published"}
