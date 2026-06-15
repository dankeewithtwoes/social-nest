"""Custom application exceptions."""

from __future__ import annotations

from typing import Any


class SocialNestError(Exception):
    """Base application error."""

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.details = details or {}


class NotFoundError(SocialNestError):
    """Requested resource was not found."""

    def __init__(self, resource: str, identifier: str | None = None) -> None:
        msg = f"{resource} not found"
        if identifier:
            msg = f"{resource} '{identifier}' not found"
        super().__init__(msg, code="not_found")


class PermissionDeniedError(SocialNestError):
    """User does not have permission to perform this action."""

    def __init__(self, message: str = "Permission denied") -> None:
        super().__init__(message, code="permission_denied")


class ValidationError(SocialNestError):
    """Input validation failed."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="validation_error")


class ExternalServiceError(SocialNestError):
    """External API call failed."""

    def __init__(self, service: str, message: str) -> None:
        super().__init__(f"{service} error: {message}", code="external_service_error")


class AIAPIError(SocialNestError):
    """External AI provider returned an unsuccessful response."""

    def __init__(
        self,
        provider: str,
        message: str,
        *,
        status_code: int | None = None,
        code: str = "ai_api_error",
    ) -> None:
        details: dict[str, Any] = {"provider": provider}
        if status_code is not None:
            details["status_code"] = status_code
        super().__init__(f"{provider} AI API error: {message}", code=code, details=details)
        self.provider = provider
        self.status_code = status_code


class AIRateLimitError(AIAPIError):
    """External AI provider rate limited the request."""

    def __init__(self, provider: str, *, status_code: int = 429) -> None:
        super().__init__(
            provider,
            "rate limit exceeded",
            status_code=status_code,
            code="rate_limit_error",
        )


class AIAuthenticationError(AIAPIError):
    """External AI provider rejected credentials."""

    def __init__(self, provider: str, *, status_code: int) -> None:
        super().__init__(
            provider,
            "authentication failed",
            status_code=status_code,
            code="auth_error",
        )


class AINetworkError(SocialNestError):
    """External AI provider could not be reached."""

    def __init__(self, provider: str, message: str) -> None:
        super().__init__(
            f"{provider} AI network error: {message}",
            code="network_error",
            details={"provider": provider},
        )
        self.provider = provider
