#!/usr/bin/env python3
"""Safe Recovery & Retry Controller separating recoverable infra errors from platform restrictions."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict, Optional

try:
    from .error_classifier import ClassifiedError
    from .rate_limiter import SharedRateLimiter, compute_backoff_delay
    from .structured_logger import structured_logger
except ImportError:
    from error_classifier import ClassifiedError
    from rate_limiter import SharedRateLimiter, compute_backoff_delay
    from structured_logger import structured_logger

RECOVERABLE_INFRA_CATEGORIES = frozenset({
    "DNS_FAILURE",
    "PROXY_CONNECTION_FAILURE",
    "BROWSER_INITIALIZATION",
    "NAVIGATION_TIMEOUT",
})

NON_RETRYABLE_RESTRICTION_CATEGORIES = frozenset({
    "HTTP_RATE_LIMIT",
    "HTTP_FORBIDDEN",
    "PLATFORM_ATTEMPT_LIMIT",
    "PLATFORM_APPLICATION_ERROR",
    "PROXY_AUTH_FAILURE",
    "BROWSER_DISCONNECTED",
    "CAPTCHA_REQUIRED",
    "VERIFICATION_REQUIRED",
    "CLIENT_VALIDATION",
    "UNKNOWN_PLATFORM_ERROR",
})


@dataclass
class RecoveryDecision:
    """Deterministic outcome from evaluating a ClassifiedError against safety policy."""

    category: str
    should_retry: bool
    hard_stop: bool
    enter_cooldown: bool
    cooldown_sec: float = 0.0
    backoff_sec: float = 0.0
    target_state: str = "FAILED"
    reason: str = ""
    recommended_action: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class SafeRecoveryController:
    """Centralizes retry eligibility, HTTP 429 Retry-After cooldowns, and Error-7 hard stops."""

    def __init__(self, rate_limiter: Optional[SharedRateLimiter] = None, max_infra_retries: int = 2):
        self.rate_limiter = rate_limiter or SharedRateLimiter()
        self.max_infra_retries = max(0, int(max_infra_retries))

    def evaluate(
        self,
        classified: ClassifiedError,
        *,
        attempt: int = 0,
        retry_after_sec: Optional[float] = None,
        pre_submission: bool = True,
        ambiguous_outcome: bool = False,
        endpoint: str = "tiktok_signup",
        destination: str = "",
        account_key: str = "",
    ) -> RecoveryDecision:
        cat = classified.category

        # Rule 1: Never automatically repeat an operation whose previous submission outcome is ambiguous.
        if ambiguous_outcome:
            structured_logger.emit(
                "recovery_ambiguous_halt",
                level="WARNING",
                message="Halting automatic retry because previous submission outcome is ambiguous",
                category=cat,
                endpoint=endpoint,
            )
            return RecoveryDecision(
                category=cat,
                should_retry=False,
                hard_stop=True,
                enter_cooldown=False,
                target_state="FAILED",
                reason="Ambiguous outcome; automatic resubmission forbidden.",
                recommended_action="Verify status manually before initiating a fresh operation.",
            )

        # Rule 2: HTTP 429 -> parse Retry-After, enter cooldown, NEVER create a retry loop.
        if cat == "HTTP_RATE_LIMIT":
            cd = float(retry_after_sec) if retry_after_sec is not None else self.rate_limiter.policy.attempt_cooldown_sec
            self.rate_limiter.record_restriction(
                destination=destination,
                account_key=account_key,
                endpoint=endpoint,
                cooldown_sec=cd,
                reason=classified.detail or "HTTP 429 Rate Limit",
            )
            return RecoveryDecision(
                category=cat,
                should_retry=False,
                hard_stop=True,
                enter_cooldown=True,
                cooldown_sec=cd,
                target_state="RATE_LIMITED",
                reason=f"HTTP 429 rate limited; entered {cd:.1f}s cooldown without retrying.",
                recommended_action=classified.recommended_action,
            )

        # Rule 3: Platform Error 7, Attempt Limits, HTTP 403 -> Immediate RESTRICTED hard stop.
        if cat in ("PLATFORM_APPLICATION_ERROR", "PLATFORM_ATTEMPT_LIMIT", "HTTP_FORBIDDEN"):
            cd = self.rate_limiter.policy.attempt_cooldown_sec
            self.rate_limiter.record_restriction(
                destination=destination,
                account_key=account_key,
                endpoint=endpoint,
                cooldown_sec=cd,
                reason=classified.detail or cat,
            )
            return RecoveryDecision(
                category=cat,
                should_retry=False,
                hard_stop=True,
                enter_cooldown=True,
                cooldown_sec=cd,
                target_state="RESTRICTED",
                reason=classified.detail or f"Hard stop on {cat}.",
                recommended_action=classified.recommended_action,
            )

        # Rule 4: User-action checkpoints (CAPTCHA / OTP verification) -> halt automated progression.
        if cat in ("CAPTCHA_REQUIRED", "VERIFICATION_REQUIRED"):
            return RecoveryDecision(
                category=cat,
                should_retry=False,
                hard_stop=(cat == "CAPTCHA_REQUIRED"),
                enter_cooldown=False,
                target_state="VERIFICATION_REQUIRED",
                reason=classified.detail or f"Awaiting permitted user action ({cat}).",
                recommended_action=classified.recommended_action,
            )

        # Rule 5: Non-retryable infra/client errors (407 auth, browser disconnect, client validation).
        if cat in ("PROXY_AUTH_FAILURE", "BROWSER_DISCONNECTED", "CLIENT_VALIDATION", "UNKNOWN_PLATFORM_ERROR"):
            return RecoveryDecision(
                category=cat,
                should_retry=False,
                hard_stop=True,
                enter_cooldown=False,
                target_state="FAILED",
                reason=classified.detail or cat,
                recommended_action=classified.recommended_action,
            )

        # Rule 6: Recoverable infra errors ONLY before submission and within retry budget.
        if cat in RECOVERABLE_INFRA_CATEGORIES and pre_submission and attempt < self.max_infra_retries:
            backoff = compute_backoff_delay(
                attempt,
                base_sec=self.rate_limiter.policy.base_backoff_sec,
                max_sec=self.rate_limiter.policy.max_backoff_sec,
                retry_after_sec=retry_after_sec,
            )
            return RecoveryDecision(
                category=cat,
                should_retry=True,
                hard_stop=False,
                enter_cooldown=False,
                backoff_sec=backoff,
                target_state="INITIALIZED",
                reason=f"Transient infra failure ({cat}); permitted retry {attempt + 1}/{self.max_infra_retries}.",
                recommended_action=classified.recommended_action,
            )

        return RecoveryDecision(
            category=cat,
            should_retry=False,
            hard_stop=True,
            enter_cooldown=False,
            target_state="FAILED",
            reason=classified.detail or f"Retry budget exhausted or post-submission error ({cat}).",
            recommended_action=classified.recommended_action,
        )
