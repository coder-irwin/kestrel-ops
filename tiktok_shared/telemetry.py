#!/usr/bin/env python3
"""Centralized Telemetry Aggregator for Standardized TikTok Automation."""

from __future__ import annotations

import threading
import time
from typing import Any, Dict, List, Optional


class TikTokTelemetry:
    """Thread-safe metrics tracking browser, proxy, HTTP, verification state & latency."""

    def __init__(self):
        self._lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        with self._lock:
            self._started_at = time.time()
            self.browser_inits: int = 0
            self.browser_init_failures: int = 0
            self.last_browser_engine: Optional[str] = None
            self.last_browser_version: Optional[str] = None
            self.proxy_checks: int = 0
            self.proxy_failures: int = 0
            self.exit_ip_history: List[str] = []
            self.http_requests: int = 0
            self.http_status_counts: Dict[str, int] = {}
            self.request_failures: int = 0
            self.attempt_limit_events: int = 0
            self.session_expirations: int = 0
            self.verification_states: List[Dict[str, Any]] = []
            self._nav_latency_sum_ms: float = 0.0
            self._nav_latency_samples: int = 0
            self.test_results: List[Dict[str, Any]] = []

    def record_browser_init(self, success: bool, engine: str, version: Optional[str] = None) -> None:
        with self._lock:
            self.browser_inits += 1
            self.last_browser_engine = engine
            if version:
                self.last_browser_version = version
            if not success:
                self.browser_init_failures += 1

    def record_proxy_check(self, connected: bool, exit_ip: Optional[str] = None) -> None:
        with self._lock:
            self.proxy_checks += 1
            if not connected:
                self.proxy_failures += 1
            if exit_ip and (not self.exit_ip_history or self.exit_ip_history[-1] != exit_ip):
                self.exit_ip_history.append(exit_ip)
                if len(self.exit_ip_history) > 50:
                    self.exit_ip_history = self.exit_ip_history[-50:]

    def record_http_status(self, status_code: int) -> None:
        with self._lock:
            self.http_requests += 1
            key = str(status_code)
            self.http_status_counts[key] = self.http_status_counts.get(key, 0) + 1

    def record_request_failure(self) -> None:
        with self._lock:
            self.request_failures += 1

    def record_navigation_latency(self, latency_ms: float) -> None:
        if latency_ms >= 0:
            with self._lock:
                self._nav_latency_sum_ms += float(latency_ms)
                self._nav_latency_samples += 1

    def record_attempt_limit(self) -> None:
        with self._lock:
            self.attempt_limit_events += 1

    def record_session_expiration(self) -> None:
        with self._lock:
            self.session_expirations += 1

    def record_verification_state(self, workflow: str, state: str, outcome: str = "") -> None:
        with self._lock:
            self.verification_states.append({"workflow": workflow, "state": state, "outcome": outcome, "ts": time.time()})
            if len(self.verification_states) > 100:
                self.verification_states = self.verification_states[-100:]

    def record_test_result(self, name: str, passed: bool, details: str = "") -> None:
        with self._lock:
            self.test_results.append({"name": name, "passed": passed, "details": details})

    def get_summary(self) -> Dict[str, Any]:
        with self._lock:
            avg_nav = (
                round(self._nav_latency_sum_ms / self._nav_latency_samples, 2)
                if self._nav_latency_samples > 0
                else 0.0
            )
            return {
                "uptime_sec": round(time.time() - self._started_at, 1),
                "browser_inits": self.browser_inits,
                "browser_init_failures": self.browser_init_failures,
                "browser_engine": self.last_browser_engine,
                "browser_version": self.last_browser_version,
                "proxy_checks": self.proxy_checks,
                "proxy_failures": self.proxy_failures,
                "exit_ip_changes_observed": len(self.exit_ip_history),
                "exit_ips": list(self.exit_ip_history[-10:]),
                "http_requests": self.http_requests,
                "http_status_counts": dict(self.http_status_counts),
                "request_failures": self.request_failures,
                "attempt_limit_events": self.attempt_limit_events,
                "session_expirations": self.session_expirations,
                "avg_navigation_latency_ms": avg_nav,
                "recent_verification_states": list(self.verification_states[-10:]),
            }

    def format_execution_summary(self) -> str:
        s = self.get_summary()
        return (
            "\n============= TIKTOK SHARED TELEMETRY SUMMARY =============\n"
            f"  Browser:        inits={s['browser_inits']} fails={s['browser_init_failures']} "
            f"engine={s['browser_engine']} ({s['browser_version']})\n"
            f"  Proxy:          checks={s['proxy_checks']} fails={s['proxy_failures']} unique_ips={s['exit_ip_changes_observed']}\n"
            f"  HTTP / Network: reqs={s['http_requests']} req_fails={s['request_failures']} statuses={s['http_status_counts']}\n"
            f"  Nav Latency:    {s['avg_navigation_latency_ms']} ms avg\n"
            f"  Restrictions:   attempt_limits={s['attempt_limit_events']} session_expirations={s['session_expirations']}\n"
            "===========================================================\n"
        )


telemetry = TikTokTelemetry()
