"""Shared exception hierarchy."""

from __future__ import annotations


class EditorialError(Exception):
    """Base class for all project errors."""


class ConfigError(EditorialError):
    """Invalid or missing configuration."""


class LockHeldError(EditorialError):
    """Another run currently holds the pipeline lock."""


class CollectorError(EditorialError):
    """A source could not be collected."""


class AIProviderError(EditorialError):
    """Base class for AI provider failures."""

    retryable: bool = False

    def __init__(self, message: str, *, provider: str = "", status: int | None = None):
        super().__init__(message)
        self.provider = provider
        self.status = status


class AIQuotaExceeded(AIProviderError):
    """Provider quota or rate limit exhausted."""

    def __init__(
        self,
        message: str,
        *,
        provider: str = "",
        status: int | None = 429,
        retry_after: float | None = None,
        daily: bool = False,
    ):
        super().__init__(message, provider=provider, status=status)
        self.retry_after = retry_after
        self.daily = daily


class AITransientError(AIProviderError):
    """Temporary provider failure (5xx, overload, network)."""

    retryable = True


class AIAuthError(AIProviderError):
    """Invalid credentials or permission problem."""


class AIBadRequest(AIProviderError):
    """Request rejected by the provider (4xx other than auth/quota)."""


class AIContentBlocked(AIProviderError):
    """Provider refused to generate content (safety, recitation, refusal)."""


class AIOutputTruncated(AIProviderError):
    """Output hit max token limit before completion."""


class AIInvalidOutput(AIProviderError):
    """Model output could not be parsed or validated."""


class NoProviderAvailable(AIProviderError):
    """No AI provider is eligible (no keys, cost policy, or all quotas exhausted)."""


class CostPolicyViolation(AIProviderError):
    """Request would use a provider that is not on the Gemini free tier."""
