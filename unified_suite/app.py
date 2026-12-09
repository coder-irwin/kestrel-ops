#!/usr/bin/env python3
"""Unified Flask Control Plane Server for YouTube, Instagram & TikTok Suites.

Run:
    .venv/bin/python unified_suite/app.py
Open:
    http://127.0.0.1:5080
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import queue
import sys
from typing import Optional

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from flask import Flask, Response, jsonify, render_template, request

from unified_suite.orchestrator import SuiteCoordinator

SUITE_DIR = Path(__file__).resolve().parent
app = Flask(
    __name__,
    template_folder=str(SUITE_DIR / "templates"),
    static_folder=str(SUITE_DIR / "static"),
)
app.config["SECRET_KEY"] = "kestrel_ops_plane_2026"

_coordinator: Optional[SuiteCoordinator] = None


def get_coordinator() -> SuiteCoordinator:
    global _coordinator
    if _coordinator is None:
        _coordinator = SuiteCoordinator()
    return _coordinator


# ── UI & Health ──────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/health")
def health():
    coord = get_coordinator()
    overview = coord.get_overview(refresh_network=False)
    ig_ok = overview["instagram"]["safety_gate"].get("tier") != "STOP"
    br_ok = overview["instagram"]["browser"].get("runtime_available", False)
    healthy = bool(ig_ok and br_ok)
    return jsonify({
        "healthy": healthy,
        "service": overview["service"],
        "platforms": {
            "youtube": {"healthy": True, "running": overview["youtube"]["is_running"]},
            "instagram": {"healthy": ig_ok, "safety_tier": overview["instagram"]["safety_gate"].get("tier")},
            "tiktok": {"healthy": True, "schema_version": overview["tiktok"].get("schema_version")},
        },
    }), (200 if healthy else 503)


@app.route("/api/overview")
def api_overview():
    refresh = request.args.get("refresh", "false").lower() in ("1", "true", "yes")
    return jsonify(get_coordinator().get_overview(refresh_network=refresh))


@app.route("/api/events")
def api_events():
    coord = get_coordinator()

    def _stream():
        yield 'data: {"platform":"system","level":"info","title":"Connected","message":"Unified telemetry stream ready"}\n\n'
        while True:
            try:
                evt = coord.event_queue.get(timeout=20)
                yield f"data: {json.dumps(evt)}\n\n"
            except queue.Empty:
                yield ": keepalive\n\n"

    return Response(_stream(), mimetype="text/event-stream")


# ── Shared Browser, Proxy & Accounts Endpoints ───────────────────────────────

@app.route("/api/proxy/probe", methods=["POST"])
def api_proxy_probe():
    payload = request.get_json(silent=True) or {}
    custom = payload.get("proxy")
    country = str(payload.get("country", "us")).strip() or "us"
    res = get_coordinator().probe_proxy(custom_proxy=custom, country=country)
    code = 200 if res.get("connected") else (400 if res.get("status") == "unconfigured" else 502)
    return jsonify(res), code


@app.route("/api/browser/open", methods=["POST"])
def api_browser_open():
    payload = request.get_json(silent=True) or {}
    platform = str(payload.get("platform", "instagram_signup")).strip()
    browser = str(payload.get("browser", "chromium")).strip().lower()
    capture_har = bool(payload.get("capture_har", False))
    res = get_coordinator().instagram.open_browser(
        platform_key=platform,
        browser_type=browser,
        capture_har=capture_har,
    )
    return jsonify(res), (200 if res.get("success") else 400)


@app.route("/api/browser/close", methods=["POST"])
def api_browser_close():
    return jsonify(get_coordinator().instagram.close_browser())


@app.route("/api/browser/clear", methods=["POST"])
def api_browser_clear():
    return jsonify(get_coordinator().instagram.clear_profiles())


@app.route("/api/accounts")
def api_accounts():
    platform = request.args.get("platform", "all")
    rows = get_coordinator().get_unified_accounts(platform=platform)
    return jsonify({"count": len(rows), "accounts": rows})


# ── YouTube Suite Endpoints ──────────────────────────────────────────────────

@app.route("/api/youtube/status")
def api_youtube_status():
    return jsonify(get_coordinator().youtube.get_status())


@app.route("/api/youtube/campaign/start", methods=["POST"])
def api_youtube_start():
    payload = request.get_json(silent=True) or {}
    res = get_coordinator().youtube.start_campaign(payload)
    return jsonify(res), (200 if res.get("success") else 400)


@app.route("/api/youtube/campaign/stop", methods=["POST"])
def api_youtube_stop():
    res = get_coordinator().youtube.stop_campaign()
    return jsonify(res), (200 if res.get("success") else 400)


# ── Instagram Suite Endpoints ────────────────────────────────────────────────

@app.route("/api/instagram/status")
def api_instagram_status():
    return jsonify(get_coordinator().instagram.get_status(use_cache=True))


@app.route("/api/instagram/safety-check", methods=["POST"])
def api_instagram_safety_check():
    return jsonify(get_coordinator().instagram.run_safety_check())


@app.route("/api/instagram/test-mailbox", methods=["POST"])
def api_instagram_mailbox():
    payload = request.get_json(silent=True) or {}
    res = get_coordinator().instagram.test_mailbox(
        email=str(payload.get("email", "")),
        password=str(payload.get("password", "")),
        server=payload.get("server"),
        port=int(payload.get("port", 993) or 993),
    )
    return jsonify(res), (200 if res.get("success") else 400)


@app.route("/api/instagram/account/randomize")
def api_instagram_account_randomize():
    prefix = str(request.args.get("prefix", "kestrel")).strip() or "kestrel"
    return jsonify(get_coordinator().instagram.randomize_account_profile(prefix=prefix))


@app.route("/api/instagram/account/status")
def api_instagram_account_status():
    return jsonify(get_coordinator().instagram.get_account_creation_status())


@app.route("/api/instagram/account/create", methods=["POST"])
def api_instagram_account_create():
    payload = request.get_json(silent=True) or {}
    res = get_coordinator().instagram.start_account_creation(payload)
    return jsonify(res), (200 if res.get("success") else 400)


@app.route("/api/instagram/account/resume", methods=["POST"])
def api_instagram_account_resume():
    return jsonify(get_coordinator().instagram.resume_account_checkpoint())


# ── TikTok Suite Endpoints ───────────────────────────────────────────────────

@app.route("/api/tiktok/status")
def api_tiktok_status():
    return jsonify(get_coordinator().tiktok.get_status())


@app.route("/api/tiktok/taxonomy")
def api_tiktok_taxonomy():
    return jsonify(get_coordinator().tiktok.get_taxonomy())


def start_server(host: str = "127.0.0.1", port: int = 5080, debug: bool = False) -> None:
    logging.getLogger("werkzeug").setLevel(logging.WARNING)
    h = os.getenv("UNIFIED_HOST", host)
    p = int(os.getenv("UNIFIED_PORT", str(port)))
    print("=" * 68)
    print("  KESTREL OPS CONTROL PLANE (YouTube • Instagram • TikTok)")
    print(f"  Dashboard URL : http://{h}:{p}")
    print("  Proxy Policy  : DataImpulse Residential Only")
    print("=" * 68)
    app.run(host=h, port=p, debug=debug, threaded=True, use_reloader=False)


if __name__ == "__main__":
    start_server()
