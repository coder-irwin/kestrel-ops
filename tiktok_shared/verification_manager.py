#!/usr/bin/env python3
"""Unified Verification Workflows (Phone & Email) with Deterministic State Machine.

State Machine:
  IDLE -> VALIDATING -> SUBMISSION_RECORDED -> SUCCESS | REJECTED | RESTRICTED
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import re
import secrets
from typing import Any, Callable, Dict, List, Optional, Set

try:
    from .error_classifier import classify_failure, classify_verification_outcome
    from .rate_limiter import (
        AccessRestrictedError,
        AttemptLimitReachedError,
        CircuitBreakerOpenError,
        DuplicateSubmissionError,
        QuotaExceededError,
        SharedRateLimiter,
    )
    from .structured_logger import mask_destination, structured_logger
    from .telemetry import telemetry
except ImportError:
    from error_classifier import classify_failure, classify_verification_outcome
    from rate_limiter import (
        AccessRestrictedError,
        AttemptLimitReachedError,
        CircuitBreakerOpenError,
        DuplicateSubmissionError,
        QuotaExceededError,
        SharedRateLimiter,
    )
    from structured_logger import mask_destination, structured_logger
    from telemetry import telemetry

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")


class InvalidStateTransitionError(RuntimeError):
    """Raised on any illegal or unvalidated state transition in SignupStateMachine."""


class SignupState(str, Enum):
    """Deterministic 13-state signup lifecycle model."""

    INITIALIZED = "INITIALIZED"
    INPUT_VALIDATION = "INPUT_VALIDATION"
    BROWSER_READY = "BROWSER_READY"
    SIGNUP_PAGE_READY = "SIGNUP_PAGE_READY"
    USER_INPUT_READY = "USER_INPUT_READY"
    SUBMISSION_PENDING = "SUBMISSION_PENDING"
    PLATFORM_RESPONSE_RECEIVED = "PLATFORM_RESPONSE_RECEIVED"
    VERIFICATION_REQUIRED = "VERIFICATION_REQUIRED"
    SUCCESS_CONFIRMED = "SUCCESS_CONFIRMED"
    RATE_LIMITED = "RATE_LIMITED"
    RESTRICTED = "RESTRICTED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


TERMINAL_SIGNUP_STATES: Set[SignupState] = {
    SignupState.SUCCESS_CONFIRMED,
    SignupState.RATE_LIMITED,
    SignupState.RESTRICTED,
    SignupState.FAILED,
    SignupState.CANCELLED,
}

ALLOWED_SIGNUP_TRANSITIONS: Dict[SignupState, Set[SignupState]] = {
    SignupState.INITIALIZED: {
        SignupState.INPUT_VALIDATION,
        SignupState.BROWSER_READY,
        SignupState.FAILED,
        SignupState.CANCELLED,
    },
    SignupState.INPUT_VALIDATION: {
        SignupState.BROWSER_READY,
        SignupState.USER_INPUT_READY,
        SignupState.FAILED,
        SignupState.CANCELLED,
    },
    SignupState.BROWSER_READY: {
        SignupState.SIGNUP_PAGE_READY,
        SignupState.FAILED,
        SignupState.CANCELLED,
    },
    SignupState.SIGNUP_PAGE_READY: {
        SignupState.USER_INPUT_READY,
        SignupState.VERIFICATION_REQUIRED,
        SignupState.RATE_LIMITED,
        SignupState.RESTRICTED,
        SignupState.FAILED,
        SignupState.CANCELLED,
    },
    SignupState.USER_INPUT_READY: {
        SignupState.SUBMISSION_PENDING,
        SignupState.VERIFICATION_REQUIRED,
        SignupState.RESTRICTED,
        SignupState.FAILED,
        SignupState.CANCELLED,
    },
    SignupState.SUBMISSION_PENDING: {
        SignupState.PLATFORM_RESPONSE_RECEIVED,
        SignupState.RATE_LIMITED,
        SignupState.RESTRICTED,
        SignupState.FAILED,
        SignupState.CANCELLED,
    },
    SignupState.PLATFORM_RESPONSE_RECEIVED: {
        SignupState.VERIFICATION_REQUIRED,
        SignupState.SUCCESS_CONFIRMED,
        SignupState.RATE_LIMITED,
        SignupState.RESTRICTED,
        SignupState.FAILED,
    },
    SignupState.VERIFICATION_REQUIRED: {
        SignupState.SUCCESS_CONFIRMED,
        SignupState.RATE_LIMITED,
        SignupState.RESTRICTED,
        SignupState.FAILED,
        SignupState.CANCELLED,
    },
    SignupState.SUCCESS_CONFIRMED: set(),
    SignupState.RATE_LIMITED: set(),
    SignupState.RESTRICTED: set(),
    SignupState.FAILED: set(),
    SignupState.CANCELLED: set(),
}


class SignupStateMachine:
    """Enforces validated state transitions, idempotency, and browser-disconnect safety."""

    def __init__(self, workflow_name: str = "signup", operation_correlation_id: Optional[str] = None):
        self.workflow_name = workflow_name
        self.operation_correlation_id = operation_correlation_id or f"op-{secrets.token_hex(6)}"
        self.state: SignupState = SignupState.INITIALIZED
        self.history: List[Dict[str, str]] = []
        self._submitted_keys: Set[str] = set()

    def transition(self, target: SignupState, *, reason: str = "", category: str = "") -> SignupState:
        allowed = ALLOWED_SIGNUP_TRANSITIONS.get(self.state, set())
        if target not in allowed:
            raise InvalidStateTransitionError(
                f"[{self.operation_correlation_id}] Illegal transition {self.state.value} -> {target.value}"
            )
        prev = self.state
        self.state = target
        self.history.append({"from": prev.value, "to": target.value, "category": category, "reason": reason[:140]})
        telemetry.record_verification_state(self.workflow_name, target.value, outcome=category or reason)
        structured_logger.emit(
            "signup_state_transition",
            message=f"{self.workflow_name} [{self.operation_correlation_id}]: {prev.value} -> {target.value}",
            workflow=self.workflow_name,
            operation_correlation_id=self.operation_correlation_id,
            from_state=prev.value,
            to_state=target.value,
            category=category,
        )
        return self.state

    def register_submission_key(self, idempotency_key: str) -> None:
        if idempotency_key in self._submitted_keys:
            raise DuplicateSubmissionError(
                f"Duplicate action blocked for operation {self.operation_correlation_id}"
            )
        self._submitted_keys.add(idempotency_key)

    def on_browser_disconnected(self, detail: str = "Browser disconnected unexpectedly") -> SignupState:
        if self.state == SignupState.SUCCESS_CONFIRMED:
            # Never leave a disconnected mid-operation session marked as confirmed success.
            self.state = SignupState.FAILED
            return self.state
        if self.state not in TERMINAL_SIGNUP_STATES:
            return self.transition(SignupState.FAILED, reason=detail, category="BROWSER_DISCONNECTED")
        return self.state

    def on_ambiguous_result(self, detail: str = "Ambiguous submission outcome") -> SignupState:
        if self.state not in TERMINAL_SIGNUP_STATES:
            return self.transition(SignupState.FAILED, reason=detail, category="UNKNOWN_PLATFORM_ERROR")
        return self.state


class VerificationState(str, Enum):
    IDLE = "IDLE"
    VALIDATING = "VALIDATING"
    SUBMISSION_RECORDED = "SUBMISSION_RECORDED"
    SUCCESS = "SUCCESS"
    REJECTED = "REJECTED"
    RESTRICTED = "RESTRICTED"


@dataclass
class VerificationResult:
    workflow: str
    state: VerificationState
    outcome: str
    destination_masked: str
    status_code: Optional[int] = None
    error_code: Optional[Any] = None
    retry_after_sec: Optional[float] = None
    manual_handoff_required: bool = False
    reason: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)


class BaseVerificationWorkflow:
    """Shared state machine & guardrails for phone and email verification flows."""

    workflow_name = "base"

    def __init__(self, rate_limiter: Optional[SharedRateLimiter] = None):
        self.rate_limiter = rate_limiter or SharedRateLimiter()
        self.state = VerificationState.IDLE
        self.state_machine = SignupStateMachine(workflow_name=self.workflow_name)

    def _transition(self, new_state: VerificationState, outcome: str = "") -> None:
        self.state = new_state
        telemetry.record_verification_state(self.workflow_name, new_state.value, outcome=outcome)
        structured_logger.emit(
            "verification_state_change",
            message=f"{self.workflow_name}: -> {new_state.value}",
            workflow=self.workflow_name,
            state=new_state.value,
            outcome=outcome,
        )

    def validate_destination(self, destination: str) -> Dict[str, Any]:
        raise NotImplementedError

    def run_submission(
        self,
        session_id: str,
        account_key: str,
        destination: str,
        submit_fn: Callable[[], Dict[str, Any]],
        endpoint: str = "tiktok_verification",
    ) -> VerificationResult:
        """Executes single-attempt submission guarded by state machine & rate limiter."""
        if self.state == VerificationState.RESTRICTED:
            return VerificationResult(
                workflow=self.workflow_name,
                state=VerificationState.RESTRICTED,
                outcome="PREVIOUSLY_RESTRICTED",
                destination_masked=mask_destination(destination),
                manual_handoff_required=True,
                reason="Workflow already RESTRICTED; refusing automated retry.",
            )

        self._transition(VerificationState.VALIDATING)
        try:
            dest_meta = self.validate_destination(destination)
        except ValueError as val_err:
            self._transition(VerificationState.REJECTED, outcome="CLIENT_VALIDATION_ERROR")
            return VerificationResult(
                workflow=self.workflow_name,
                state=VerificationState.REJECTED,
                outcome="CLIENT_VALIDATION_ERROR",
                destination_masked=mask_destination(destination),
                reason=str(val_err),
            )

        try:
            self.rate_limiter.acquire_submission_slot(
                session_id=session_id,
                account_key=account_key,
                destination=destination,
                endpoint=endpoint,
            )
        except (AttemptLimitReachedError, AccessRestrictedError, CircuitBreakerOpenError, DuplicateSubmissionError, QuotaExceededError) as guard_err:
            self._transition(VerificationState.RESTRICTED, outcome="GUARD_HALT")
            return VerificationResult(
                workflow=self.workflow_name,
                state=VerificationState.RESTRICTED,
                outcome="GUARD_HALT",
                destination_masked=mask_destination(destination),
                manual_handoff_required=True,
                reason=str(guard_err),
                metadata=dest_meta,
            )

        committed = False
        try:
            self._transition(VerificationState.SUBMISSION_RECORDED)
            raw = submit_fn() or {}
            committed = True
            status_code = raw.get("status_code")
            error_code = raw.get("error_code")
            msg = raw.get("message", "")
            ra_sec = raw.get("retry_after_sec")
            outcome = raw.get("outcome") or classify_verification_outcome(status_code, msg, error_code)

            if outcome in ("APP_ATTEMPT_LIMIT", "HTTP_429_RATE_LIMIT", "HTTP_403_RESTRICTED"):
                cooldown = ra_sec or self.rate_limiter.policy.attempt_cooldown_sec
                self.rate_limiter.record_restriction(
                    destination=destination,
                    account_key=account_key,
                    endpoint=endpoint,
                    cooldown_sec=cooldown,
                    reason=msg or f"Restricted outcome: {outcome}",
                )
                self._transition(VerificationState.RESTRICTED, outcome=outcome)
                return VerificationResult(
                    workflow=self.workflow_name,
                    state=VerificationState.RESTRICTED,
                    outcome=outcome,
                    destination_masked=mask_destination(destination),
                    status_code=status_code,
                    error_code=error_code,
                    retry_after_sec=ra_sec,
                    manual_handoff_required=True,
                    reason=msg or f"Restricted ({outcome}). Use manual verification after cooldown.",
                    metadata=dest_meta,
                )

            if outcome in ("HTTP_OK", "SUBMITTED_WAITING_OTP", "CAPTCHA_REQUIRED"):
                self.rate_limiter.get_breaker(endpoint).record_success()
                self._transition(VerificationState.SUCCESS, outcome=outcome)
                return VerificationResult(
                    workflow=self.workflow_name,
                    state=VerificationState.SUCCESS,
                    outcome=outcome,
                    destination_masked=mask_destination(destination),
                    status_code=status_code,
                    manual_handoff_required=(outcome == "CAPTCHA_REQUIRED"),
                    reason=msg or "Submission accepted.",
                    metadata=dest_meta,
                )

            self.rate_limiter.get_breaker(endpoint).record_failure(msg or outcome)
            self._transition(VerificationState.REJECTED, outcome=outcome)
            return VerificationResult(
                workflow=self.workflow_name,
                state=VerificationState.REJECTED,
                outcome=outcome,
                destination_masked=mask_destination(destination),
                status_code=status_code,
                error_code=error_code,
                retry_after_sec=ra_sec,
                reason=msg or f"Submission rejected ({outcome}).",
                metadata=dest_meta,
            )
        finally:
            self.rate_limiter.release_submission_slot(session_id, destination, committed=committed)


class PhoneVerificationWorkflow(BaseVerificationWorkflow):
    """Independent phone verification workflow."""

    workflow_name = "phone_verification"

    def validate_destination(self, destination: str) -> Dict[str, Any]:
        digits = "".join(ch for ch in (destination or "") if ch.isdigit())
        if len(digits) < 7 or len(digits) > 15:
            raise ValueError("Invalid phone number length (expected 7-15 digits).")
        local_us = digits[1:] if digits.startswith("1") and len(digits) == 11 else digits
        return {"digit_count": len(digits), "local_digits": local_us}


class EmailVerificationWorkflow(BaseVerificationWorkflow):
    """Independent email verification workflow with domain metadata tracking."""

    workflow_name = "email_verification"

    def validate_destination(self, destination: str) -> Dict[str, Any]:
        val = (destination or "").strip()
        if not _EMAIL_RE.match(val):
            raise ValueError("Invalid email address format.")
        domain = val.split("@", 1)[1].lower()
        return {"email_domain": domain}
