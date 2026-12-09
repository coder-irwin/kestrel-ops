#!/usr/bin/env python3
"""Centralized Observability & Telemetry Collector for Kestrel Ops Suite.

Tracks thread-safe operational metrics across browser automation, proxy routing,
HTTP rate limits, circuit breakers, retries, and session health.
"""

from __future__ import annotations

from datetime import datetime, timezone
import threading
import time
from typing import Any, Dict, List, Optional

from core.logger import get_logger

logger = get_logger("telemetry")


class TelemetryCollector:
    """Thread-safe metrics aggregator with structured summary reporting."""

    def __init__(self):
        self._lock = threading.Lock()
        self._started_at = time.time()
        self.reset()

    def reset(self) -> None:
        """Resets all runtime counters (intended for clean test runs or manual reset)."""
        with self._lock:
            self._started_at = time.time()
            self.total_requests: int = 0
            self.successful_requests: int = 0
            self.failed_requests: int = 0
            self.http_403_count: int = 0
            self.http_429_count: int = 0
            self.http_5xx_count: int = 0
            self.proxy_connection_failures: int = 0
            self.browser_init_failures: int = 0
            self.session_expirations: int = 0
            self.retry_attempts: int = 0
            self.cache_hits: int = 0
            self.circuit_breaks: int = 0
            self._latency_sum_ms: float = 0.0
            self._latency_samples: int = 0
            self._recent_events: List[Dict[str, Any]] = []

    def _add_event(self, category: str, detail: str) -> None:
        self._recent_events.append({
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "category": category,
            "detail": detail[:240],
        })
        if len(self._recent_events) > 50:
            self._recent_events = self._recent_events[-50:]

    def record_request(
        self,
        success: bool,
        status_code: Optional[int] = None,
        latency_ms: Optional[float] = None,
        endpoint: str = "",
        from_cache: bool = False,
    ) -> None:
        """Records an outbound HTTP or navigation request and its outcome."""
        with self._lock:
            self.total_requests += 1
            if from_cache:
                self.cache_hits += 1
            if success:
                self.successful_requests += 1
            else:
                self.failed_requests += 1

            if status_code == 403:
                self.http_403_count += 1
                self._add_event("http_403", f"HTTP 403 Forbidden at {endpoint or 'target'}")
            elif status_code == 429:
                self.http_429_count += 1
                self._add_event("http_429", f"HTTP 429 Rate Limited at {endpoint or 'target'}")
            elif status_code is not None and 500 <= status_code < 600:
                self.http_5xx_count += 1
                self._add_event("http_5xx", f"HTTP {status_code} at {endpoint or 'target'}")

            if latency_ms is not None and latency_ms >= 0:
                self._latency_sum_ms += float(latency_ms)
                self._latency_samples += 1

    def record_status_only(self, status_code: int, endpoint: str = "") -> None:
        """Records status-code telemetry observed passively on browser sub-responses."""
        with self._lock:
            self.total_requests += 1
            if 200 <= status_code < 400:
                self.successful_requests += 1
            else:
                self.failed_requests += 1
            if status_code == 403:
                self.http_403_count += 1
                self._add_event("http_403", f"Browser observed HTTP 403 on {endpoint}")
            elif status_code == 429:
                self.http_429_count += 1
                self._add_event("http_429", f"Browser observed HTTP 429 on {endpoint}")
            elif 500 <= status_code < 600:
                self.http_5xx_count += 1
                self._add_event("http_5xx", f"Browser observed HTTP {status_code} on {endpoint}")

    def record_retry(self, reason: str = "") -> None:
        with self._lock:
            self.retry_attempts += 1
            if reason:
                self._add_event("retry", reason)

    def record_proxy_failure(self, reason: str = "") -> None:
        with self._lock:
            self.proxy_connection_failures += 1
            self._add_event("proxy_failure", reason or "Proxy connection failed")

    def record_browser_init_failure(self, reason: str = "") -> None:
        with self._lock:
            self.browser_init_failures += 1
            self._add_event("browser_init_failure", reason or "Browser initialization failed")

    def record_session_expiration(self, reason: str = "") -> None:
        with self._lock:
            self.session_expirations += 1
            self._add_event("session_expired", reason or "Session expired or disconnected")

    def record_circuit_break(self, key: str) -> None:
        with self._lock:
            self.circuit_breaks += 1
            self._add_event("circuit_open", f"Circuit breaker opened for '{key}'")

    def get_summary(self) -> Dict[str, Any]:
        """Returns structured metrics snapshot."""
        with self._lock:
            avg_latency = (
                round(self._latency_sum_ms / self._latency_samples, 2)
                if self._latency_samples > 0
                else 0.0
            )
            success_rate = (
                round((self.successful_requests / self.total_requests) * 100.0, 2)
                if self.total_requests > 0
                else 100.0
            )
            return {
                "uptime_sec": round(time.time() - self._started_at, 1),
                "total_requests": self.total_requests,
                "successful_requests": self.successful_requests,
                "failed_requests": self.failed_requests,
                "success_rate_pct": success_rate,
                "http_403_count": self.http_403_count,
                "http_429_count": self.http_429_count,
                "http_5xx_count": self.http_5xx_count,
                "avg_response_latency_ms": avg_latency,
                "proxy_connection_failures": self.proxy_connection_failures,
                "browser_init_failures": self.browser_init_failures,
                "session_expirations": self.session_expirations,
                "retry_attempts": self.retry_attempts,
                "cache_hits": self.cache_hits,
                "circuit_breaks": self.circuit_breaks,
                "recent_events": list(self._recent_events[-15:]),
            }

    def format_execution_summary(self) -> str:
        """Renders human-readable structured execution summary for logs & CLI."""
        s = self.get_summary()
        lines = [
            "================ EXECUTION TELEMETRY SUMMARY ================",
            f"  Requests:         {s['total_requests']} total | {s['successful_requests']} ok | {s['failed_requests']} failed ({s['success_rate_pct']}%)",
            f"  Status Codes:     403={s['http_403_count']} | 429={s['http_429_count']} | 5xx={s['http_5xx_count']}",
            f"  Avg Latency:      {s['avg_response_latency_ms']} ms (Cache hits: {s['cache_hits']})",
            f"  Reliability:      ProxyFailures={s['proxy_connection_failures']} | BrowserInitFailures={s['browser_init_failures']}",
            f"  Resilience:       Retries={s['retry_attempts']} | SessionExpirations={s['session_expirations']} | CircuitBreaks={s['circuit_breaks']}",
            "=============================================================",
        ]
        return "\n".join(lines)


# Global singleton telemetry collector
telemetry = TelemetryCollector()
