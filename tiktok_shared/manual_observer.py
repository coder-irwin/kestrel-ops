#!/usr/bin/env python3
"""Observation-Only Real-Time Diagnostic Observer for Manual TikTok Sessions.

Captures sanitized browser, DOM state, console, /passport/ HTTP/app error, and
timeline telemetry without reading inputs, cookies, tokens, passwords, or OTPs.
"""

from __future__ import annotations

from datetime import datetime, timezone
import inspect
import secrets
import threading
import time
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

try:
    from .error_classifier import (
        DIAGNOSTIC_SCHEMA_VERSION,
        classify_diagnostic_event,
        classify_failure,
        detect_attempt_limit_phrase,
        detect_captcha_phrase,
        distinguish_error_origin,
        is_auxiliary_endpoint,
    )
    from .structured_logger import (
        StructuredTelemetryLogger,
        extract_redacted_schema,
        sanitize_headers,
        sanitize_text,
        sanitize_url,
        structured_logger as default_logger,
    )
    from .telemetry import telemetry
except ImportError:
    from error_classifier import (
        DIAGNOSTIC_SCHEMA_VERSION,
        classify_diagnostic_event,
        classify_failure,
        detect_attempt_limit_phrase,
        detect_captcha_phrase,
        distinguish_error_origin,
        is_auxiliary_endpoint,
    )
    from structured_logger import (
        StructuredTelemetryLogger,
        extract_redacted_schema,
        sanitize_headers,
        sanitize_text,
        sanitize_url,
        structured_logger as default_logger,
    )
    from telemetry import telemetry


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ManualDiagnosticObserver:
    """Thread-safe 5-layer passive observer for Playwright Browser/Page."""

    def __init__(
        self,
        logger_inst: Optional[StructuredTelemetryLogger] = None,
        proxy_status: Optional[Dict[str, Any]] = None,
        project_name: str = "tiktok_shared",
        signup_mode: str = "manual",
        operation_correlation_id: Optional[str] = None,
    ):
        self._logger = logger_inst or default_logger
        self._lock = threading.Lock()
        self._req_starts: Dict[int, float] = {}
        self._attached_pages: set[int] = set()
        self._last_dom_signature: str = ""

        self.schema_version: str = DIAGNOSTIC_SCHEMA_VERSION
        self.project_name: str = project_name
        self.signup_mode: str = signup_mode
        self.operation_correlation_id: str = operation_correlation_id or f"op-{secrets.token_hex(6)}"
        self.current_state: str = "INITIALIZED"

        self.browser_connected: bool = False
        self.browser_engine: str = ""
        self.browser_version: str = ""
        self.actual_timezone: str = ""
        self.crashed: bool = False

        self.proxy_status: Dict[str, Any] = proxy_status or {
            "provider": "DataImpulse",
            "connected": False,
            "error_category": "NOT_PROBED",
        }
        self.current_url: str = ""
        self.send_code_button: str = "absent"  # "enabled" | "disabled" | "absent"
        self.captcha_visible: bool = False
        self.validation_messages: List[str] = []
        self.restriction_active: bool = False

        self.http_status_counts: Dict[str, int] = {}
        self.recent_network_events: List[Dict[str, Any]] = []
        self.console_errors: List[Dict[str, Any]] = []
        self.failed_requests: List[Dict[str, Any]] = []
        self.restriction_events: List[Dict[str, Any]] = []
        self.auxiliary_events: List[Dict[str, Any]] = []
        self.timeline: List[Dict[str, Any]] = []

    def set_proxy_status(self, proxy_info: Dict[str, Any]) -> None:
        clean_info = {
            "provider": proxy_info.get("provider", "DataImpulse"),
            "configured": bool(proxy_info.get("configured")),
            "connected": bool(proxy_info.get("connected")),
            "sticky_session_id": proxy_info.get("sticky_session_id"),
            "exit_ip": proxy_info.get("exit_ip"),
            "country": proxy_info.get("country"),
            "org_asn": proxy_info.get("org_asn"),
            "asn_classification": proxy_info.get("asn_classification"),
            "latency_ms": proxy_info.get("latency_ms"),
            "error_category": proxy_info.get("error_category", "NONE"),
        }
        with self._lock:
            self.proxy_status = clean_info
        cat = "PROXY_ERROR" if not clean_info["connected"] and clean_info["configured"] else "INFO"
        self._add_timeline("proxy_status", cat, f"Proxy {clean_info['provider']} connected={clean_info['connected']}", clean_info)

    def _add_timeline(self, event: str, category: str, summary: str, detail: Optional[Dict[str, Any]] = None) -> None:
        safe_summary = sanitize_text(summary)[:220]
        entry = {
            "timestamp": _utc_now(),
            "event": event,
            "category": category,
            "summary": safe_summary,
        }
        with self._lock:
            self.timeline.append(entry)
            if len(self.timeline) > 120:
                self.timeline = self.timeline[-120:]
        level = "WARNING" if category not in ("INFO", "HTTP_OK", "DOM_READY") else "INFO"
        self._logger.emit(event, level=level, message=safe_summary, category=category, **(detail or {}))

    def attach(self, browser: Any, page: Any, engine: str, version: str, actual_timezone: str = "") -> None:
        """Attaches passive Playwright listeners without touching inputs or cookies."""
        with self._lock:
            self.browser_connected = True
            self.browser_engine = engine
            self.browser_version = version
            self.actual_timezone = actual_timezone
            self.crashed = False

        self._add_timeline("browser_attached", "INFO", f"Attached manual observer to {engine} ({version})", {"engine": engine, "version": version, "timezone": actual_timezone})

        if browser is not None:
            def _on_disc(*_args: Any) -> None:
                with self._lock:
                    self.browser_connected = False
                telemetry.record_session_expiration()
                self._add_timeline("browser_disconnected", "BROWSER_ERROR", f"Browser disconnected ({engine})")

            browser.on("disconnected", _on_disc)

        self._attach_page(page)

    def mark_disconnected(self, summary: str = "Manual browser session closed") -> None:
        with self._lock:
            was_connected = self.browser_connected
            self.browser_connected = False
        if was_connected:
            self._add_timeline("session_stopped", "INFO", summary)

    def _attach_page(self, page: Any) -> None:
        if page is None or id(page) in self._attached_pages:
            return
        self._attached_pages.add(id(page))

        def _on_close(*_args: Any) -> None:
            with self._lock:
                self.browser_connected = False
            self._add_timeline("page_closed", "BROWSER_ERROR", "Manual browser page closed")

        def _on_crash(*_args: Any) -> None:
            with self._lock:
                self.crashed = True
                self.browser_connected = False
            telemetry.record_session_expiration()
            self._add_timeline("page_crashed", "BROWSER_ERROR", "Browser page crashed unexpectedly")

        def _on_nav(frame: Any) -> None:
            try:
                if frame == page.main_frame:
                    clean_u = sanitize_url(frame.url)
                    with self._lock:
                        self.current_url = clean_u
                    self._add_timeline("navigation", "INFO", f"Navigated to {clean_u}", {"url": clean_u})
            except Exception:
                pass

        def _on_console(msg: Any) -> None:
            try:
                if msg.type in ("error", "warning"):
                    txt = sanitize_text(msg.text)[:220]
                    rec = {"timestamp": _utc_now(), "type": msg.type, "text": txt, "category": "BROWSER_ERROR" if msg.type == "error" else "INFO"}
                    with self._lock:
                        self.console_errors.append(rec)
                        if len(self.console_errors) > 60:
                            self.console_errors = self.console_errors[-60:]
                    if msg.type == "error":
                        self._add_timeline("console_error", "BROWSER_ERROR", txt)
            except Exception:
                pass

        def _on_req(req: Any) -> None:
            with self._lock:
                self._req_starts[id(req)] = time.time()

        def _on_req_failed(req: Any) -> None:
            try:
                with self._lock:
                    t0 = self._req_starts.pop(id(req), None)
                dur_ms = round((time.time() - t0) * 1000, 1) if t0 else None
                endpoint = sanitize_url(req.url)
                hostname = urlparse(endpoint).hostname or ""
                failure_txt = sanitize_text(str(req.failure or "Request failed"))
                cat = classify_diagnostic_event(failure_reason=failure_txt, endpoint=endpoint, method=req.method)
                item = {
                    "timestamp": _utc_now(),
                    "operation_correlation_id": self.operation_correlation_id,
                    "hostname": hostname,
                    "method": req.method,
                    "endpoint": endpoint,
                    "failure": failure_txt,
                    "duration_ms": dur_ms,
                    "category": cat,
                }
                with self._lock:
                    self.failed_requests.append(item)
                    if len(self.failed_requests) > 60:
                        self.failed_requests = self.failed_requests[-60:]
                    if cat == "AUXILIARY_FAILURE":
                        self.auxiliary_events.append(item)
                        if len(self.auxiliary_events) > 40:
                            self.auxiliary_events = self.auxiliary_events[-40:]
                telemetry.record_request_failure()
                self._add_timeline("request_failed", cat, f"{req.method} {endpoint} failed: {failure_txt}", item)
            except Exception:
                pass

        def _on_resp(resp: Any) -> None:
            try:
                req = resp.request
                with self._lock:
                    t0 = self._req_starts.pop(id(req), None)
                dur_ms = round((time.time() - t0) * 1000, 1) if t0 else None
                status = int(resp.status)
                endpoint = sanitize_url(resp.url)
                hostname = urlparse(endpoint).hostname or ""
                raw_headers = dict(resp.headers) if resp.headers else {}
                corr_headers = sanitize_headers(raw_headers)
                ctype = (raw_headers.get("content-type", "")).split(";")[0].strip().lower()

                telemetry.record_http_status(status)
                with self._lock:
                    sk = str(status)
                    self.http_status_counts[sk] = self.http_status_counts.get(sk, 0) + 1

                is_passport = "/passport/" in endpoint
                is_signup = "/signup" in endpoint
                is_aux = is_auxiliary_endpoint(endpoint, method=req.method)
                if not (is_passport or is_signup or status >= 400):
                    return

                endpoint_role = "passport" if is_passport else ("auxiliary" if is_aux else "signup")

                def _finalize_resp(
                    err_code: Optional[Any],
                    msg_txt: str,
                    schema_obj: Any = None,
                ) -> None:
                    origin = distinguish_error_origin(status, err_code, msg_txt)
                    cat = classify_diagnostic_event(
                        status_code=status,
                        error_code=err_code,
                        message_text=msg_txt,
                        endpoint=endpoint,
                        method=req.method,
                    )
                    taxonomy = (
                        classify_failure(
                            status_code=status,
                            error_code=err_code,
                            message_text=msg_txt,
                            endpoint=endpoint,
                            method=req.method,
                        ).to_dict()
                        if (origin != "OK" or is_aux)
                        else None
                    )
                    ev = {
                        "timestamp": _utc_now(),
                        "operation_correlation_id": self.operation_correlation_id,
                        "hostname": hostname,
                        "method": req.method,
                        "endpoint": endpoint,
                        "endpoint_role": endpoint_role,
                        "status": status,
                        "duration_ms": dur_ms,
                        "content_type": ctype,
                        "correlation_headers": corr_headers,
                        "error_code": err_code,
                        "message": msg_txt,
                        "response_schema": schema_obj,
                        "error_origin": origin,
                        "category": cat,
                        "taxonomy": taxonomy,
                        "is_passport": is_passport,
                    }
                    with self._lock:
                        self.recent_network_events.append(ev)
                        if len(self.recent_network_events) > 80:
                            self.recent_network_events = self.recent_network_events[-80:]
                        if cat == "AUXILIARY_FAILURE":
                            self.auxiliary_events.append(ev)
                            if len(self.auxiliary_events) > 40:
                                self.auxiliary_events = self.auxiliary_events[-40:]
                        elif cat in ("HTTP_RATE_LIMIT", "HTTP_ACCESS_RESTRICTION", "VERIFICATION_RESTRICTED", "VERIFICATION_REJECTED", "APPLICATION_ERROR"):
                            self.restriction_events.append(ev)
                            if cat in ("HTTP_RATE_LIMIT", "HTTP_ACCESS_RESTRICTION", "VERIFICATION_RESTRICTED") or (
                                is_passport and err_code not in (None, 0, "0", "")
                            ):
                                self.restriction_active = True
                            if len(self.restriction_events) > 40:
                                self.restriction_events = self.restriction_events[-40:]

                    if cat in ("HTTP_RATE_LIMIT", "HTTP_ACCESS_RESTRICTION", "VERIFICATION_RESTRICTED"):
                        telemetry.record_attempt_limit()

                    self._add_timeline(
                        "passport_response" if is_passport else ("auxiliary_response" if is_aux else "http_response"),
                        cat if origin != "OK" else "INFO",
                        f"{req.method} {endpoint} -> HTTP {status} [{origin}/{cat}] ({dur_ms}ms)",
                        ev,
                    )

                if is_passport and "json" in ctype:
                    if inspect.iscoroutinefunction(resp.json):
                        import asyncio

                        async def _read_async_json() -> None:
                            ec, mt, schema_obj = None, "", None
                            try:
                                payload = await resp.json()
                                if isinstance(payload, dict):
                                    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
                                    ec = data.get("error_code") if data.get("error_code") is not None else payload.get("error_code")
                                    mt = sanitize_text(data.get("description") or payload.get("message") or "")[:180]
                                    schema_obj = extract_redacted_schema(payload)
                            except Exception:
                                pass
                            _finalize_resp(ec, mt, schema_obj)

                        try:
                            asyncio.get_running_loop().create_task(_read_async_json())
                            return
                        except Exception:
                            pass
                    else:
                        ec, mt, schema_obj = None, "", None
                        try:
                            payload = resp.json()
                            if isinstance(payload, dict):
                                data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
                                ec = data.get("error_code") if data.get("error_code") is not None else payload.get("error_code")
                                mt = sanitize_text(data.get("description") or payload.get("message") or "")[:180]
                                schema_obj = extract_redacted_schema(payload)
                        except Exception:
                            pass
                        _finalize_resp(ec, mt, schema_obj)
                        return

                _finalize_resp(None, "", None)
            except Exception:
                pass

        page.on("close", _on_close)
        page.on("crash", _on_crash)
        page.on("framenavigated", _on_nav)
        page.on("console", _on_console)
        page.on("request", _on_req)
        page.on("requestfailed", _on_req_failed)
        page.on("response", _on_resp)

    _DOM_PROBE_JS = """() => {
        const sendBtns = Array.from(document.querySelectorAll('button'))
            .filter(b => /send\\s*code/i.test((b.innerText || '').trim()));
        let btnState = 'absent';
        if (sendBtns.length > 0) {
            btnState = sendBtns[0].disabled ? 'disabled' : 'enabled';
        }
        const alertSelectors = "[role='alert'], [class*='error'], [class*='Error'], #status-msg, [id*='msg']";
        const texts = [];
        for (const el of document.querySelectorAll(alertSelectors)) {
            if (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA') continue;
            const t = (el.innerText || '').trim();
            if (t && t.length <= 220 && !texts.includes(t)) texts.push(t);
            if (texts.length >= 5) break;
        }
        const captcha = !!document.querySelector("#captcha-verify-image, .captcha-verify-container, iframe[src*='captcha']");
        const bodyLow = ((document.body && document.body.innerText) || '').toLowerCase();
        return { url: location.href, btnState, texts, captcha, hasLimitText: bodyLow.includes('maximum number of attempts reached') };
    }"""

    def _apply_dom_snapshot(self, snap: Dict[str, Any]) -> None:
        clean_u = sanitize_url(snap.get("url"))
        btn_state = snap.get("btnState", "absent")
        msgs = [sanitize_text(t) for t in (snap.get("texts") or []) if t]
        captcha_vis = bool(snap.get("captcha")) or any(detect_captcha_phrase(m) for m in msgs)
        limit_hit = bool(snap.get("hasLimitText")) or any(detect_attempt_limit_phrase(m) for m in msgs)

        sig = f"{clean_u}|{btn_state}|{captcha_vis}|{limit_hit}|{'|'.join(msgs)}"
        changed = sig != self._last_dom_signature
        self._last_dom_signature = sig

        with self._lock:
            if clean_u:
                self.current_url = clean_u
            self.send_code_button = btn_state
            self.captcha_visible = captcha_vis
            self.validation_messages = msgs
            if limit_hit:
                self.restriction_active = True

        if changed:
            if limit_hit:
                ev = {
                    "timestamp": _utc_now(),
                    "method": "DOM",
                    "endpoint": clean_u,
                    "status": None,
                    "duration_ms": None,
                    "error_code": None,
                    "message": "Maximum number of attempts reached. Try again later.",
                    "error_origin": "APPLICATION_ERROR",
                    "category": "VERIFICATION_RESTRICTED",
                }
                with self._lock:
                    self.restriction_events.append(ev)
                self._add_timeline("dom_restriction_observed", "VERIFICATION_RESTRICTED", "DOM displays attempt-limit restriction banner")
            elif msgs:
                cat = classify_diagnostic_event(message_text=" ".join(msgs), is_form_validation=True)
                self._add_timeline("dom_validation_observed", cat, f"DOM alert ({btn_state}): {msgs[0]}")
            else:
                self._add_timeline("dom_state_change", "DOM_READY", f"URL={clean_u} SendCode={btn_state} Captcha={captcha_vis}")

    def poll_dom_state(self, page: Any) -> None:
        """Passively reads Send-code enabled state & sanitized alert banners; NEVER reads <input> values."""
        if page is None or page.is_closed():
            with self._lock:
                self.browser_connected = False
            return
        try:
            snap = page.evaluate(self._DOM_PROBE_JS)
            self._apply_dom_snapshot(snap)
        except Exception:
            pass

    async def poll_dom_state_async(self, page: Any) -> None:
        """Async variant for `async_playwright()` manual sessions."""
        if page is None or page.is_closed():
            with self._lock:
                self.browser_connected = False
            return
        try:
            snap = await page.evaluate(self._DOM_PROBE_JS)
            self._apply_dom_snapshot(snap)
        except Exception:
            pass

    def set_state(self, state_name: str) -> None:
        with self._lock:
            self.current_state = state_name

    def get_snapshot(self) -> Dict[str, Any]:
        """Returns a complete thread-safe sanitized 5-layer telemetry snapshot for the dashboard."""
        with self._lock:
            return {
                "schema_version": self.schema_version,
                "project_name": self.project_name,
                "signup_mode": self.signup_mode,
                "current_state": self.current_state,
                "operation_correlation_id": self.operation_correlation_id,
                "security_redaction_status": "ACTIVE_ALLOWLIST_AND_RECURSIVE_SCRUB",
                "browser": {
                    "connected": self.browser_connected,
                    "engine": self.browser_engine,
                    "version": self.browser_version,
                    "actual_timezone": self.actual_timezone,
                    "crashed": self.crashed,
                },
                "proxy": dict(self.proxy_status),
                "page_state": {
                    "current_url": self.current_url,
                    "send_code_button": self.send_code_button,
                    "captcha_visible": self.captcha_visible,
                    "validation_messages": list(self.validation_messages),
                    "restriction_active": self.restriction_active,
                },
                "http_status_counts": dict(self.http_status_counts),
                "recent_network_events": list(self.recent_network_events[-25:]),
                "console_errors": list(self.console_errors[-25:]),
                "failed_requests": list(self.failed_requests[-25:]),
                "restriction_events": list(self.restriction_events[-20:]),
                "auxiliary_events": list(self.auxiliary_events[-20:]),
                "timeline": list(self.timeline[-40:]),
            }

    def build_unified_diagnostic_report(
        self,
        *,
        cooldown_active: bool = False,
        circuit_breaker_state: str = "CLOSED",
        retry_eligible: bool = False,
    ) -> Dict[str, Any]:
        """Builds Section 10 Unified Diagnostic Report using standardized health statuses."""
        snap = self.get_snapshot()
        last_res = snap["restriction_events"][-1] if snap["restriction_events"] else None
        last_net = snap["recent_network_events"][-1] if snap["recent_network_events"] else None
        px = snap["proxy"]
        br = snap["browser"]
        pg = snap["page_state"]

        err_cat = (last_res or {}).get("category") or (
            px.get("error_category") if px.get("configured") and not px.get("connected") else "NONE"
        )
        app_err_code = (last_res or {}).get("error_code")

        if br["crashed"] or (not br["connected"] and self.current_state in ("SUBMISSION_PENDING", "FAILED")):
            overall = "FAILED"
        elif snap["page_state"]["restriction_active"] or err_cat in ("VERIFICATION_RESTRICTED", "HTTP_ACCESS_RESTRICTION", "HTTP_RATE_LIMIT", "PLATFORM_ATTEMPT_LIMIT", "PLATFORM_APPLICATION_ERROR", "HTTP_FORBIDDEN", "HTTP_RATE_LIMIT"):
            overall = "RESTRICTED"
        elif px.get("configured") and not px.get("connected"):
            overall = "BLOCKED"
        elif pg["captcha_visible"] or pg["send_code_button"] == "enabled" or self.current_state in ("USER_INPUT_READY", "VERIFICATION_REQUIRED"):
            overall = "AWAITING_USER_ACTION"
        elif snap["failed_requests"] or snap["console_errors"]:
            overall = "DEGRADED"
        else:
            overall = "HEALTHY"

        return {
            "schema_version": self.schema_version,
            "project_name": snap["project_name"],
            "overall_status": overall,
            "browser_engine": br["engine"],
            "browser_version": br["version"],
            "signup_mode": snap["signup_mode"],
            "current_state": snap["current_state"],
            "operation_correlation_id": snap["operation_correlation_id"],
            "browser_lifecycle_status": "CRASHED" if br["crashed"] else ("CONNECTED" if br["connected"] else "IDLE"),
            "network_health": "ERROR" if px.get("configured") and not px.get("connected") else ("ONLINE" if px.get("connected") else "IDLE"),
            "proxy_health": px,
            "request_response_timing_ms": (last_net or {}).get("duration_ms"),
            "error_category": err_cat,
            "application_error_code": app_err_code,
            "retry_eligibility": retry_eligible,
            "cooldown_status": "ACTIVE" if cooldown_active else "CLEAR",
            "circuit_breaker_status": circuit_breaker_state,
            "diagnostic_capture_status": "ACTIVE" if br["connected"] else "STANDBY",
            "security_redaction_status": snap["security_redaction_status"],
        }
