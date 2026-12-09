"""Compatibility bridge exposing `tiktok_shared.rate_limiter` & `circuit_breaker`."""
import sys
from pathlib import Path

_SHARED = str(Path(__file__).resolve().parent.parent / "tiktok_shared")
if _SHARED not in sys.path:
    sys.path.insert(0, _SHARED)

from circuit_breaker import CircuitBreaker  # noqa: E402,F401
from error_classifier import detect_attempt_limit_phrase as contains_attempt_limit_message  # noqa: E402,F401
from rate_limiter import (  # noqa: E402,F401
    AccessRestrictedError,
    AttemptLimitReachedError,
    CircuitBreakerOpenError,
    DuplicateSubmissionError,
    QuotaExceededError,
    RateLimitPolicy as GuardPolicy,
    RetryableNetworkError,
    SharedRateLimiter as VerificationRateLimiter,
    SharedRateLimiter,
    parse_retry_after,
)
