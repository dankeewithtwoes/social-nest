"""Resilient shared HTTP access for external AI providers."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

from app.exceptions import AIAPIError, AIAuthenticationError, AINetworkError, AIRateLimitError
from app.services.http_client import get_http_client

logger = logging.getLogger(__name__)

_TRANSIENT_STATUSES = {408, 425, 429, 500, 502, 503, 504}


def _retry_delay(attempt: int) -> float:
    """Return a bounded exponential backoff delay in seconds."""
    return min(8.0, 0.5 * (2 ** attempt))


def _error_for_response(provider: str, status_code: int) -> AIAPIError:
    """Map provider HTTP status to a stable application error."""
    if status_code == 429:
        return AIRateLimitError(provider, status_code=status_code)
    if status_code in {401, 403}:
        return AIAuthenticationError(provider, status_code=status_code)
    return AIAPIError(provider, f"HTTP {status_code}", status_code=status_code)


async def ai_request(
    *,
    provider: str,
    method: str,
    url: str,
    headers: dict[str, str] | None = None,
    json_data: Any | None = None,
    data: Any | None = None,
    params: dict[str, Any] | None = None,
    request_timeout: float | httpx.Timeout | None = None,
    max_attempts: int = 3,
) -> httpx.Response:
    """Send an AI provider request with retry/backoff and stable errors.

    Args:
        provider: Human-readable provider key for logs and error details.
        method: HTTP method, for example ``POST``.
        url: Provider endpoint.
        headers: Optional request headers. Do not pass secrets to logs.
        json_data: Optional JSON request body.
        data: Optional form/body payload.
        params: Optional query params.
        request_timeout: Optional request timeout override.
        max_attempts: Number of attempts for transient failures.

    Returns:
        The successful ``httpx.Response``.

    Raises:
        AIAuthenticationError: If provider credentials are rejected.
        AIRateLimitError: If the provider rate limit remains after retries.
        AINetworkError: If the provider cannot be reached.
        AIAPIError: For other unsuccessful provider responses.
    """
    attempts = max(1, max_attempts)
    client = get_http_client()
    last_network_error: httpx.HTTPError | None = None

    for attempt in range(attempts):
        try:
            response = await client.request(
                method.upper(),
                url,
                headers=headers,
                json=json_data,
                data=data,
                params=params,
                timeout=request_timeout,
            )
        except (httpx.TimeoutException, httpx.NetworkError, httpx.ConnectError) as exc:
            last_network_error = exc
            logger.warning(
                "AI provider network failure provider=%s attempt=%s/%s type=%s",
                provider,
                attempt + 1,
                attempts,
                type(exc).__name__,
            )
            if attempt < attempts - 1:
                await asyncio.sleep(_retry_delay(attempt))
                continue
            raise AINetworkError(provider, type(exc).__name__) from exc

        if response.status_code < 400:
            return response

        if response.status_code in {401, 403}:
            logger.warning(
                "AI provider auth failure provider=%s status=%s",
                provider,
                response.status_code,
            )
            raise _error_for_response(provider, response.status_code)

        if response.status_code in _TRANSIENT_STATUSES and attempt < attempts - 1:
            logger.warning(
                "AI provider temporary failure provider=%s status=%s attempt=%s/%s",
                provider,
                response.status_code,
                attempt + 1,
                attempts,
            )
            await asyncio.sleep(_retry_delay(attempt))
            continue

        logger.warning(
            "AI provider failed provider=%s status=%s",
            provider,
            response.status_code,
        )
        raise _error_for_response(provider, response.status_code)

    if last_network_error is not None:
        raise AINetworkError(provider, type(last_network_error).__name__) from last_network_error
    raise AIAPIError(provider, "request failed")
