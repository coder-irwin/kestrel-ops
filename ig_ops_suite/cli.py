#!/usr/bin/env python3
"""Unified CLI tool for Standalone Instagram Suite.

Commands:
  instagram start    - Start persistent background service
  instagram stop     - Stop background service cleanly
  instagram restart  - Restart service cleanly
  instagram status   - Display live service telemetry & safety gate
  instagram logs     - View recent sanitized logs
  instagram doctor   - Run comprehensive diagnostic validation suite
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import platform
import socket
import sys
import time
from typing import Any, Dict, List

for _stream in (sys.stdout, sys.stderr):
    if _stream and hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

from core.browser_manager import browser_manager
from core.config import APP_DIR, config
from core.logger import get_recent_logs
from core.network import network_validator
from core.rate_limiter import rate_limiter
from core.safety_gate import safety_gate
from core.state import state_mgr
from core.telemetry import telemetry
from service_manager import get_active_pid, service_mgr


def cmd_start(args) -> int:
    """Starts the application service."""
    print("=" * 65)
    print("  STARTING INSTAGRAM SUITE SERVICE")
    print("=" * 65)
    success, msg = service_mgr.start()
    if success:
        print(f"[OK] {msg}")
        return 0
    else:
        print(f"[ERROR] Error: {msg}", file=sys.stderr)
        return 1


def cmd_stop(args) -> int:
    """Stops the active application service."""
    print("=" * 65)
    print("  STOPPING INSTAGRAM SUITE SERVICE")
    print("=" * 65)
    success, msg = service_mgr.stop()
    print(f"[OK] {msg}")
    return 0


def cmd_restart(args) -> int:
    """Restarts the application service."""
    print("=" * 65)
    print("  RESTARTING INSTAGRAM SUITE SERVICE")
    print("=" * 65)
    success, msg = service_mgr.restart()
    if success:
        print(f"[OK] {msg}")
        return 0
    else:
        print(f"[ERROR] Error: {msg}", file=sys.stderr)
        return 1


def cmd_status(args) -> int:
    """Displays real-time status of service and subsystems."""
    st = service_mgr.status()
    print("\n" + "=" * 65)
    print("  INSTAGRAM SYSTEM STATUS")
    print("=" * 65)

    if st["is_running"]:
        print(f"  Service Status:        RUNNING (PID: {st['pid']})")
        print(f"  Dashboard URL:         {st['dashboard_url']}")
        print(f"  Health Check URL:      {st['health_url']}")
    else:
        print("  Service Status:        STOPPED")

    print(f"  Safety Gate:           {st['safety_gate']} (Score: {st['safety_score']}/100)")
    print(f"  Operating System:      {platform.system()} {platform.release()} ({platform.machine()})")
    print(f"  Recent Errors:         {st['recent_errors']}")
    print(f"  Consecutive Crashes:   {st['consecutive_crashes']}")
    print("=" * 65 + "\n")
    return 0 if st["is_running"] else 1


def cmd_logs(args) -> int:
    """Displays sanitized log output."""
    log_type = args.type or "application"
    lines_count = args.lines or 40
    lines = service_mgr.logs(log_type=log_type, lines=lines_count)

    print("\n" + "=" * 65)
    print(f"  INSTAGRAM SYSTEM LOGS [{log_type.upper()}] (Last {len(lines)} lines)")
    print("=" * 65)
    for l in lines:
        print(l)
    print("=" * 65 + "\n")
    return 0


def cmd_create_account(args) -> int:
    """Runs automated Instagram account creation."""
    print("=" * 65)
    print("  INSTAGRAM AUTOMATED ACCOUNT CREATOR")
    print("=" * 65)
    from core.account_creator import account_creator, AccountCreationRequest
    req = AccountCreationRequest(
        email=args.email,
        email_password=args.email_password,
        username=args.username,
        password=args.password,
        full_name=args.full_name or "Kestrel Operator",
        auto_resolve_username=not args.no_auto_username,
        headless=args.headless,
        slow_mode=not args.fast,
        step_delay_ms=args.step_delay,
        browser_type=args.browser,
    )
    print(f"Target Email:    {req.email}")
    print(f"Target Username: {req.username} (Auto-resolve: {req.auto_resolve_username})")
    print(f"Browser Engine:  {req.browser_type}")
    print(f"Paced Slow Mode: {req.slow_mode} (~{req.step_delay_ms}ms between fields)")
    print(f"Headless Mode:   {req.headless}")
    print("-" * 65)
    res = account_creator.start_creation(req)
    if not res.get("success"):
        print(f"[ERROR] Error: {res.get('message')}", file=sys.stderr)
        return 1
    print(f"[OK] {res.get('message')}")
    print("Streaming live progress:")
    while True:
        try:
            evt = account_creator.event_queue.get(timeout=45)
            lvl = evt.get("level", "info").upper()
            title = evt.get("title", "")
            msg = evt.get("message", "")
            print(f"  [{lvl}] {title}: {msg}")
            if evt.get("step") in ("complete", "failed", "error"):
                return 0 if evt.get("step") == "complete" else 1
        except Exception:
            if not account_creator.is_running:
                break
    return 0


def cmd_open_browser(args) -> int:
    """Opens Instagram, TikTok, or a custom URL in the selected browser via proxy."""
    from core.browser_manager import PLATFORM_PRESETS, _BROWSER_THREAD

    target = args.url.strip() or PLATFORM_PRESETS.get(args.platform, {}).get("url", "https://www.instagram.com/")
    print("=" * 65)
    print(f"  OPENING {target} IN {args.browser.upper()}")
    print("=" * 65)

    # Prefer delegating to the running background server if active
    try:
        import json
        import urllib.request
        payload = json.dumps({"url": target, "browser": args.browser}).encode("utf-8")
        req = urllib.request.Request(
            f"http://{config.host}:{config.port}/api/browser/open",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if data.get("success"):
                print(f"[OK] {data.get('message')}")
                return 0
            print(f"[ERROR] {data.get('message')}", file=sys.stderr)
            return 1
    except Exception:
        pass

    # Fallback: launch directly and keep foreground process alive until user closes browser
    res = browser_manager.launch_manual_browser(
        target_url=target,
        browser_type=args.browser,
        fresh_session=not getattr(args, "keep_profile", False),
    )
    if not res.get("success"):
        print(f"[ERROR] {res.get('message')}", file=sys.stderr)
        return 1
    print(f"[OK] {res.get('message')}")
    print("Keep this window open while browsing; close the browser window to exit.")
    from core import browser_manager as bm_mod
    if bm_mod._BROWSER_THREAD:
        bm_mod._BROWSER_THREAD.join()
    return 0


def cmd_clear_data(args) -> int:
    """Wipes saved browser cookies/cache folders and clears stale error telemetry."""
    res = browser_manager.clear_browser_profiles()
    state_mgr.reset_error_telemetry()
    proxy_err = network_validator.check_connectivity(timeout_sec=8)["status"] == "error"
    sg = safety_gate.evaluate({"proxy_error": proxy_err})
    print(f"[OK] {res.get('message')}")
    print(f"[OK] Safety Gate Refreshed: {sg['label']} (Score: {sg['score']}/100)")
    return 0 if res.get("success") else 1


def cmd_install_browsers(args) -> int:
    """Scans installed system browsers and installs matching Playwright dependencies."""
    print("=" * 65)
    print("  BROWSER SCANNER & DEPENDENCY INSTALLER")
    print("=" * 65)
    res = browser_manager.install_browser_dependencies(include_missing_firefox=args.all)
    for msg in res.get("messages", []):
        print(f"  {msg}")
    print("\nAvailable Browsers:")
    for b in res.get("browsers", []):
        mark = "[OK] Ready" if b.get("available") else "[ERROR] Not Installed"
        print(f"  - {b['name']:32s} [{mark}] ({b['path_hint']})")
    print("=" * 65 + "\n")
    return 0 if res.get("success") else 1


def cmd_metrics(args) -> int:
    """Displays centralized telemetry summary, rate limiter status, and proxy diagnostics."""
    print(telemetry.format_execution_summary())
    diag = network_validator.diagnose_ip_health()
    conn = diag.get("connectivity", {})
    dns = diag.get("dns", {})
    print("Proxy & IP Health Diagnostics:")
    print(f"  Configured:     {diag.get('proxy_configured')}")
    print(f"  DNS OK:         {dns.get('ok')} ({dns.get('ips')})")
    print(f"  Connectivity:   {conn.get('status')}")
    print(f"  Exit IP:        {conn.get('exit_ip')}")
    print(f"  Latency (ms):   {conn.get('latency_ms')}")
    print(f"  Rate Limiter:   {rate_limiter.get_status()}")
    return 0


def cmd_doctor(args) -> int:
    """Executes comprehensive diagnostic health check."""
    print("\n" + "=" * 65)
    print("  INSTAGRAM SYSTEM DIAGNOSTIC (DOCTOR)")
    print("=" * 65)

    failures: List[str] = []

    # 1. Runtime environment
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    if sys.version_info >= (3, 9):
        print(f"  [OK] Python Runtime:       Python {py_ver} ({platform.system()} {platform.machine()})")
    else:
        print(f"  [ERROR] Python Runtime:       Python {py_ver} (Requires Python 3.9+)")
        failures.append("Python version is below minimum requirement (3.9+)")

    # 2. Dependencies
    required_mods = ["playwright", "flask", "dotenv", "requests", "pandas", "openpyxl"]
    missing_mods = []
    for mod in required_mods:
        try:
            __import__(mod)
        except ImportError:
            missing_mods.append(mod)

    if not missing_mods:
        print(f"  [OK] Dependencies:         All {len(required_mods)} required modules installed")
    else:
        print(f"  [ERROR] Dependencies:         Missing modules: {', '.join(missing_mods)}")
        failures.append(f"Missing Python dependencies: {missing_mods}")

    # 3. Browser & Browser Binaries
    browser_avail, browser_desc = browser_manager.is_browser_available()
    if browser_avail:
        print(f"  [OK] Browser Runtime:      {browser_desc}")
    else:
        print(f"  [ERROR] Browser Runtime:      {browser_desc}")
        failures.append(f"Browser unavailable: {browser_desc}")

    # 4. Configuration
    config_errors = config.validate()
    if not config_errors:
        print("  [OK] Configuration:        Valid (.env loaded, port & profile verified)")
    else:
        print(f"  [ERROR] Configuration:        Errors: {'; '.join(config_errors)}")
        failures.append(f"Configuration invalid: {config_errors}")

    # 5. Storage & Permissions
    write_ok = True
    for d_name, d_path in [("data", config.data_dir), ("logs", config.logs_dir), ("runtime", config.runtime_dir)]:
        try:
            tfile = d_path / ".doctor_test"
            tfile.write_text("ok")
            tfile.unlink()
        except Exception as e:
            write_ok = False
            failures.append(f"Storage path {d_name} not writable: {e}")

    if write_ok:
        print("  [OK] Storage & Perms:      data/, logs/, runtime/, config/ all writable")
    else:
        print("  [ERROR] Storage & Perms:      Directory write permissions failure")

    # 6. Port Availability
    active_pid = get_active_pid()
    port_in_use = False
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if s.connect_ex((config.host, config.port)) == 0:
            port_in_use = True

    if not port_in_use or (port_in_use and active_pid):
        status_note = f"(Bound to Instagram PID {active_pid})" if active_pid else "(Available)"
        print(f"  [OK] Network Port:         Port {config.port} on {config.host} {status_note}")
    else:
        print(f"  [ERROR] Network Port:         Port {config.port} is blocked by another process!")
        failures.append(f"Port {config.port} is already in use by an unknown process.")

    # 7. Network / Proxy Connectivity
    net_status = network_validator.check_connectivity(timeout_sec=8)
    if net_status["status"] == "online":
        print(f"  [OK] Network Connection:   {net_status['label']} (Latency: {net_status.get('latency_ms')}ms)")
    else:
        if config.proxy_required:
            print(f"  [ERROR] Network Connection:   {net_status['label']} ({net_status.get('error')})")
            failures.append(f"Network error: {net_status.get('error')}")
        else:
            print(f"  ! Network Connection:   {net_status['label']} (Notice: {net_status.get('error')})")

    # 8. Safety Gate State
    safety = safety_gate.get_status()
    print(f"  [OK] Safety Gate State:    {safety['label']} (Score: {safety['score']}/100, Persistent)")

    # 9. Result Summary
    print("-" * 65)
    if not failures:
        print("  RESULT: READY  (All system checks passed successfully)")
        print("=" * 65 + "\n")
        return 0
    else:
        print("  RESULT: ACTION REQUIRED")
        for f in failures:
            print(f"    - {f}")
        print("=" * 65 + "\n")
        return 1


def main():
    parser = argparse.ArgumentParser(
        prog="instagram",
        description="Kestrel Instagram Suite - Standalone Application CLI",
    )
    subparsers = parser.add_subparsers(dest="command", help="Command to execute")

    # start
    subparsers.add_parser("start", help="Start Instagram background service")
    # stop
    subparsers.add_parser("stop", help="Stop Instagram background service")
    # restart
    subparsers.add_parser("restart", help="Restart Instagram background service")
    # status
    subparsers.add_parser("status", help="Show system status and safety gate")
    # logs
    logs_p = subparsers.add_parser("logs", help="Display application logs")
    logs_p.add_argument("--type", choices=["application", "error", "safety", "installation"], default="application", help="Log file to view")
    logs_p.add_argument("--lines", type=int, default=40, help="Number of lines to read")
    # doctor
    subparsers.add_parser("doctor", help="Run system diagnostics health check")
    # metrics
    subparsers.add_parser("metrics", help="Display centralized telemetry, rate limiter, and proxy diagnostics")

    # create-account
    create_p = subparsers.add_parser("create-account", help="Automated Instagram account creation")
    create_p.add_argument("--email", required=True, help="Target email address")
    create_p.add_argument("--email-password", required=True, help="Email IMAP password for OTP")
    create_p.add_argument("--username", required=True, help="Desired Instagram username")
    create_p.add_argument("--password", required=True, help="Instagram account password")
    create_p.add_argument("--full-name", default="Kestrel Operator", help="Display full name")
    create_p.add_argument("--no-auto-username", action="store_true", help="Disable auto-resolving username collisions")
    create_p.add_argument("--browser", choices=["chromium", "chrome", "msedge", "brave", "firefox"], default="chromium", help="Browser engine to use (default: chromium)")
    create_p.add_argument("--fast", action="store_true", help="Disable slow/paced form filling delays")
    create_p.add_argument("--step-delay", type=int, default=1800, help="Base delay in ms between form fields (default: 1800)")
    create_p.add_argument("--headless", action="store_true", help="Run browser in headless mode")

    # open-browser
    open_p = subparsers.add_parser("open-browser", help="Open Instagram, TikTok, or custom URL in selected browser via proxy")
    open_p.add_argument("--platform", choices=["instagram", "instagram_signup", "tiktok", "tiktok_signup", "ip_check"], default="instagram", help="Target platform preset")
    open_p.add_argument("--url", default="", help="Custom URL (overrides --platform)")
    open_p.add_argument("--browser", choices=["chromium", "chrome", "msedge", "brave", "firefox"], default="chromium", help="Browser engine to launch")
    open_p.add_argument("--keep-profile", action="store_true", help="Reuse persistent profile cookies instead of fresh clean window")

    # clear-data
    subparsers.add_parser("clear-data", help="Wipe saved browser cookies/profiles and clear stale error telemetry")

    # install-browsers
    inst_b_p = subparsers.add_parser("install-browsers", help="Scan installed browsers and install Playwright dependencies")
    inst_b_p.add_argument("--all", action="store_true", help="Also install optional Playwright Firefox dependencies")

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(0)

    dispatch = {
        "start": cmd_start,
        "stop": cmd_stop,
        "restart": cmd_restart,
        "status": cmd_status,
        "logs": cmd_logs,
        "doctor": cmd_doctor,
        "metrics": cmd_metrics,
        "create-account": cmd_create_account,
        "open-browser": cmd_open_browser,
        "install-browsers": cmd_install_browsers,
        "clear-data": cmd_clear_data,
    }

    exit_code = dispatch[args.command](args)
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
