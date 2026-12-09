#!/usr/bin/env python3
"""Tests for RateLimitMiddleware, Retry/Backoff, Quotas, Circuit Breaker, Concurrency & Telemetry."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.rate_limiter import (
    AccessSuspendedError,
    CircuitBreaker,
    CircuitBreakerOpenError,
    RateLimitConfig,
    RateLimitMiddleware,
    RateLimitQuotaExceededError,
    RetryableHTTPError,
    compute_backoff_delay,
    parse_retry_after,
)
from core.telemetry import telemetry


class RateLimiterAndTelemetryTests(unittest.TestCase):
    def setUp(self) -> None:
        telemetry.reset()

    def test_parse_retry_after_numeric_and_http_date(self) -> None:
        self.assertEqual(parse_retry_after("7"), 7.0)
        self.assertEqual(parse_retry_after("999", max_cap_sec=45.0), 45.0)
        self.assertIsNone(parse_retry_after(None))
        self.assertIsNone(parse_retry_after("not-a-date"))

        future_dt = datetime.now(timezone.utc) + timedelta(seconds=12)
        hdr = format_datetime(future_dt, usegmt=True)
        parsed = parse_retry_after(hdr)
        self.assertIsNotNone(parsed)
        self.assertGreaterEqual(parsed, 8.0)
        self.assertLessEqual(parsed, 15.0)

    def test_compute_backoff_delay_respects_retry_after_and_cap(self) -> None:
        self.assertEqual(
            compute_backoff_delay(0, base_sec=1.0, max_sec=10.0, retry_after_sec=4.2),
            4.2,
        )
        self.assertEqual(
            compute_backoff_delay(1, base_sec=1.0, max_sec=5.0, retry_after_sec=25.0),
            5.0,
        )
        d = compute_backoff_delay(2, base_sec=1.0, max_sec=30.0)
        self.assertGreaterEqual(d, 4.0)
        self.assertLessEqual(d, 5.0)

    def test_http_429_retry_with_retry_after_and_telemetry(self) -> None:
        rl = RateLimitMiddleware(
            RateLimitConfig(max_retries=2, base_backoff_sec=0.05, max_backoff_sec=1.0, circuit_failure_threshold=5)
        )
        attempts = {"n": 0}
        sleeps = []

        def _op():
            attempts["n"] += 1
            if attempts["n"] < 3:
                raise RetryableHTTPError(429, "Too Many Requests", retry_after_sec=0.15)
            return {"ok": True}

        res = rl.execute_sync("test/429", _op, sleep_fn=sleeps.append)
        self.assertEqual(res, {"ok": True})
        self.assertEqual(attempts["n"], 3)
        self.assertEqual(sleeps, [0.15, 0.15])

        snap = telemetry.get_summary()
        self.assertEqual(snap["http_429_count"], 2)
        self.assertEqual(snap["retry_attempts"], 2)
        self.assertEqual(snap["successful_requests"], 1)
        self.assertEqual(snap["failed_requests"], 2)
        self.assertEqual(snap["total_requests"], 3)

    def test_http_503_retry_via_real_mock_smspool_endpoint(self) -> None:
        """Uses SMSPoolClient against a controlled local mock HTTP server returning 503 then 200."""
        call_count = {"n": 0}

        class MockSMSPoolHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                call_count["n"] += 1
                if call_count["n"] == 1:
                    self.send_response(503)
                    self.send_header("Retry-After", "0")
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(b'{"success": 0, "message": "Service Unavailable"}')
                else:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(b'{"status": "ok"}')

            def log_message(self, format, *args):
                return

        srv = ThreadingHTTPServer(("127.0.0.1", 0), MockSMSPoolHandler)
        srv_thread = threading.Thread(target=srv.serve_forever, daemon=True)
        srv_thread.start()
        try:
            import smspool_client
            from core.rate_limiter import rate_limiter

            rate_limiter.reset_all()
            rate_limiter.update_settings(
                RateLimitConfig(max_retries=2, base_backoff_sec=0.01, max_backoff_sec=0.05, cache_ttl_sec=0.0)
            )
            client = smspool_client.SMSPoolClient(api_key="dummy")
            with patch.object(smspool_client, "API_BASE_URL", f"http://127.0.0.1:{srv.server_port}"):
                res = client.health_check()

            self.assertTrue(res["success"])
            self.assertEqual(call_count["n"], 2)
            snap = telemetry.get_summary()
            self.assertEqual(snap["http_5xx_count"], 1)
            self.assertGreaterEqual(snap["retry_attempts"], 1)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_http_403_triggers_immediate_suspension_halt(self) -> None:
        rl = RateLimitMiddleware(RateLimitConfig(max_retries=3))
        calls = {"n": 0}

        def _forbidden():
            calls["n"] += 1
            return {"http_status": 403}

        with self.assertRaises(AccessSuspendedError):
            rl.execute_sync("ig/signup", _forbidden, account_id="acct1")
        # 403 must never retry
        self.assertEqual(calls["n"], 1)
        # Subsequent call to same endpoint must fail pre-flight immediately without calling fn
        with self.assertRaises(AccessSuspendedError):
            rl.execute_sync("ig/signup", lambda: {"ok": True}, account_id="acct1")
        self.assertEqual(calls["n"], 1)
        self.assertEqual(telemetry.get_summary()["http_403_count"], 1)

    def test_circuit_breaker_open_half_open_closed_transitions(self) -> None:
        cb = CircuitBreaker(name="endpoint", failure_threshold=2, reset_timeout_sec=0.05)
        self.assertEqual(cb.state, "CLOSED")
        self.assertTrue(cb.allow_request())

        cb.record_failure()
        self.assertEqual(cb.state, "CLOSED")
        cb.record_failure()
        self.assertEqual(cb.state, "OPEN")
        self.assertFalse(cb.allow_request())
        self.assertEqual(telemetry.get_summary()["circuit_breaks"], 1)

        time.sleep(0.06)
        self.assertTrue(cb.allow_request())
        self.assertEqual(cb.state, "HALF_OPEN")

        cb.record_success()
        self.assertEqual(cb.state, "CLOSED")

    def test_per_account_and_per_endpoint_quotas_and_ttl_cache(self) -> None:
        rl = RateLimitMiddleware(
            RateLimitConfig(account_quota_per_min=2, endpoint_quota_per_min=5, cache_ttl_sec=5.0)
        )
        calls = {"n": 0}

        def _work():
            calls["n"] += 1
            return {"count": calls["n"]}

        # Caching prevents duplicate calls for identical cache_key (consumes 1 quota slot on miss, 0 on hit)
        self.assertEqual(rl.execute_sync("ep", _work, account_id="u1", cache_key="k1"), {"count": 1})
        self.assertEqual(rl.execute_sync("ep", _work, account_id="u1", cache_key="k1"), {"count": 1})
        self.assertEqual(calls["n"], 1)
        self.assertEqual(telemetry.get_summary()["cache_hits"], 1)

        # Second uncached call consumes remaining quota slot (2 of 2); third raises RateLimitQuotaExceededError
        rl.execute_sync("ep", _work, account_id="u1")
        with self.assertRaises(RateLimitQuotaExceededError):
            rl.execute_sync("ep", _work, account_id="u1")

    def test_concurrent_execution_bounds_sync_and_async(self) -> None:
        rl = RateLimitMiddleware(RateLimitConfig(max_concurrency=2, endpoint_quota_per_min=50))
        active = {"cur": 0, "peak": 0}
        lock = threading.Lock()

        def _sync_task(i: int):
            with lock:
                active["cur"] += 1
                active["peak"] = max(active["peak"], active["cur"])
            time.sleep(0.03)
            with lock:
                active["cur"] -= 1
            return i

        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda i: rl.execute_sync("conc_sync", lambda: _sync_task(i)), range(6)))
        self.assertEqual(sorted(results), [0, 1, 2, 3, 4, 5])
        self.assertLessEqual(active["peak"], 2)

        async def _run_async():
            a_state = {"cur": 0, "peak": 0}

            async def _async_task(i: int):
                a_state["cur"] += 1
                a_state["peak"] = max(a_state["peak"], a_state["cur"])
                await asyncio.sleep(0.03)
                a_state["cur"] -= 1
                return i

            vals = await asyncio.gather(
                *[rl.execute_async("conc_async", lambda i=i: _async_task(i)) for i in range(6)]
            )
            return vals, a_state["peak"]

        vals, peak_async = asyncio.run(_run_async())
        self.assertEqual(sorted(vals), [0, 1, 2, 3, 4, 5])
        self.assertLessEqual(peak_async, 2)

    def test_flask_metrics_and_proxy_diagnostics_endpoints(self) -> None:
        import server

        telemetry.record_request(True, status_code=200, latency_ms=42.5, endpoint="unit_test")
        client = server.app.test_client()
        resp = client.get("/api/metrics")
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.data.decode("utf-8"))
        self.assertIn("telemetry", data)
        self.assertIn("rate_limiter", data)
        self.assertGreaterEqual(data["telemetry"]["total_requests"], 1)

        with patch.object(
            server.network_validator,
            "diagnose_ip_health",
            return_value={"proxy_configured": True, "syntax_valid": True, "connectivity": {"status": "online"}},
        ):
            diag_resp = client.get("/api/proxy/diagnostics")
            self.assertEqual(diag_resp.status_code, 200)
            diag_data = json.loads(diag_resp.data.decode("utf-8"))
            self.assertEqual(diag_data["connectivity"]["status"], "online")


if __name__ == "__main__":
    unittest.main(verbosity=2)
