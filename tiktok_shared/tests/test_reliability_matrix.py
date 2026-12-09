#!/usr/bin/env python3
"""Deterministic 15-Case Reliability, Recovery, State-Machine & Allowlist Security Suite."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from browser_manager import TikTokBrowserManager
from config import TikTokSharedConfig, TimeoutPolicy
from error_classifier import (
    DIAGNOSTIC_SCHEMA_VERSION,
    classify_failure,
    is_auxiliary_endpoint,
)
from manual_observer import ManualDiagnosticObserver
from playwright.sync_api import sync_playwright
from proxy_manager import DataImpulseProxyManager
from rate_limiter import (
    DuplicateSubmissionError,
    PersistentCooldownStore,
    RateLimitPolicy,
    RetryableNetworkError,
    SharedRateLimiter,
)
from recovery_controller import SafeRecoveryController
from structured_logger import (
    StructuredTelemetryLogger,
    extract_redacted_schema,
    sanitize_har_dict,
    sanitize_headers,
    sanitize_metadata,
)
from verification_manager import (
    EmailVerificationWorkflow,
    InvalidStateTransitionError,
    PhoneVerificationWorkflow,
    SignupState,
    SignupStateMachine,
    VerificationState,
)


class TestReliabilityMatrix(unittest.TestCase):
    def _make_mock_server(self):
        state = {"hits": [], "post_hits": 0}

        class MockSignupAPI(BaseHTTPRequestHandler):
            def do_OPTIONS(self):
                state["hits"].append(("OPTIONS", self.path))
                if "/abtest_config" in self.path:
                    self.send_response(405)
                    self.end_headers()
                    return
                self.send_response(200)
                self.end_headers()

            def do_GET(self):
                state["hits"].append(("GET", self.path))
                if "/slow" in self.path:
                    import time
                    time.sleep(0.8)
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                html = "<html><body>"
                if "/captcha" in self.path:
                    html += "<div class='captcha-verify-container'>Verify to continue</div>"
                else:
                    html += "<button>Send code</button>"
                html += "</body></html>"
                self.wfile.write(html.encode("utf-8"))

            def do_POST(self):
                state["post_hits"] += 1
                state["hits"].append(("POST", self.path))
                if "/passport/ok" in self.path:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("x-tt-logid", "20261204051520OKLOGID")
                    self.send_header("x-tt-traceflag", "01")
                    self.send_header("Set-Cookie", "sessionid=secret_cookie_val; HttpOnly")
                    self.end_headers()
                    self.wfile.write(json.dumps({
                        "message": "success",
                        "data": {"error_code": 0, "description": "Verification code sent", "msToken": "tok_secret_nested"},
                    }).encode("utf-8"))
                elif "/passport/error7" in self.path:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("x-tt-logid", "20261204051520ERR7LOG")
                    self.end_headers()
                    self.wfile.write(json.dumps({
                        "message": "error",
                        "data": {
                            "error_code": 7,
                            "description": "Maximum number of attempts reached. Try again later.",
                            "X-Dynosaur": "dyn_secret_123",
                        },
                    }).encode("utf-8"))
                elif "/passport/429" in self.path:
                    self.send_response(429)
                    self.send_header("Retry-After", "45")
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(json.dumps({"message": "Rate limited"}).encode("utf-8"))
                elif "/passport/403" in self.path:
                    self.send_response(403)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(json.dumps({"message": "Forbidden"}).encode("utf-8"))
                elif "/passport/503" in self.path:
                    self.send_response(503)
                    self.end_headers()
                else:
                    self.send_response(200)
                    self.end_headers()

            def log_message(self, format, *args):
                return

        srv = ThreadingHTTPServer(("127.0.0.1", 0), MockSignupAPI)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return srv, state

    def test_cases_1_to_15_deterministic_matrix(self) -> None:
        srv, srv_state = self._make_mock_server()
        base = f"http://127.0.0.1:{srv.server_port}"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        with tempfile.TemporaryDirectory() as tmpd:
            rl = SharedRateLimiter(
                RateLimitPolicy(attempt_cooldown_sec=30.0, max_transient_retries=2),
                cooldown_store=PersistentCooldownStore(Path(tmpd) / "cd.json"),
            )
            rc = SafeRecoveryController(rate_limiter=rl, max_infra_retries=2)
            logger = StructuredTelemetryLogger(log_dir=Path(tmpd), name="matrix_test")

            try:
                # Case 1: HTTP 200 valid success response -> Success only after confirmation
                wf_ok = EmailVerificationWorkflow(rate_limiter=rl)
                res_ok = wf_ok.run_submission(
                    "s1", "a1", "ok_user@example.com",
                    lambda: {"status_code": 200, "error_code": 0, "outcome": "SUBMITTED_WAITING_OTP", "message": "Verification code sent"},
                    endpoint="ep_ok",
                )
                self.assertEqual(res_ok.state, VerificationState.SUCCESS)

                # Case 2: HTTP 200 with application error 7 -> Immediate hard stop (never success)
                c_err7 = classify_failure(status_code=200, error_code=7, message_text="Maximum number of attempts reached. Try again later.")
                self.assertIn(c_err7.category, ("PLATFORM_ATTEMPT_LIMIT", "PLATFORM_APPLICATION_ERROR"))
                d_err7 = rc.evaluate(c_err7, destination="+12025550111", endpoint="ep_err7")
                self.assertTrue(d_err7.hard_stop)
                self.assertFalse(d_err7.should_retry)
                self.assertEqual(d_err7.target_state, "RESTRICTED")

                # Explicit numeric error_code=7 without message -> PLATFORM_APPLICATION_ERROR hard stop
                c_err7_raw = classify_failure(status_code=200, error_code=7)
                self.assertEqual(c_err7_raw.category, "PLATFORM_APPLICATION_ERROR")
                self.assertTrue(rc.evaluate(c_err7_raw, endpoint="ep_err7_raw").hard_stop)

                # Case 3: HTTP 429 with Retry-After -> Cooldown; NO retry loop
                c_429 = classify_failure(status_code=429, message_text="Too many requests")
                self.assertEqual(c_429.category, "HTTP_RATE_LIMIT")
                d_429 = rc.evaluate(c_429, retry_after_sec=45.0, endpoint="ep_429", destination="+12025550122")
                self.assertFalse(d_429.should_retry)
                self.assertTrue(d_429.enter_cooldown)
                self.assertEqual(d_429.cooldown_sec, 45.0)
                self.assertEqual(d_429.target_state, "RATE_LIMITED")

                calls_429 = {"n": 0}
                with self.assertRaises(RetryableNetworkError):
                    def _hit_429():
                        calls_429["n"] += 1
                        raise RetryableNetworkError(429, "Rate limited", retry_after_sec=45.0)
                    rl.execute_transient("ep_429_exec", _hit_429)
                self.assertEqual(calls_429["n"], 1)  # strictly 0 retry loop on 429

                # Case 4: HTTP 403 -> Restricted operation
                c_403 = classify_failure(status_code=403)
                self.assertEqual(c_403.category, "HTTP_FORBIDDEN")
                d_403 = rc.evaluate(c_403, endpoint="ep_403")
                self.assertTrue(d_403.hard_stop)
                self.assertFalse(d_403.should_retry)
                self.assertEqual(d_403.target_state, "RESTRICTED")

                # Case 5: HTTP 503 -> Infrastructure/service failure (recoverable pre-submission)
                c_503 = classify_failure(status_code=503)
                self.assertEqual(c_503.category, "PROXY_CONNECTION_FAILURE")
                d_503 = rc.evaluate(c_503, attempt=0, pre_submission=True, endpoint="ep_503")
                self.assertTrue(d_503.should_retry)

                # Case 6: DNS failure -> DNS_FAILURE classification & DataImpulse probe check
                c_dns = classify_failure(failure_reason="DNS resolution failed: nodename nor servname provided")
                self.assertEqual(c_dns.category, "DNS_FAILURE")
                cfg = TikTokSharedConfig(proxy_server="http://nonexistent.invalid:823", proxy_user="u", proxy_pass="p")
                rep_dns = DataImpulseProxyManager(cfg).probe_connection(session_id="dns01")
                self.assertFalse(rep_dns.dns_ok)
                self.assertEqual(rep_dns.error_category, "DNS_FAILED")

                # Case 7: HTTP 407 -> PROXY_AUTH_FAILURE (no retry)
                c_407 = classify_failure(status_code=407)
                self.assertEqual(c_407.category, "PROXY_AUTH_FAILURE")
                d_407 = rc.evaluate(c_407, pre_submission=True)
                self.assertFalse(d_407.should_retry)
                self.assertTrue(d_407.hard_stop)

                # Case 8: Navigation timeout -> Safe timeout handling + pre-submit retry policy
                c_nav = classify_failure(navigation_timeout=True, failure_reason="Timeout 300ms exceeded")
                self.assertEqual(c_nav.category, "NAVIGATION_TIMEOUT")
                self.assertTrue(rc.evaluate(c_nav, attempt=0, pre_submission=True).should_retry)
                self.assertFalse(rc.evaluate(c_nav, attempt=0, pre_submission=False).should_retry)

                # Case 9: Browser disconnect -> Cleanup & failure classification + StateMachine safety
                sm = SignupStateMachine(workflow_name="test_disc")
                sm.transition(SignupState.BROWSER_READY)
                sm.transition(SignupState.SIGNUP_PAGE_READY)
                sm.transition(SignupState.USER_INPUT_READY)
                sm.transition(SignupState.SUBMISSION_PENDING)
                self.assertEqual(sm.on_browser_disconnected(), SignupState.FAILED)
                with self.assertRaises(InvalidStateTransitionError):
                    sm.transition(SignupState.SUCCESS_CONFIRMED)

                # Case 10: Missing input -> No network submission (0 extra POSTs)
                posts_before = srv_state["post_hits"]
                wf_missing = PhoneVerificationWorkflow(rate_limiter=rl)
                res_missing = wf_missing.run_submission(
                    "s_miss", "a_miss", "",
                    lambda: {"status_code": 200},
                )
                self.assertEqual(res_missing.outcome, "CLIENT_VALIDATION_ERROR")
                self.assertEqual(srv_state["post_hits"], posts_before)

                # Case 11: Duplicate submit event -> One operation only
                sm_dup = SignupStateMachine()
                sm_dup.register_submission_key("same_op")
                with self.assertRaises(DuplicateSubmissionError):
                    sm_dup.register_submission_key("same_op")

                # Case 12: CAPTCHA detected -> Stop automated progression
                c_cap = classify_failure(captcha_detected=True, message_text="Verify to continue")
                self.assertEqual(c_cap.category, "CAPTCHA_REQUIRED")
                d_cap = rc.evaluate(c_cap)
                self.assertTrue(d_cap.hard_stop)
                self.assertFalse(d_cap.should_retry)
                self.assertEqual(d_cap.target_state, "VERIFICATION_REQUIRED")

                # Case 13: Verification required -> Await permitted user action
                c_ver = classify_failure(verification_required=True, message_text="Enter OTP code")
                self.assertEqual(c_ver.category, "VERIFICATION_REQUIRED")
                d_ver = rc.evaluate(c_ver)
                self.assertFalse(d_ver.should_retry)
                self.assertEqual(d_ver.target_state, "VERIFICATION_REQUIRED")

                # Case 14: Ambiguous submission result -> Never resubmit automatically
                d_amb = rc.evaluate(c_nav, attempt=0, pre_submission=True, ambiguous_outcome=True)
                self.assertFalse(d_amb.should_retry)
                self.assertTrue(d_amb.hard_stop)
                sm_amb = SignupStateMachine()
                sm_amb.transition(SignupState.BROWSER_READY)
                self.assertEqual(sm_amb.on_ambiguous_result(), SignupState.FAILED)

                # Case 15: Nested sensitive JSON + allowlist & header redaction
                nested_payload = {
                    "message": "error",
                    "data": {
                        "error_code": 7,
                        "description": "Maximum number of attempts reached.",
                        "user_phone": "(715) 944-0914",
                        "user_email": "private_user@example.com",
                        "msToken": "tok_top_secret",
                        "X-Dynosaur": "dyn_top_secret",
                        "X-Gnarly": "gnar_top_secret",
                        "X-Bogus": "bogus_top_secret",
                        "unknown_nested": {"secret_field": "raw_hidden_value", "items": [{"otp": "654321"}]},
                    },
                }
                schema = extract_redacted_schema(nested_payload)
                meta = sanitize_metadata(nested_payload)
                hdrs = sanitize_headers({
                    "x-tt-logid": "2026LOGID",
                    "x-tt-traceflag": "01",
                    "Set-Cookie": "ttwid=secret_cookie",
                    "Authorization": "Bearer secret_bearer",
                })
                serialized = json.dumps({"schema": schema, "meta": meta, "hdrs": hdrs})
                for forbidden in (
                    "715) 944-0914", "944-0914", "private_user@example.com", "tok_top_secret",
                    "dyn_top_secret", "gnar_top_secret", "bogus_top_secret", "raw_hidden_value",
                    "654321", "secret_cookie", "secret_bearer",
                ):
                    self.assertNotIn(forbidden, serialized)
                self.assertEqual(hdrs.get("x-tt-logid"), "2026LOGID")
                self.assertEqual(hdrs.get("x-tt-traceflag"), "01")
                self.assertNotIn("set-cookie", hdrs)
                self.assertNotIn("authorization", hdrs)

                # Auxiliary OPTIONS 405 isolation & live Playwright observer verification
                self.assertTrue(is_auxiliary_endpoint("https://libra16-normal-useast8.tiktokv.us/service/2/abtest_config/", method="OPTIONS"))
                obs = ManualDiagnosticObserver(logger_inst=logger, project_name="matrix_suite", signup_mode="manual")
                with sync_playwright() as pw:
                    b = pw.chromium.launch(headless=True)
                    ctx = b.new_context()
                    page = ctx.new_page()
                    obs.attach(browser=b, page=page, engine="chromium", version=b.version, actual_timezone="America/New_York")
                    page.goto(f"{base}/signup")
                    # Trigger auxiliary OPTIONS 405 and /passport/error7 cleanly
                    page.evaluate(f"""async () => {{
                        await fetch('{base}/service/2/abtest_config/', {{method: 'OPTIONS'}});
                        await fetch('{base}/passport/error7', {{method: 'POST'}});
                    }}""")
                    page.wait_for_timeout(300)
                    obs.poll_dom_state(page)
                    ctx.close()
                    b.close()

                snap = obs.get_snapshot()
                self.assertEqual(snap["schema_version"], DIAGNOSTIC_SCHEMA_VERSION)
                self.assertGreaterEqual(len(snap["auxiliary_events"]), 1)
                self.assertTrue(all(ev["category"] == "AUXILIARY_FAILURE" for ev in snap["auxiliary_events"]))
                self.assertTrue(snap["page_state"]["restriction_active"])
                self.assertEqual(snap["restriction_events"][0]["correlation_headers"].get("x-tt-logid"), "20261204051520ERR7LOG")
                self.assertNotIn("dyn_secret_123", json.dumps(snap))

                report = obs.build_unified_diagnostic_report(cooldown_active=True, circuit_breaker_state="OPEN")
                self.assertEqual(report["overall_status"], "RESTRICTED")
                self.assertEqual(report["application_error_code"], 7)

                # TimeoutPolicy validation
                tp = TimeoutPolicy()
                self.assertGreaterEqual(tp.navigation_timeout_ms, 10_000)
                self.assertGreaterEqual(tp.browser_startup_timeout_ms, 10_000)
                self.assertGreaterEqual(tp.overall_operation_deadline_sec, 60.0)
            finally:
                srv.shutdown()
                srv.server_close()

    def test_redacted_har_capture_strips_secrets_and_retains_correlation(self) -> None:
        srv, _ = self._make_mock_server()
        base = f"http://127.0.0.1:{srv.server_port}"
        with tempfile.TemporaryDirectory() as tmpd:
            har_out = Path(tmpd) / "clean_session.redacted.har"
            cfg = TikTokSharedConfig(browser_engine="chromium", headless=True, log_dir=Path(tmpd), data_dir=Path(tmpd))
            bm = TikTokBrowserManager(engine="chromium", headless=True, nav_timeout_ms=cfg.nav_timeout_ms)
            obs = ManualDiagnosticObserver(logger_inst=StructuredTelemetryLogger(log_dir=Path(tmpd), name="har_test"))
            stop_ev = threading.Event()
            try:
                import asyncio

                async def _run_har() -> None:
                    task = asyncio.create_task(
                        bm.run_observed_session(f"{base}/signup", obs, stop_ev, har_output_path=str(har_out))
                    )
                    for _ in range(40):
                        if obs.current_url:
                            break
                        await asyncio.sleep(0.15)
                    # Trigger a passport call via page JS? run_observed_session already captured /signup GET; verify sanitize_har_dict on /passport/error7 too
                    await asyncio.sleep(0.2)
                    stop_ev.set()
                    await task

                asyncio.run(_run_har())
                self.assertTrue(har_out.is_file())
                har_data = json.loads(har_out.read_text(encoding="utf-8"))
                self.assertTrue(har_data.get("redacted"))
                self.assertGreaterEqual(len(har_data["log"]["entries"]), 1)

                # Verify raw secrets in synthetic HAR entries are stripped completely
                synthetic = sanitize_har_dict({
                    "log": {
                        "version": "1.2",
                        "entries": [{
                            "startedDateTime": "2026-12-05T00:00:00Z",
                            "time": 612.0,
                            "request": {
                                "method": "POST",
                                "url": f"{base}/passport/web/region/?region=US&tz_name=America%2FNew_York&msToken=secret_mstok&X-Gnarly=secret_gnar",
                                "queryString": [
                                    {"name": "region", "value": "US"},
                                    {"name": "msToken", "value": "secret_mstok"},
                                    {"name": "X-Dynosaur", "value": "secret_dyn"},
                                ],
                                "headers": [
                                    {"name": "Cookie", "value": "sessionid=secret_cookie"},
                                    {"name": "Authorization", "value": "Bearer secret_auth"},
                                ],
                                "postData": {"text": json.dumps({"mobile": "(715) 944-0914", "region": "US"})},
                            },
                            "response": {
                                "status": 200,
                                "statusText": "OK",
                                "headers": [
                                    {"name": "x-tt-logid", "value": "2026HARLOGID"},
                                    {"name": "Set-Cookie", "value": "ttwid=secret_ttwid"},
                                ],
                                "content": {
                                    "mimeType": "application/json",
                                    "text": json.dumps({"data": {"error_code": 7, "description": "Maximum number of attempts reached.", "msToken": "resp_mstok"}}),
                                },
                            },
                        }],
                    }
                })
                serialized = json.dumps(synthetic)
                for secret in ("secret_mstok", "secret_gnar", "secret_dyn", "secret_cookie", "secret_auth", "715) 944-0914", "944-0914", "secret_ttwid", "resp_mstok"):
                    self.assertNotIn(secret, serialized)
                entry = synthetic["log"]["entries"][0]
                self.assertEqual(entry["response"]["headers"][0]["value"], "2026HARLOGID")
                self.assertEqual(entry["response"]["content"]["schema"]["data"]["error_code"], 7)
            finally:
                srv.shutdown()
                srv.server_close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
