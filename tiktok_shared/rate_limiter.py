#!/usr/bin/env python3
"""Centralized Rate-Limit, Attempt-Limit Cooldown & Duplicate Submission Protection."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import json
from pathlib import Path
import random
import threading
import time
from typing import Any, Callable, Deque, Dict, Optional, Set, Tuple

try:
    from .circuit_breaker import CircuitBreaker
    from .config import shared_config
    from .structured_logger import mask_destination, structured_logger
    from .telemetry import telemetry
except ImportError:
    from circuit_breaker import CircuitBreaker
    from config import shared_config
    from structured_logger import mask_destination, structured_logger
    from telemetry import telemetry


class AttemptLimitReachedError(RuntimeError):
    """Raised when TikTok reports an attempt limit; MUST NEVER trigger automatic retries."""


class AccessRestrictedError(RuntimeError):
    """Raised on HTTP 403 or explicit restriction requiring immediate halt and manual handoff."""


class DuplicateSubmissionError(RuntimeError):
    """Raised when attempting to submit a duplicate verification request for a session/destination."""


class QuotaExceededError(RuntimeError):
    """Raised when per-account or per-destination sliding-window quota is reached."""


class CircuitBreakerOpenError(RuntimeError):
    """Raised when circuit breaker is OPEN."""


class RetryableNetworkError(RuntimeError):
    """Raised ONLY for permitted transient network / HTTP 429 / 503 / 5xx conditions."""

    def __init__(self, status_code: Optional[int], message: str = "", retry_after_sec: Optional[float] = None):
        super().__init__(message or f"Transient error (status={status_code})")
        self.status_code = status_code
        self.retry_after_sec = retry_after_sec


def hash_key(value: str) -> str:
    """Produces an irreversible SHA-256 key prefix so raw phones/emails are never persisted in cooldowns."""
    return hashlib.sha256((value or "").strip().lower().encode("utf-8")).hexdigest()[:16]


def parse_retry_after(header_value: Optional[str], max_cap_sec: float = 600.0) -> Optional[float]:
    if not header_value:
        return None
    raw = str(header_value).strip()
    if not raw:
        return None
    try:
        return max(0.0, min(max_cap_sec, float(raw)))
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        delta = (dt - datetime.now(timezone.utc)).total_seconds()
        return max(0.0, min(max_cap_sec, delta))
    except Exception:
        return None


def compute_backoff_delay(
    attempt: int,
    base_sec: float = 1.0,
    max_sec: float = 30.0,
    jitter_ratio: float = 0.25,
    retry_after_sec: Optional[float] = None,
) -> float:
    exp = min(max_sec, base_sec * (2 ** max(0, attempt)))
    jitter = random.uniform(0.0, exp * max(0.0, jitter_ratio))
    computed = min(max_sec, exp + jitter)
    if retry_after_sec is not None:
        return min(max_sec, max(retry_after_sec, computed))
    return computed


class PersistentCooldownStore:
    """Persists restriction cooldown deadlines using hashed keys (zero PII saved)."""

    def __init__(self, filepath: Optional[Path] = None):
        self.filepath = Path(filepath) if filepath else (shared_config.data_dir / "cooldown_state.json")
        self._lock = threading.Lock()
        self.filepath.parent.mkdir(parents=True, exist_ok=True)

    def _load(self) -> Dict[str, float]:
        if not self.filepath.is_file():
            return {}
        try:
            data = json.loads(self.filepath.read_text(encoding="utf-8"))
            return {str(k): float(v) for k, v in data.items()} if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save(self, payload: Dict[str, float]) -> None:
        now = time.time()
        pruned = {k: v for k, v in payload.items() if v > now}
        tmp = self.filepath.with_suffix(".tmp")
        tmp.write_text(json.dumps(pruned, indent=2), encoding="utf-8")
        tmp.replace(self.filepath)

    def set_cooldown(self, key: str, duration_sec: float) -> float:
        until = time.time() + max(1.0, duration_sec)
        with self._lock:
            data = self._load()
            data[key] = max(data.get(key, 0.0), until)
            self._save(data)
        return until

    def get_remaining(self, key: str) -> float:
        now = time.time()
        with self._lock:
            data = self._load()
            exp = data.get(key, 0.0)
            return max(0.0, exp - now)

    def clear(self) -> None:
        with self._lock:
            if self.filepath.is_file():
                self.filepath.unlink()


@dataclass
class RateLimitPolicy:
    max_transient_retries: int = 2
    base_backoff_sec: float = 1.0
    max_backoff_sec: float = 30.0
    account_quota_per_hour: int = shared_config.account_quota_per_hour
    destination_quota_per_hour: int = shared_config.dest_quota_per_hour
    attempt_cooldown_sec: float = shared_config.attempt_cooldown_sec
    circuit_threshold: int = shared_config.circuit_threshold
    circuit_reset_sec: float = shared_config.circuit_reset_sec


class SharedRateLimiter:
    """Unified rate limiter enforcing quotas, duplicate guards, cooldowns, and circuit breakers."""

    def __init__(self, policy: Optional[RateLimitPolicy] = None, cooldown_store: Optional[PersistentCooldownStore] = None):
        self.policy = policy or RateLimitPolicy()
        self.cooldowns = cooldown_store or PersistentCooldownStore()
        self._lock = threading.Lock()
        self._acct_windows: Dict[str, Deque[float]] = {}
        self._dest_windows: Dict[str, Deque[float]] = {}
        self._inflight: Set[Tuple[str, str]] = set()
        self._submitted: Set[Tuple[str, str]] = set()
        self._breakers: Dict[str, CircuitBreaker] = {}

    def get_breaker(self, endpoint: str) -> CircuitBreaker:
        with self._lock:
            if endpoint not in self._breakers:
                self._breakers[endpoint] = CircuitBreaker(
                    name=endpoint,
                    failure_threshold=self.policy.circuit_threshold,
                    reset_timeout_sec=self.policy.circuit_reset_sec,
                )
            return self._breakers[endpoint]

    def _prune(self, dq: Deque[float], now: float, window_sec: float = 3600.0) -> None:
        cutoff = now - window_sec
        while dq and dq[0] <= cutoff:
            dq.popleft()

    def record_restriction(
        self,
        destination: str,
        account_key: str = "",
        endpoint: str = "tiktok_verification",
        cooldown_sec: Optional[float] = None,
        reason: str = "Restriction reported by server",
    ) -> None:
        """Immediately opens circuit breaker and persists cooldowns; NEVER retries."""
        cd = cooldown_sec if cooldown_sec is not None else self.policy.attempt_cooldown_sec
        if destination:
            self.cooldowns.set_cooldown(f"dest:{hash_key(destination)}", cd)
        if account_key:
            self.cooldowns.set_cooldown(f"acct:{hash_key(account_key)}", cd)
        self.cooldowns.set_cooldown(f"ep:{endpoint}", min(cd, 900.0))
        self.get_breaker(endpoint).trip_open(reason)
        telemetry.record_attempt_limit()
        structured_logger.emit(
            "restriction_lockout_recorded",
            level="ERROR",
            message=reason,
            destination=destination,
            endpoint=endpoint,
            cooldown_sec=cd,
        )

    def acquire_submission_slot(
        self,
        session_id: str,
        account_key: str,
        destination: str,
        endpoint: str = "tiktok_verification",
    ) -> None:
        dest_h = hash_key(destination)
        acct_h = hash_key(account_key or destination)
        pair = (session_id, dest_h)
        now = time.time()

        breaker = self.get_breaker(endpoint)
        if not breaker.allow_request():
            raise CircuitBreakerOpenError(f"Circuit breaker OPEN for '{endpoint}'; requests halted.")

        for ckey in (f"dest:{dest_h}", f"acct:{acct_h}", f"ep:{endpoint}"):
            rem = self.cooldowns.get_remaining(ckey)
            if rem > 0:
                raise AttemptLimitReachedError(
                    f"Active restriction cooldown ({rem:.1f}s remaining for {mask_destination(destination)}). "
                    "Use TikTok's manual signup after cooldown expires."
                )

        with self._lock:
            if pair in self._inflight or pair in self._submitted:
                raise DuplicateSubmissionError(
                    f"Duplicate verification submission blocked for session '{session_id}' ({mask_destination(destination)})."
                )

            dest_dq = self._dest_windows.setdefault(dest_h, deque())
            self._prune(dest_dq, now)
            if len(dest_dq) >= self.policy.destination_quota_per_hour:
                raise QuotaExceededError(
                    f"Hourly destination quota ({self.policy.destination_quota_per_hour}/h) reached for {mask_destination(destination)}."
                )

            acct_dq = self._acct_windows.setdefault(acct_h, deque())
            self._prune(acct_dq, now)
            if len(acct_dq) >= self.policy.account_quota_per_hour:
                raise QuotaExceededError(
                    f"Hourly account quota ({self.policy.account_quota_per_hour}/h) reached."
                )

            dest_dq.append(now)
            acct_dq.append(now)
            self._inflight.add(pair)

    def release_submission_slot(self, session_id: str, destination: str, committed: bool = True) -> None:
        pair = (session_id, hash_key(destination))
        with self._lock:
            self._inflight.discard(pair)
            if committed:
                self._submitted.add(pair)

    def execute_transient(
        self,
        endpoint: str,
        fn: Callable[[], Any],
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> Any:
        """Executes permitted transient operations (never signup attempt-limit retries)."""
        breaker = self.get_breaker(endpoint)
        if not breaker.allow_request():
            raise CircuitBreakerOpenError(f"Circuit breaker OPEN for '{endpoint}'")

        last_exc: Optional[Exception] = None
        for attempt in range(self.policy.max_transient_retries + 1):
            try:
                res = fn()
                breaker.record_success()
                return res
            except (AttemptLimitReachedError, AccessRestrictedError) as hard_err:
                breaker.trip_open(str(hard_err))
                raise
            except RetryableNetworkError as r_err:
                breaker.record_failure(str(r_err))
                if r_err.status_code == 429:
                    cd = r_err.retry_after_sec if r_err.retry_after_sec is not None else self.policy.attempt_cooldown_sec
                    self.cooldowns.set_cooldown(f"ep:{endpoint}", cd)
                    structured_logger.emit(
                        "rate_limit_cooldown_entered",
                        level="WARNING",
                        message=f"HTTP 429 on {endpoint}; entering {cd:.1f}s cooldown without retry loop",
                        endpoint=endpoint,
                        status_code=429,
                        retry_after_sec=r_err.retry_after_sec,
                    )
                    raise
                last_exc = r_err
                if attempt < self.policy.max_transient_retries:
                    wait_s = compute_backoff_delay(
                        attempt,
                        base_sec=self.policy.base_backoff_sec,
                        max_sec=self.policy.max_backoff_sec,
                        retry_after_sec=r_err.retry_after_sec,
                    )
                    structured_logger.emit(
                        "rate_limit_backoff",
                        level="WARNING",
                        message=f"Waiting {wait_s:.2f}s after transient HTTP {r_err.status_code}",
                        endpoint=endpoint,
                        attempt=attempt + 1,
                        status_code=r_err.status_code,
                        retry_after_sec=r_err.retry_after_sec,
                    )
                    sleep_fn(wait_s)
                    continue
                raise
            except Exception as exc:
                breaker.record_failure(str(exc))
                raise
        if last_exc:
            raise last_exc
