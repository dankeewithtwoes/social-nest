"""Shared async HTTP client with connection pooling."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

# Shared client with reasonable pool limits to avoid socket exhaustion under load.
_limits = httpx.Limits(max_connections=100, max_keepalive_connections=20)
_shared_client: httpx.AsyncClient | None = None


def get_http_client() -> httpx.AsyncClient:
    """Return the shared async HTTP client.

    Creates the client lazily on first call.  The same instance is reused
    across the whole application so that HTTP connections are pooled.
    """
    global _shared_client  # noqa: PLW0603
    if _shared_client is None:
        _shared_client = httpx.AsyncClient(
            limits=_limits,
            timeout=httpx.Timeout(settings.n8n_request_timeout_sec, connect=10.0),
            headers={"User-Agent": f"SocialNest/{settings.debug}"},
        )
        logger.debug("Created shared HTTP client")
    return _shared_client


async def close_http_client() -> None:
    """Close the shared client.  Call this during application shutdown."""
    global _shared_client  # noqa: PLW0603
    if _shared_client is not None:
        await _shared_client.aclose()
        _shared_client = None
        logger.debug("Closed shared HTTP client")


class HttpClientContext:
    """Async context manager for cases that need a dedicated client instance."""

    def __init__(self, **kwargs: Any) -> None:
        self._client = httpx.AsyncClient(limits=_limits, **kwargs)

    async def __aenter__(self) -> httpx.AsyncClient:
        return self._client

    async def __aexit__(self, *args: Any) -> None:
        await self._client.aclose()
