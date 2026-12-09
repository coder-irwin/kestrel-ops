#!/usr/bin/env python3
"""Rate-Limit, Retry/Backoff, Quota & Circuit-Breaker Middleware.

Provides:
  - HTTP 429 detection with full Retry-After header parsing (seconds & HTTP-date).
  - HTTP 503 & transient 5xx handling with exponential backoff + jitter.
  - HTTP 403 / access-suspension enforcement (immediate halt signal).
  - Per-account and per-endpoint sliding-window quotas.
  - Per-endpoint Circuit Breaker (CLOSED -> OPEN -> HALF_OPEN).
  - Configurable request concurrency bounds (Semaphore).
  - In-memory TTL response caching to prevent redundant duplicate calls.
  - Both synchronous (`execute_sync`) and asynchronous (`execute_async`) execution.
"""

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import random
import threading
import time
from typing import Any, Awaitable, Callable, Deque, Dict, Optional, Tuple

from core.logger import get_logger
from core.telemetry import telemetry

logger = get_logger("rate_limiter")


class AccessSuspendedError(RuntimeError):
    """Raised when provider/target indicates access is suspended and requests must stop."""


class RateLimitQuotaExceededError(RuntimeError):
    """Raised when local per-account or per-endpoint request quota is exceeded."""


class CircuitBreakerOpenError(RuntimeError):
    """Raised when a circuit breaker is currently OPEN for an endpoint."""


class RetryableHTTPError(RuntimeError):
    """Wraps retryable HTTP 429 / 503 / 5xx responses with optional Retry-After delay."""

    def __init__(self, status_code: int, message: str = "", retry_after_sec: Optional[float] = None):
        super().__init__(message or f"HTTP {status_code}")
        self.status_code = status_code
        self.retry_after_sec = retry_after_sec


def parse_retry_after(header_value: Optional[str], max_cap_sec: float = 120.0) -> Optional[float]:
    """Parses HTTP Retry-After header (integer seconds or HTTP-date) cleanly."""
    if not header_value:
        return None
    val = str(header_value).strip()
    if not val:
        return None
    try:
        secs = float(val)
        return max(0.0, min(max_cap_sec, secs))
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(val)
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
    """Computes exponential backoff with bounded jitter, honoring Retry-After up to max_sec."""
    exp_delay = min(max_sec, base_sec * (2 ** max(0, attempt)))
    jitter = random.uniform(0.0, exp_delay * max(0.0, jitter_ratio))
    computed = min(max_sec, exp_delay + jitter)
    if retry_after_sec is not None:
        return min(max_sec, max(retry_after_sec, computed))
    return computed


class CircuitBreaker:
    """Three-state circuit breaker protecting external endpoints."""

    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"

    def __init__(
        self,
        name: str,
        failure_threshold: int = 5,
        reset_timeout_sec: float = 30.0,
    ):
        self.name = name
        self.failure_threshold = max(1, failure_threshold)
        self.reset_timeout_sec = max(0.01, float(reset_timeout_sec))
        self._lock = threading.Lock()
        self._state: str = self.CLOSED
        self._failure_count: int = 0
        self._opened_at: float = 0.0

    @property
    def state(self) -> str:
        with self._lock:
            if self._state == self.OPEN and (time.time() - self._opened_at) >= self.reset_timeout_sec:
                self._state = self.HALF_OPEN
            return self._state

    def allow_request(self) -> bool:
        st = self.state
        return st in (self.CLOSED, self.HALF_OPEN)

    def record_success(self) -> None:
        with self._lock:
            self._failure_count = 0
            if self._state != self.CLOSED:
                logger.info("CircuitBreaker '%s' transitioned -> CLOSED", self.name)
            self._state = self.CLOSED

    def record_failure(self) -> None:
        with self._lock:
            self._failure_count += 1
            if self._state == self.HALF_OPEN or self._failure_count >= self.failure_threshold:
                if self._state != self.OPEN:
                    logger.warning(
                        "CircuitBreaker '%s' OPENED after %d failures (cooldown: %.1fs)",
                        self.name,
                        self._failure_count,
                        self.reset_timeout_sec,
                    )
                    telemetry.record_circuit_break(self.name)
                self._state = self.OPEN
                self._opened_at = time.time()

    def reset(self) -> None:
        with self._lock:
            self._state = self.CLOSED
            self._failure_count = 0
            self._opened_at = 0.0

    def snapshot(self) -> Dict[str, Any]:
        st = self.state
        with self._lock:
            return {
                "name": self.name,
                "state": st,
                "failure_count": self._failure_count,
                "failure_threshold": self.failure_threshold,
                "reset_timeout_sec": self.reset_timeout_sec,
            }


class SlidingWindowQuota:
    """Sliding-window rate quota tracker for per-account and per-endpoint bounds."""

    def __init__(self, window_seconds: float = 60.0):
        self.window_seconds = max(1.0, window_seconds)
        self._lock = threading.Lock()
        self._buckets: Dict[str, Deque[float]] = {}

    def check_and_consume(self, key: str, limit: int) -> Tuple[bool, float]:
        """Checks quota limit; returns (allowed, wait_seconds_if_blocked)."""
        if limit <= 0:
            return True, 0.0
        now = time.time()
        cutoff = now - self.window_seconds
        with self._lock:
            q = self._buckets.setdefault(key, deque())
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= limit:
                retry_in = max(0.05, (q[0] + self.window_seconds) - now)
                return False, retry_in
            q.append(now)
            return True, 0.0

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


class ResponseCache:
    """Thread-safe TTL cache to eliminate duplicate redundant GET/health calls."""

    def __init__(self, default_ttl_sec: float = 15.0, max_entries: int = 256):
        self.default_ttl_sec = max(0.0, default_ttl_sec)
        self.max_entries = max(16, max_entries)
        self._lock = threading.Lock()
        self._store: Dict[str, Tuple[float, Any]] = {}

    def get(self, key: str) -> Tuple[bool, Any]:
        now = time.time()
        with self._lock:
            item = self._store.get(key)
            if not item:
                return False, None
            exp, val = item
            if now >= exp:
                self._store.pop(key, None)
                return False, None
            return True, val

    def set(self, key: str, value: Any, ttl_sec: Optional[float] = None) -> None:
        ttl = self.default_ttl_sec if ttl_sec is None else max(0.0, ttl_sec)
        if ttl <= 0:
            return
        with self._lock:
            if len(self._store) >= self.max_entries:
                oldest_key = min(self._store, key=lambda k: self._store[k][0])
                self._store.pop(oldest_key, None)
            self._store[key] = (time.time() + ttl, value)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()


@dataclass
class RateLimitConfig:
    max_concurrency: int = 4
    max_retries: int = 3
    base_backoff_sec: float = 1.0
    max_backoff_sec: float = 30.0
    circuit_failure_threshold: int = 5
    circuit_reset_sec: float = 30.0
    account_quota_per_min: int = 30
    endpoint_quota_per_min: int = 60
    cache_ttl_sec: float = 15.0


class RateLimitMiddleware:
    """Centralized request guard coordinating concurrency, quotas, circuit breakers, retries, & cache."""

    def __init__(self, settings: Optional[RateLimitConfig] = None):
        self.settings = settings or RateLimitConfig()
        self._sync_sem = threading.Semaphore(self.settings.max_concurrency)
        self._async_sems: Dict[int, asyncio.Semaphore] = {}
        self._lock = threading.Lock()
        self._breakers: Dict[str, CircuitBreaker] = {}
        self._account_quota = SlidingWindowQuota(60.0)
        self._endpoint_quota = SlidingWindowQuota(60.0)
        self.cache = ResponseCache(default_ttl_sec=self.settings.cache_ttl_sec)
        self._suspended_reasons: Dict[str, str] = {}

    def update_settings(self, settings: RateLimitConfig) -> None:
        with self._lock:
            self.settings = settings
            self._sync_sem = threading.Semaphore(max(1, settings.max_concurrency))
            self._async_sems.clear()
            self.cache.default_ttl_sec = max(0.0, settings.cache_ttl_sec)

    def _get_async_sem(self) -> asyncio.Semaphore:
        loop_id = id(asyncio.get_running_loop())
        with self._lock:
            sem = self._async_sems.get(loop_id)
            if sem is None:
                sem = asyncio.Semaphore(max(1, self.settings.max_concurrency))
                self._async_sems[loop_id] = sem
            return sem

    def _get_breaker(self, endpoint: str) -> CircuitBreaker:
        with self._lock:
            if endpoint not in self._breakers:
                self._breakers[endpoint] = CircuitBreaker(
                    name=endpoint,
                    failure_threshold=self.settings.circuit_failure_threshold,
                    reset_timeout_sec=self.settings.circuit_reset_sec,
                )
            return self._breakers[endpoint]

    def mark_suspended(self, scope: str, reason: str) -> None:
        """Marks an account or endpoint suspended so no further requests are sent to it."""
        with self._lock:
            self._suspended_reasons[scope] = reason
        logger.critical("Access suspension triggered for '%s': %s", scope, reason)

    def clear_suspension(self, scope: Optional[str] = None) -> None:
        with self._lock:
            if scope is None:
                self._suspended_reasons.clear()
            else:
                self._suspended_reasons.pop(scope, None)

    def is_suspended(self, scope: str) -> Optional[str]:
        with self._lock:
            return self._suspended_reasons.get(scope) or self._suspended_reasons.get("*")

    def reset_all(self) -> None:
        with self._lock:
            self._breakers.clear()
            self._suspended_reasons.clear()
            self._async_sems.clear()
        self._account_quota.reset()
        self._endpoint_quota.reset()
        self.cache.clear()

    def _preflight(self, endpoint: str, account_id: str) -> CircuitBreaker:
        susp = self.is_suspended(account_id) or self.is_suspended(endpoint)
        if susp:
            raise AccessSuspendedError(f"Access halted for {account_id}/{endpoint}: {susp}")

        breaker = self._get_breaker(endpoint)
        if not breaker.allow_request():
            raise CircuitBreakerOpenError(f"Circuit breaker OPEN for endpoint '{endpoint}'")

        ok_ep, wait_ep = self._endpoint_quota.check_and_consume(endpoint, self.settings.endpoint_quota_per_min)
        if not ok_ep:
            raise RateLimitQuotaExceededError(f"Endpoint quota reached for '{endpoint}' (retry in {wait_ep:.1f}s)")

        if account_id:
            ok_acc, wait_acc = self._account_quota.check_and_consume(account_id, self.settings.account_quota_per_min)
            if not ok_acc:
                raise RateLimitQuotaExceededError(f"Account quota reached for '{account_id}' (retry in {wait_acc:.1f}s)")

        return breaker

    def _classify_http_status(self, status_code: Optional[int], retry_after_hdr: Optional[str], endpoint: str, account_id: str) -> None:
        if status_code is None:
            return
        if status_code == 403:
            self.mark_suspended(endpoint, "HTTP 403 Forbidden received")
            telemetry.record_request(False, status_code=403, endpoint=endpoint)
            raise AccessSuspendedError(f"HTTP 403 Forbidden from {endpoint}; access suspended.")
        if status_code in (429, 503) or (500 <= status_code < 600):
            ra = parse_retry_after(retry_after_hdr) if status_code in (429, 503) else None
            raise RetryableHTTPError(status_code=status_code, message=f"HTTP {status_code} at {endpoint}", retry_after_sec=ra)

    def execute_sync(
        self,
        endpoint: str,
        fn: Callable[[], Any],
        account_id: str = "",
        cache_key: Optional[str] = None,
        cache_ttl_sec: Optional[float] = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> Any:
        """Executes a synchronous callable under concurrency, quota, circuit-breaker, cache, & retry guards."""
        if cache_key:
            hit, cached_val = self.cache.get(cache_key)
            if hit:
                telemetry.record_request(True, latency_ms=0.0, endpoint=endpoint, from_cache=True)
                return cached_val

        breaker = self._preflight(endpoint, account_id)

        with self._sync_sem:
            last_exc: Optional[Exception] = None
            for attempt in range(self.settings.max_retries + 1):
                t0 = time.time()
                try:
                    result = fn()
                    # Support structured tuple/dict HTTP outcomes if caller returns status metadata
                    if isinstance(result, dict) and "http_status" in result and result["http_status"] is not None:
                        st = int(result["http_status"])
                        self._classify_http_status(st, result.get("retry_after"), endpoint, account_id)

                    latency_ms = round((time.time() - t0) * 1000, 2)
                    breaker.record_success()
                    telemetry.record_request(True, status_code=200, latency_ms=latency_ms, endpoint=endpoint)
                    if cache_key:
                        self.cache.set(cache_key, result, ttl_sec=cache_ttl_sec)
                    return result

                except AccessSuspendedError:
                    breaker.record_failure()
                    raise

                except RetryableHTTPError as r_err:
                    latency_ms = round((time.time() - t0) * 1000, 2)
                    breaker.record_failure()
                    telemetry.record_request(False, status_code=r_err.status_code, latency_ms=latency_ms, endpoint=endpoint)
                    last_exc = r_err
                    if attempt < self.settings.max_retries:
                        wait_s = compute_backoff_delay(
                            attempt,
                            base_sec=self.settings.base_backoff_sec,
                            max_sec=self.settings.max_backoff_sec,
                            retry_after_sec=r_err.retry_after_sec,
                        )
                        telemetry.record_retry(f"{endpoint} HTTP {r_err.status_code}; sleeping {wait_s:.2f}s")
                        logger.warning(
                            "Retryable HTTP %d on %s (attempt %d/%d). Waiting %.2fs...",
                            r_err.status_code,
                            endpoint,
                            attempt + 1,
                            self.settings.max_retries,
                            wait_s,
                        )
                        sleep_fn(wait_s)
                        continue
                    raise

                except Exception as exc:
                    latency_ms = round((time.time() - t0) * 1000, 2)
                    breaker.record_failure()
                    telemetry.record_request(False, latency_ms=latency_ms, endpoint=endpoint)
                    last_exc = exc
                    if attempt < self.settings.max_retries:
                        wait_s = compute_backoff_delay(
                            attempt,
                            base_sec=self.settings.base_backoff_sec,
                            max_sec=self.settings.max_backoff_sec,
                        )
                        telemetry.record_retry(f"{endpoint} error: {exc}; sleeping {wait_s:.2f}s")
                        sleep_fn(wait_s)
                        continue
                    raise

            if last_exc:
                raise last_exc

    async def execute_async(
        self,
        endpoint: str,
        coro_factory: Callable[[], Awaitable[Any]],
        account_id: str = "",
        cache_key: Optional[str] = None,
        cache_ttl_sec: Optional[float] = None,
    ) -> Any:
        """Async equivalent using bounded concurrency, quotas, circuit breaker, & Retry-After backoff."""
        if cache_key:
            hit, cached_val = self.cache.get(cache_key)
            if hit:
                telemetry.record_request(True, latency_ms=0.0, endpoint=endpoint, from_cache=True)
                return cached_val

        breaker = self._preflight(endpoint, account_id)

        async_sem = self._get_async_sem()
        async with async_sem:
            last_exc: Optional[Exception] = None
            for attempt in range(self.settings.max_retries + 1):
                t0 = time.time()
                try:
                    result = await coro_factory()
                    latency_ms = round((time.time() - t0) * 1000, 2)
                    breaker.record_success()
                    telemetry.record_request(True, status_code=200, latency_ms=latency_ms, endpoint=endpoint)
                    if cache_key:
                        self.cache.set(cache_key, result, ttl_sec=cache_ttl_sec)
                    return result
                except AccessSuspendedError:
                    breaker.record_failure()
                    raise
                except RetryableHTTPError as r_err:
                    latency_ms = round((time.time() - t0) * 1000, 2)
                    breaker.record_failure()
                    telemetry.record_request(False, status_code=r_err.status_code, latency_ms=latency_ms, endpoint=endpoint)
                    last_exc = r_err
                    if attempt < self.settings.max_retries:
                        wait_s = compute_backoff_delay(
                            attempt,
                            base_sec=self.settings.base_backoff_sec,
                            max_sec=self.settings.max_backoff_sec,
                            retry_after_sec=r_err.retry_after_sec,
                        )
                        telemetry.record_retry(f"{endpoint} async HTTP {r_err.status_code}; sleeping {wait_s:.2f}s")
                        await asyncio.sleep(wait_s)
                        continue
                    raise
                except Exception as exc:
                    latency_ms = round((time.time() - t0) * 1000, 2)
                    breaker.record_failure()
                    telemetry.record_request(False, latency_ms=latency_ms, endpoint=endpoint)
                    last_exc = exc
                    if attempt < self.settings.max_retries:
                        wait_s = compute_backoff_delay(
                            attempt,
                            base_sec=self.settings.base_backoff_sec,
                            max_sec=self.settings.max_backoff_sec,
                        )
                        telemetry.record_retry(f"{endpoint} async error: {exc}; sleeping {wait_s:.2f}s")
                        await asyncio.sleep(wait_s)
                        continue
                    raise

            if last_exc:
                raise last_exc

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "max_concurrency": self.settings.max_concurrency,
                "max_retries": self.settings.max_retries,
                "suspended_scopes": dict(self._suspended_reasons),
                "circuit_breakers": {k: b.snapshot() for k, b in self._breakers.items()},
            }


# Global rate-limiter middleware singleton
rate_limiter = RateLimitMiddleware()
