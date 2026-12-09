#!/usr/bin/env python3
"""Three-State Circuit Breaker (`CLOSED` -> `OPEN` -> `HALF_OPEN`) with Immediate Restriction Trip."""

from __future__ import annotations

import threading
import time
from typing import Any, Dict

try:
    from .structured_logger import structured_logger
except ImportError:
    from structured_logger import structured_logger


class CircuitBreaker:
    """Protects endpoints from cascading or restricted submissions."""

    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"

    def __init__(self, name: str, failure_threshold: int = 3, reset_timeout_sec: float = 60.0):
        self.name = name
        self.failure_threshold = max(1, failure_threshold)
        self.reset_timeout_sec = max(0.01, float(reset_timeout_sec))
        self._lock = threading.Lock()
        self._state = self.CLOSED
        self._failures = 0
        self._opened_at = 0.0

    @property
    def state(self) -> str:
        with self._lock:
            if self._state == self.OPEN and (time.time() - self._opened_at) >= self.reset_timeout_sec:
                self._state = self.HALF_OPEN
            return self._state

    def allow_request(self) -> bool:
        return self.state in (self.CLOSED, self.HALF_OPEN)

    def record_success(self) -> None:
        with self._lock:
            self._failures = 0
            if self._state != self.CLOSED:
                structured_logger.emit("circuit_breaker_closed", message=f"Circuit '{self.name}' closed")
            self._state = self.CLOSED

    def record_failure(self, reason: str = "") -> None:
        with self._lock:
            self._failures += 1
            if self._state == self.HALF_OPEN or self._failures >= self.failure_threshold:
                if self._state != self.OPEN:
                    structured_logger.emit(
                        "circuit_breaker_opened",
                        level="WARNING",
                        message=f"Circuit '{self.name}' OPENED after {self._failures} failures",
                        reason=reason,
                        cooldown_sec=self.reset_timeout_sec,
                    )
                self._state = self.OPEN
                self._opened_at = time.time()

    def trip_open(self, reason: str) -> None:
        """Immediately forces OPEN state (e.g., on attempt-limit or HTTP 403 restriction)."""
        with self._lock:
            self._failures = max(self._failures + 1, self.failure_threshold)
            self._state = self.OPEN
            self._opened_at = time.time()
        structured_logger.emit(
            "circuit_breaker_tripped",
            level="ERROR",
            message=f"Circuit '{self.name}' tripped OPEN immediately",
            reason=reason,
            cooldown_sec=self.reset_timeout_sec,
        )

    def snapshot(self) -> Dict[str, Any]:
        st = self.state
        with self._lock:
            return {
                "name": self.name,
                "state": st,
                "failures": self._failures,
                "threshold": self.failure_threshold,
                "reset_timeout_sec": self.reset_timeout_sec,
            }
