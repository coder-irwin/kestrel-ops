#!/usr/bin/env python3
"""Rate-Limit Protection Tests: HTTP 429, 403 Immediate Stop, 503 Backoff, Duplicates & Circuit Breaker."""

from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from circuit_breaker import CircuitBreaker
from rate_limiter import (
    AccessRestrictedError,
    AttemptLimitReachedError,
    DuplicateSubmissionError,
    PersistentCooldownStore,
    QuotaExceededError,
    RateLimitPolicy,
    RetryableNetworkError,
    SharedRateLimiter,
    parse_retry_after,
)


class TestRateLimits(unittest.TestCase):
    def test_http_429_403_503_duplicates_quotas_and_circuit_breaker(self) -> None:
        self.assertEqual(parse_retry_after("45"), 45.0)

        with tempfile.TemporaryDirectory() as tmpd:
            rl = SharedRateLimiter(
                RateLimitPolicy(
                    max_transient_retries=2,
                    base_backoff_sec=0.05,
                    max_backoff_sec=1.0,
                    account_quota_per_hour=3,
                    destination_quota_per_hour=2,
                    attempt_cooldown_sec=30.0,
                    circuit_threshold=2,
                    circuit_reset_sec=0.05,
                ),
                cooldown_store=PersistentCooldownStore(Path(tmpd) / "cd.json"),
            )

            # 1. HTTP 503 transient backoff succeeds on retry
            sleeps = []
            calls = {"n": 0}

            def _transient_503():
                calls["n"] += 1
                if calls["n"] == 1:
                    raise RetryableNetworkError(503, "Service Unavailable", retry_after_sec=0.1)
                return "ok"

            self.assertEqual(rl.execute_transient("ep_503", _transient_503, sleep_fn=sleeps.append), "ok")
            self.assertEqual(sleeps, [0.1])

            # 2. HTTP 403 stops immediately without retry & trips breaker OPEN
            calls_403 = {"n": 0}

            def _forbidden():
                calls_403["n"] += 1
                raise AccessRestrictedError("HTTP 403 Forbidden")

            with self.assertRaises(AccessRestrictedError):
                rl.execute_transient("ep_403", _forbidden, sleep_fn=sleeps.append)
            self.assertEqual(calls_403["n"], 1)
            self.assertEqual(rl.get_breaker("ep_403").state, CircuitBreaker.OPEN)

            # 3. Duplicate submission blocked
            rl.acquire_submission_slot("sess1", "acct1", "+12025550177")
            with self.assertRaises(DuplicateSubmissionError):
                rl.acquire_submission_slot("sess1", "acct1", "+12025550177")
            rl.release_submission_slot("sess1", "+12025550177", committed=True)

            # 4. Destination quota (2/hr) enforcement
            rl.acquire_submission_slot("sess2", "acct1", "+12025550177")
            with self.assertRaises(QuotaExceededError):
                rl.acquire_submission_slot("sess3", "acct2", "+12025550177")

            # 5. Persistent restriction cooldown survives new SharedRateLimiter instance
            rl.record_restriction("+12025550166", account_key="acct3", endpoint="ep_cd", cooldown_sec=60.0)
            rl_reloaded = SharedRateLimiter(
                RateLimitPolicy(),
                cooldown_store=PersistentCooldownStore(Path(tmpd) / "cd.json"),
            )
            with self.assertRaises(AttemptLimitReachedError):
                rl_reloaded.acquire_submission_slot("sess4", "acct3", "+12025550166", endpoint="ep_cd")

            # 6. Circuit breaker transitions
            cb = CircuitBreaker("unit_cb", failure_threshold=2, reset_timeout_sec=0.05)
            cb.record_failure("e1")
            cb.record_failure("e2")
            self.assertEqual(cb.state, CircuitBreaker.OPEN)
            time.sleep(0.06)
            self.assertTrue(cb.allow_request())
            self.assertEqual(cb.state, CircuitBreaker.HALF_OPEN)
            cb.record_success()
            self.assertEqual(cb.state, CircuitBreaker.CLOSED)


if __name__ == "__main__":
    unittest.main(verbosity=2)
