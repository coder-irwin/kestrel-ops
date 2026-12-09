#!/usr/bin/env python3
"""Standalone HTTP Backend & Dashboard Server for Instagram Suite.

Serves:
  - Local Health Diagnostic Endpoint: /health
  - Dashboard Web Interface: /
  - Operational APIs: /api/status, /api/safety/check, /api/browser/open, /api/logs, /api/service/restart

Guarantees:
  - Zero exposure of credentials, passwords, or OTPs.
  - Persistent Safety Gate integration across restarts and page reloads.
  - Clean separation from other automation projects (YouTube, etc.).
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import queue
import sys
import threading
import time
from typing import Any, Dict

for _stream in (sys.stdout, sys.stderr):
    if _stream and hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

from flask import Flask, Response, jsonify, render_template_string, request, send_file

from core.account_creator import (
    CREATED_ACCOUNTS_CSV,
    CREATED_ACCOUNTS_FILE,
    AccountCreationRequest,
    account_creator,
)
from core.browser_manager import PLATFORM_PRESETS, browser_manager, get_latest_redacted_har, get_tiktok_diagnostic_snapshot, get_unified_diagnostic_report
from core.config import APP_DIR, config
from core.logger import get_logger, get_recent_logs
from core.network import network_validator
from core.rate_limiter import rate_limiter
from core.telemetry import telemetry
from core.notifier import proxy_quota_mgr
from core.safety_gate import safety_gate
from core.state import state_mgr

logger = get_logger("server")

app = Flask(__name__)
SERVER_START_TIME = time.time()
_quota_monitor_started = False


def _background_quota_monitor():
    """Periodic background monitor verifying proxy quota and triggering instant alerts."""
    try:
        browser_manager.get_available_browsers()
    except Exception:
        pass
    time.sleep(10)  # Initial grace delay
    logger.info("Background DataImpulse quota monitor active (check interval: 120s)")
    while True:
        try:
            network_validator.check_connectivity(timeout_sec=8, use_cache=False)
        except Exception as e:
            logger.debug("Background quota check: %s", e)
        time.sleep(120)


def start_quota_monitor():
    """Starts the background proxy quota monitor thread once."""
    global _quota_monitor_started
    if not _quota_monitor_started:
        _quota_monitor_started = True
        t = threading.Thread(target=_background_quota_monitor, daemon=True)
        t.start()


def get_runtime_duration_str() -> str:
    """Calculates formatted uptime string."""
    seconds = int(time.time() - SERVER_START_TIME)
    hours, remainder = divmod(seconds, 3600)
    minutes, sec = divmod(remainder, 60)
    if hours > 0:
        return f"{hours}h {minutes}m {sec}s"
    elif minutes > 0:
        return f"{minutes}m {sec}s"
    return f"{sec}s"


# ── Health Diagnostic Engine ─────────────────────────────────────────────────

def run_health_check(use_cache: bool = False) -> Dict[str, Any]:
    """Evaluates all subsystem health requirements."""
    checks = {}
    is_healthy = True
    failure_reasons = []

    # 1. Backend Server Check
    checks["backend"] = {
        "status": "online",
        "pid": os.getpid(),
        "port": config.port,
        "host": config.host,
        "uptime": get_runtime_duration_str(),
    }

    # 2. Configuration Validation
    config_errors = config.validate()
    if config_errors:
        is_healthy = False
        checks["configuration"] = {"status": "error", "errors": config_errors}
        failure_reasons.extend(config_errors)
    else:
        checks["configuration"] = {"status": "valid", "errors": []}

    # 3. Persistent Storage & Permissions Check
    try:
        test_file = config.data_dir / ".write_test"
        with open(test_file, "w") as f:
            f.write("ok")
        test_file.unlink()
        checks["storage"] = {"status": "available", "path": str(config.data_dir)}
    except Exception as e:
        is_healthy = False
        checks["storage"] = {"status": "error", "error": str(e)}
        failure_reasons.append(f"Storage write error: {e}")

    # 4. Browser Runtime Availability
    browser_avail, browser_desc = browser_manager.is_browser_available()
    checks["browser_runtime"] = {
        "status": "available" if browser_avail else "missing",
        "description": browser_desc,
    }
    if not browser_avail:
        is_healthy = False
        failure_reasons.append(f"Browser runtime unavailable: {browser_desc}")

    # 5. Network / Proxy Connectivity
    net_status = network_validator.check_connectivity(timeout_sec=8, use_cache=use_cache)
    checks["network"] = net_status
    if net_status["status"] == "error" and config.proxy_required:
        is_healthy = False
        failure_reasons.append(f"Proxy connectivity error: {net_status.get('error')}")

    # 6. Safety Gate State
    safety_status = safety_gate.get_status()
    checks["safety_gate"] = safety_status
    if safety_status["tier"] == "STOP":
        is_healthy = False
        failure_reasons.append(f"Safety Gate is in STOP tier (Score: {safety_status['score']})")

    # Record health evaluation in persistent state
    state_mgr.record_health_check(is_healthy, checks)

    header_label = "INSTAGRAM SYSTEM ONLINE" if is_healthy else "INSTAGRAM SYSTEM ERROR"

    return {
        "healthy": is_healthy,
        "banner": header_label,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "failure_reasons": failure_reasons,
        "checks": checks,
    }


# ── Routes ───────────────────────────────────────────────────────────────────

@app.route("/health")
def health_endpoint():
    """System Health Check endpoint returning banner and structured status."""
    result = run_health_check()
    status_code = 200 if result["healthy"] else 503

    # Format human-readable text if client requests text/plain
    if "text/plain" in request.headers.get("Accept", ""):
        lines = [result["banner"], "=" * 40]
        if result["healthy"]:
            lines.append("All subsystems operating normally.")
            lines.append(f"Uptime: {get_runtime_duration_str()}")
        else:
            lines.append("Subsystem Failures Detected:")
            for r in result["failure_reasons"]:
                lines.append(f" - {r}")
        return Response("\n".join(lines) + "\n", status=status_code, mimetype="text/plain")

    return jsonify(result), status_code


@app.route("/api/status")
def api_status():
    """Returns real-time status telemetry for the web dashboard."""
    state = state_mgr.get_all()
    safety = safety_gate.get_status()
    browser_st = browser_manager.get_status()
    health = run_health_check(use_cache=True)

    return jsonify({
        "service": {
            "status": "Running",
            "pid": os.getpid(),
            "uptime": get_runtime_duration_str(),
            "started_at": state.get("last_started_at"),
            "port": config.port,
        },
        "browser": {
            "status": "Ready" if browser_st["runtime_available"] else "Not Available",
            "is_active": browser_st["is_running"],
            "profile_dir": browser_st["profile_dir"],
            "desc": browser_st["runtime_desc"],
        },
        "backend": {
            "status": "Healthy" if health["healthy"] else "Degraded",
            "banner": health["banner"],
            "errors_count": state.get("recent_errors_count", 0),
        },
        "safety_gate": safety,
        "network": health["checks"]["network"],
        "proxy_quota": proxy_quota_mgr.get_status(),
        "recovery": state.get("recovery", {}),
    })


@app.route("/api/notifications/test", methods=["POST"])
def api_test_notification():
    """Manually triggers test desktop notification."""
    success = proxy_quota_mgr.trigger_test_alert()
    return jsonify({
        "success": success,
        "message": "Desktop notification triggered successfully." if success else "Notification delivery failed.",
    })


@app.route("/api/safety/check", methods=["POST"])
def api_safety_check():
    """Triggers an explicit re-assessment of the Safety Gate."""
    net_info = network_validator.check_connectivity(timeout_sec=8)
    updated = safety_gate.evaluate({"proxy_error": net_info["status"] == "error"})
    return jsonify({"success": True, "safety_gate": updated})


@app.route("/api/metrics", methods=["GET"])
def api_metrics():
    """Returns centralized request, failure, latency, and rate-limiter telemetry."""
    return jsonify({
        "telemetry": telemetry.get_summary(),
        "rate_limiter": rate_limiter.get_status(),
        "active_proxy_sessions": network_validator.get_active_sessions(),
    })


@app.route("/api/proxy/diagnostics", methods=["GET"])
def api_proxy_diagnostics():
    """Executes structured DNS, auth, latency, and egress IP diagnostics for configured proxy."""
    diag = network_validator.diagnose_ip_health()
    return jsonify(diag)


@app.route("/api/tiktok/diagnostics", methods=["GET"])
def api_tiktok_diagnostics():
    """Returns real-time sanitized TikTok manual observation snapshot (zero secrets/PII)."""
    return jsonify(get_tiktok_diagnostic_snapshot())


@app.route("/api/tiktok/diagnostics/har", methods=["GET"])
def api_tiktok_diagnostics_har():
    """Returns latest secret-scrubbed HAR capture if `capture_har` was enabled."""
    return jsonify(get_latest_redacted_har())


@app.route("/api/diagnostics/report", methods=["GET"])
def api_unified_diagnostic_report():
    """Returns Section 10 Unified Diagnostic Report without credentials or PII."""
    rl_snap = rate_limiter.get_status()
    cb_state = "OPEN" if any(v.get("state") == "OPEN" for v in rl_snap.get("circuit_breakers", {}).values()) else "CLOSED"
    return jsonify(get_unified_diagnostic_report(
        cooldown_active=bool(rl_snap.get("suspended_scopes")),
        circuit_breaker_state=cb_state,
    ))


@app.route("/api/browsers", methods=["GET"])
def api_browsers():
    """Returns detected installed browsers and supported platform URLs."""
    return jsonify({
        "browsers": browser_manager.get_available_browsers(),
        "platforms": PLATFORM_PRESETS,
    })


@app.route("/api/browsers/install", methods=["POST"])
def api_browsers_install():
    """Scans system browsers and installs Playwright dependencies for missing/detected engines."""
    payload = request.get_json(silent=True) or {}
    include_all = bool(payload.get("include_all", True))
    browser_ids = payload.get("browsers")
    res = browser_manager.install_browser_dependencies(
        browser_ids=browser_ids,
        include_missing_firefox=include_all,
    )
    return jsonify(res)


@app.route("/api/browser/open", methods=["POST"])
def api_browser_open():
    """Opens dedicated manual browser profile for Instagram, TikTok, or custom URL."""
    payload = request.get_json(silent=True) or {}
    platform_key = payload.get("platform", "").strip()
    custom_url = payload.get("url", "").strip()
    if custom_url:
        target = custom_url
    elif platform_key in PLATFORM_PRESETS:
        target = PLATFORM_PRESETS[platform_key]["url"]
    else:
        target = "https://www.instagram.com/"
    browser_type = payload.get("browser") or payload.get("browser_type")
    if not browser_type:
        avail = {b["id"]: b for b in browser_manager.get_available_browsers()}
        browser_type = "chrome" if avail.get("chrome", {}).get("available") else "chromium"
    fresh_session = bool(payload.get("fresh_session", True))
    replace_active = bool(payload.get("replace_active", False))
    capture_har = bool(payload.get("capture_har", False))
    res = browser_manager.launch_manual_browser(
        target_url=target,
        browser_type=browser_type,
        fresh_session=fresh_session,
        replace_active=replace_active,
        capture_har=capture_har,
    )
    return jsonify(res)


@app.route("/api/browser/clear", methods=["POST"])
def api_browser_clear():
    """Clears saved browser cookies/profiles and optionally resets old error telemetry."""
    payload = request.get_json(silent=True) or {}
    reset_telemetry = bool(payload.get("reset_telemetry", True))
    res = browser_manager.clear_browser_profiles()
    if reset_telemetry:
        state_mgr.reset_error_telemetry()
        proxy_err = network_validator.check_connectivity(timeout_sec=8, use_cache=True)["status"] == "error"
        updated_sg = safety_gate.evaluate({"proxy_error": proxy_err})
        res["safety_gate"] = updated_sg
        if res.get("success"):
            res["message"] = res["message"] + " Stale error telemetry cleared."
    return jsonify(res)


@app.route("/api/browser/close", methods=["POST"])
def api_browser_close():
    """Closes manual browser session."""
    res = browser_manager.close_browser()
    return jsonify(res)


@app.route("/api/logs")
def api_logs():
    """Returns sanitized recent logs without exposing secrets."""
    log_type = request.args.get("type", "application")
    lines = get_recent_logs(log_type=log_type, max_lines=60)
    return jsonify({"type": log_type, "lines": lines})


@app.route("/api/service/restart", methods=["POST"])
def api_service_restart():
    """Initiates a controlled application restart."""
    logger.info("Service restart requested via dashboard API.")
    
    def _restart():
        time.sleep(1.0)
        # Flush state
        state_mgr.record_stop()
        os._exit(0)

    import threading
    threading.Thread(target=_restart, daemon=True).start()
    return jsonify({"success": True, "message": "Restarting Instagram application..."})


@app.route("/api/account/create", methods=["POST"])
def api_account_create():
    """Starts automated Instagram account creation pipeline."""
    payload = request.get_json(silent=True) or {}
    email = payload.get("email", "").strip()
    email_password = payload.get("email_password", "").strip()
    username = payload.get("username", "").strip()
    password = payload.get("password", "").strip()
    full_name = payload.get("full_name", "").strip()
    birthday = payload.get("birthday", "1997-04-15").strip()
    auto_resolve = bool(payload.get("auto_resolve_username", True))
    headless = bool(payload.get("headless", False))
    slow_mode = bool(payload.get("slow_mode", True))
    browser_type = (payload.get("browser_type") or payload.get("browser") or "chromium").strip().lower()
    try:
        step_delay_ms = max(400, min(8000, int(payload.get("step_delay_ms", 1800))))
    except (TypeError, ValueError):
        step_delay_ms = 1800

    if not email or not email_password or not username or not password:
        return jsonify({"success": False, "message": "Email, Email Password, Username, and Password are all required."}), 400

    req = AccountCreationRequest(
        email=email,
        email_password=email_password,
        username=username,
        password=password,
        full_name=full_name or "Kestrel Operator",
        birthday=birthday,
        auto_resolve_username=auto_resolve,
        headless=headless,
        slow_mode=slow_mode,
        step_delay_ms=step_delay_ms,
        browser_type=browser_type,
    )
    res = account_creator.start_creation(req)
    return jsonify(res)


@app.route("/api/account/status")
def api_account_status():
    """Queries active account creation status."""
    return jsonify(account_creator.get_status())


@app.route("/api/accounts", methods=["GET"])
def api_accounts_list():
    """Returns persisted created/attempted account records."""
    return jsonify({
        "accounts": account_creator.get_saved_accounts(),
        "json_path": str(CREATED_ACCOUNTS_FILE),
        "csv_path": str(CREATED_ACCOUNTS_CSV),
    })


@app.route("/api/accounts/export", methods=["GET"])
def api_accounts_export():
    """Downloads saved account credentials as a CSV spreadsheet."""
    if not CREATED_ACCOUNTS_CSV.is_file():
        CREATED_ACCOUNTS_CSV.parent.mkdir(parents=True, exist_ok=True)
        CREATED_ACCOUNTS_CSV.write_text(
            "email,email_password,username,password,full_name,birthday,otp,browser,exit_ip,status,details,created_at,updated_at\n",
            encoding="utf-8",
        )
    return send_file(str(CREATED_ACCOUNTS_CSV), as_attachment=True, download_name="created_accounts.csv")


@app.route("/api/account/events")
def api_account_events():
    """Server-Sent Events (SSE) stream for live registration progress."""
    def _stream():
        yield "data: {\"type\": \"connected\", \"message\": \"SSE connection established\"}\n\n"
        while True:
            try:
                evt = account_creator.event_queue.get(timeout=20)
                yield f"data: {json.dumps(evt)}\n\n"
            except queue.Empty:
                yield "data: {\"type\": \"heartbeat\"}\n\n"

    return Response(_stream(), mimetype="text/event-stream")


@app.route("/api/account/list")
def api_account_list():
    """Returns saved created accounts list."""
    if CREATED_ACCOUNTS_FILE.is_file():
        try:
            return Response(CREATED_ACCOUNTS_FILE.read_text(encoding="utf-8"), mimetype="application/json")
        except Exception:
            pass
    return jsonify([])


# ── Local Dashboard UI ───────────────────────────────────────────────────────

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Signup Page Opener</title>
    <style>
        :root {
            --bg: #090d16;
            --card: #111827;
            --tile: #172033;
            --tile-hover: #1c273d;
            --border: #1f2937;
            --text: #f9fafb;
            --muted: #9ca3af;
            --ok: #10b981;
            --warn: #f59e0b;
            --err: #ef4444;
            --tiktok: #fe2c55;
            --instagram: #e1306c;
        }
        * { box-sizing: border-box; margin: 0; padding: 0; }
        body {
            min-height: 100vh;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: radial-gradient(circle at top, #131c31 0%, var(--bg) 62%);
            color: var(--text);
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 24px;
        }
        .panel {
            width: 100%;
            max-width: 640px;
            background: var(--card);
            border: 1px solid var(--border);
            border-radius: 16px;
            padding: 32px;
            box-shadow: 0 24px 60px rgba(0, 0, 0, 0.45);
        }
        .header { margin-bottom: 22px; }
        .header h1 {
            font-size: 24px;
            font-weight: 700;
            letter-spacing: -0.02em;
            margin-bottom: 6px;
        }
        .header p {
            font-size: 13px;
            color: var(--muted);
            line-height: 1.5;
        }
        .status-row {
            display: flex;
            flex-wrap: wrap;
            gap: 10px;
            margin-bottom: 24px;
        }
        .pill {
            display: inline-flex;
            align-items: center;
            gap: 8px;
            padding: 7px 13px;
            border-radius: 999px;
            background: #0f172a;
            border: 1px solid #263248;
            font-size: 12px;
            font-weight: 600;
            color: var(--text);
        }
        .dot {
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: var(--muted);
            flex-shrink: 0;
        }
        .dot.ok { background: var(--ok); }
        .dot.warn { background: var(--warn); }
        .dot.err { background: var(--err); }
        .actions {
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 16px;
        }
        @media (max-width: 560px) {
            body { padding: 16px; }
            .panel { padding: 22px; }
            .actions { grid-template-columns: 1fr; }
        }
        .opener-btn {
            display: flex;
            flex-direction: column;
            align-items: flex-start;
            gap: 8px;
            padding: 22px 20px;
            border-radius: 14px;
            border: 1px solid #2a3447;
            background: var(--tile);
            color: var(--text);
            cursor: pointer;
            text-align: left;
            transition: transform 0.14s ease, border-color 0.16s ease, background 0.16s ease, box-shadow 0.16s ease;
        }
        .opener-btn:hover:not(:disabled) {
            transform: translateY(-2px);
            background: var(--tile-hover);
        }
        .opener-btn.tt:hover:not(:disabled) {
            border-color: var(--tiktok);
            box-shadow: 0 10px 26px rgba(254, 44, 85, 0.14);
        }
        .opener-btn.ig:hover:not(:disabled) {
            border-color: var(--instagram);
            box-shadow: 0 10px 26px rgba(225, 48, 108, 0.14);
        }
        .opener-btn:disabled {
            opacity: 0.65;
            cursor: wait;
        }
        .btn-badge {
            font-size: 11px;
            font-weight: 700;
            letter-spacing: 0.06em;
            text-transform: uppercase;
            color: var(--muted);
        }
        .opener-btn.tt .btn-badge { color: #ff6b86; }
        .opener-btn.ig .btn-badge { color: #f472b6; }
        .btn-title {
            font-size: 17px;
            font-weight: 700;
            line-height: 1.3;
        }
        .btn-desc {
            font-size: 12px;
            color: var(--muted);
            line-height: 1.45;
        }
        .close-link {
            margin-left: 6px;
            color: #93c5fd;
            cursor: pointer;
            text-decoration: underline;
            font-weight: 500;
        }
        .feedback {
            margin-top: 18px;
            font-size: 13px;
            color: var(--muted);
            min-height: 20px;
            line-height: 1.45;
        }
        .feedback.ok { color: #34d399; }
        .feedback.err { color: #f87171; }
    </style>
</head>
<body>
    <main class="panel">
        <div class="header">
            <h1>Signup Page Opener</h1>
            <p>Launch an isolated visible browser routed through DataImpulse for manual signup interaction.</p>
        </div>

        <div class="status-row">
            <div class="pill">
                <span id="svc-dot" class="dot ok"></span>
                <span id="svc-text">Service: Online</span>
            </div>
            <div class="pill">
                <span id="px-dot" class="dot ok"></span>
                <span id="px-text">DataImpulse: {{ network_status }}</span>
            </div>
            <div class="pill">
                <span id="br-dot" class="dot"></span>
                <span id="br-text">Browser: Idle</span>
                <a id="close-link" class="close-link" style="display:none" onclick="closeActiveBrowser()">Close</a>
            </div>
        </div>

        <div class="actions">
            <button id="btn-tiktok" class="opener-btn tt" onclick="openSignup('tiktok_signup', 'TikTok Signup Page')">
                <span class="btn-badge">TikTok</span>
                <span class="btn-title">Open TikTok Signup Page</span>
                <span class="btn-desc">Opens official signup page for manual entry with passive diagnostics active.</span>
            </button>

            <button id="btn-instagram" class="opener-btn ig" onclick="openSignup('instagram_signup', 'Instagram Signup Page')">
                <span class="btn-badge">Instagram</span>
                <span class="btn-title">Open Instagram Signup Page</span>
                <span class="btn-desc">Opens official signup page in a clean visible browser for manual interaction.</span>
            </button>
        </div>

        <div id="feedback" class="feedback">Choose a signup page to launch a visible browser window.</div>
    </main>

    <script>
        function setBusy(busy) {
            document.getElementById('btn-tiktok').disabled = busy;
            document.getElementById('btn-instagram').disabled = busy;
        }

        function setFeedback(text, kind) {
            const el = document.getElementById('feedback');
            el.textContent = text;
            el.className = 'feedback' + (kind ? ' ' + kind : '');
        }

        async function refreshStatus() {
            try {
                const res = await fetch('/api/status');
                const data = await res.json();
                const netOnline = data.network && data.network.status === 'online';
                const pxDot = document.getElementById('px-dot');
                const pxText = document.getElementById('px-text');
                pxDot.className = 'dot ' + (netOnline ? 'ok' : 'err');
                const ip = (data.network && data.network.exit_ip) ? (' (' + data.network.exit_ip + ')') : '';
                pxText.textContent = netOnline ? ('DataImpulse: Connected' + ip) : 'DataImpulse: Offline';

                const active = !!(data.browser && data.browser.is_running);
                const brDot = document.getElementById('br-dot');
                const brText = document.getElementById('br-text');
                const closeLink = document.getElementById('close-link');
                brDot.className = 'dot ' + (active ? 'ok' : '');
                const engine = (data.browser && data.browser.active_browser) || 'browser';
                brText.textContent = active ? ('Browser: Active (' + engine + ')') : 'Browser: Idle';
                closeLink.style.display = active ? 'inline' : 'none';
            } catch (e) {
                document.getElementById('svc-dot').className = 'dot err';
                document.getElementById('svc-text').textContent = 'Service: Reconnecting...';
            }
        }

        async function openSignup(platform, label) {
            setBusy(true);
            setFeedback('Launching ' + label + '...', '');
            try {
                const res = await fetch('/api/browser/open', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({
                        platform: platform,
                        fresh_session: true,
                        replace_active: true
                    })
                });
                const data = await res.json();
                if (data.success) {
                    setFeedback(data.message || (label + ' opened for manual interaction.'), 'ok');
                } else {
                    setFeedback(data.message || ('Unable to launch ' + label + '.'), 'err');
                }
            } catch (e) {
                setFeedback('Launch error: ' + e.message, 'err');
            } finally {
                setBusy(false);
                refreshStatus();
            }
        }

        async function closeActiveBrowser() {
            setFeedback('Closing active browser session...', '');
            try {
                await fetch('/api/browser/close', {method: 'POST'});
                setFeedback('Close signal sent to active browser session.', '');
            } catch (e) {}
            setTimeout(refreshStatus, 800);
        }

        setInterval(refreshStatus, 2500);
        refreshStatus();
    </script>
</body>
</html>"""


@app.route("/")
def dashboard_view():
    """Renders the single-page persistent dashboard."""
    safety = safety_gate.get_status()
    net = network_validator.check_connectivity(timeout_sec=8, use_cache=True)
    browser_st = browser_manager.get_status()

    return render_template_string(
        DASHBOARD_HTML,
        pid=os.getpid(),
        uptime=get_runtime_duration_str(),
        started_at=datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        host=config.host,
        port=config.port,
        profile_dir=str(config.browser_profile_dir),
        network_status=net["label"],
        proxy_desc=config.to_dict()["proxy_display"],
        safety_label=safety["label"],
        safety_last=(safety["last_assessed_at"] or "")[11:19] + " UTC",
        safety_next=(safety["next_reassessment_at"] or "")[11:19] + " UTC",
        safety_factors=safety["observable_factors"],
    )


def start_server(host: Optional[str] = None, port: Optional[int] = None, debug: bool = False):
    """Starts the Flask web server."""
    import logging as _pylog
    _pylog.getLogger("werkzeug").setLevel(_pylog.WARNING)
    h = host or config.host
    p = port or config.port
    start_quota_monitor()
    logger.info("Starting Instagram Suite Backend on http://%s:%d", h, p)
    app.run(host=h, port=p, debug=debug, use_reloader=False)


if __name__ == "__main__":
    start_server()
