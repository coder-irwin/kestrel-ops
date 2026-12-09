#!/usr/bin/env python3
"""TikTok Phone & Email Verification Runner consuming `tiktok_shared`.

Features:
  - Supports both Official Google Chrome and Playwright Chromium (`--browser chrome|chromium`).
  - Uses DataImpulse as the sole sticky residential proxy provider.
  - Supports independent Phone and Email verification workflows sharing the unified state machine.
  - Stops cleanly on attempt-limit / HTTP 403 / 429 restrictions and hands off to manual signup.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import random
import sys
from typing import Any, Dict, Optional

if sys.platform.startswith("win"):
    for stream in (sys.stdout, sys.stderr):
        if stream and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

CURRENT_DIR = Path(__file__).resolve().parent
SHARED_DIR = CURRENT_DIR.parent / "tiktok_shared"
for p in (str(CURRENT_DIR), str(SHARED_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from browser_manager import TikTokBrowserManager
from config import TikTokSharedConfig
from manual_dashboard import ManualDiagnosticController
from proxy_manager import DataImpulseProxyManager
from rate_limiter import SharedRateLimiter
from session_manager import SessionManager
from structured_logger import mask_destination, structured_logger
from telemetry import telemetry
from verification_manager import (
    EmailVerificationWorkflow,
    PhoneVerificationWorkflow,
    VerificationResult,
    VerificationState,
)

PHONE_SIGNUP_URL = "https://www.tiktok.com/signup/phone-or-email/phone"
EMAIL_SIGNUP_URL = "https://www.tiktok.com/signup/phone-or-email/email"
MONTH_NAMES = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)

shared_cfg = TikTokSharedConfig.from_env(search_dirs=[CURRENT_DIR, CURRENT_DIR.parent])
rate_limiter = SharedRateLimiter()
session_mgr = SessionManager(default_ttl_sec=shared_cfg.session_ttl_sec)
proxy_mgr = DataImpulseProxyManager(shared_cfg)


def save_sanitized_record(record: Dict[str, Any], data_dir: Optional[str] = None) -> str:
    """Persists sanitized verification session metadata (zero passwords/OTPs/tokens) to JSON."""
    target_dir = Path(data_dir) if data_dir else (CURRENT_DIR / "data")
    target_dir.mkdir(parents=True, exist_ok=True)
    json_file = target_dir / "tiktok_phone_accounts.json"

    payload: Dict[str, Any] = {
        "platform": "TikTok",
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "total_accounts": 0,
        "accounts": [],
    }
    if json_file.is_file():
        try:
            loaded = json.loads(json_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and isinstance(loaded.get("accounts"), list):
                payload = loaded
        except Exception:
            pass

    payload["accounts"].append({
        "timestamp": record.get("timestamp") or datetime.now(timezone.utc).isoformat(),
        "mode": record.get("mode", "phone"),
        "status": record.get("status", "UNKNOWN"),
        "outcome": record.get("outcome", ""),
        "destination_masked": mask_destination(record.get("destination", "")),
        "username": record.get("username", ""),
        "network": record.get("network", {}),
        "browser": record.get("browser", {}),
    })
    payload["total_accounts"] = len(payload["accounts"])
    payload["updated_at"] = datetime.now(timezone.utc).isoformat()

    tmp_file = json_file.with_suffix(".tmp")
    tmp_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp_file.replace(json_file)
    return str(json_file)


def _select_adult_birthday(page: Any) -> None:
    month = random.choice(MONTH_NAMES)
    day = str(random.randint(1, 28))
    year = str(random.randint(1991, 1999))
    try:
        m_dd = page.locator("div[class*='DivSelector']:has-text('Month'), div[role='combobox']:has-text('Month')").first
        if not m_dd.is_visible(timeout=4000):
            return
        for sel, val in (
            ("div[class*='DivSelector']:has-text('Month'), div[role='combobox']:has-text('Month')", month),
            ("div[class*='DivSelector']:has-text('Day'), div[role='combobox']:has-text('Day')", day),
            ("div[class*='DivSelector']:has-text('Year'), div[role='combobox']:has-text('Year')", year),
        ):
            dd = page.locator(sel).first
            dd.scroll_into_view_if_needed()
            dd.click()
            page.wait_for_timeout(250)
            opt = page.locator(f"div[role='option']:has-text('{val}'), li:has-text('{val}')").first
            opt.scroll_into_view_if_needed()
            opt.click()
            page.wait_for_timeout(250)
    except Exception as exc:
        structured_logger.emit("birthday_select_notice", level="WARNING", message=str(exc))


def _print_manual_handoff(res: VerificationResult) -> None:
    print("\n" + "=" * 72)
    print("  VERIFICATION HALTED — MANUAL PROCESS RECOMMENDED")
    print("=" * 72)
    print(f"  Workflow : {res.workflow} | State: {res.state.value} | Outcome: {res.outcome}")
    print(f"  Reason   : {res.reason}")
    print("  Action   : Wait for cooldown to expire and use TikTok's official manual signup.")
    print("=" * 72 + "\n")


def run_verification_flow(
    mode: str,
    destination: str,
    desired_username: Optional[str] = None,
    browser_engine: str = shared_cfg.browser_engine,
    headless: bool = shared_cfg.headless,
    signup_url: Optional[str] = None,
    interactive_wait: bool = True,
) -> VerificationResult:
    """Executes standardized Phone or Email verification flow on `tiktok_shared`."""
    norm_mode = (mode or "phone").strip().lower()
    if norm_mode not in ("phone", "email"):
        norm_mode = "phone"

    account_key = (desired_username or f"tt_user_{random.randint(100, 9999)}").strip()
    sess = session_mgr.create_session(browser_engine=browser_engine)
    proxy_cfg = proxy_mgr.build_session_proxy(session_id=sess.session_id)
    proxy_rep = proxy_mgr.probe_connection(proxy_cfg=proxy_cfg, session_id=sess.session_id)

    if not proxy_cfg or not proxy_rep.connected:
        session_mgr.close_session(sess.session_id, reason="proxy_failed")
        res = VerificationResult(
            workflow=f"{norm_mode}_verification",
            state=VerificationState.RESTRICTED,
            outcome=proxy_rep.error_category,
            destination_masked=mask_destination(destination),
            manual_handoff_required=True,
            reason=f"DataImpulse proxy unavailable ({proxy_rep.error_category}): {proxy_rep.error_detail}",
        )
        _print_manual_handoff(res)
        return res

    target_url = signup_url or (EMAIL_SIGNUP_URL if norm_mode == "email" else PHONE_SIGNUP_URL)
    workflow = EmailVerificationWorkflow(rate_limiter) if norm_mode == "email" else PhoneVerificationWorkflow(rate_limiter)

    # Record actual configured timezone cleanly (do not spoof/match artificially)
    bm = TikTokBrowserManager(
        engine=browser_engine,
        headless=headless,
        proxy_cfg=proxy_cfg,
        locale=shared_cfg.locale,
        timezone_id=shared_cfg.timezone_id,
    )

    result: Optional[VerificationResult] = None
    try:
        page = bm.start()
        bm.navigate(target_url, rate_limiter=rate_limiter)

        for sel in ("button:has-text('Accept all')", "button:has-text('Allow all')", "button:has-text('Accept')"):
            try:
                btn = page.locator(sel).first
                if btn.is_visible(timeout=1200):
                    btn.click()
                    page.wait_for_timeout(400)
                    break
            except Exception:
                pass

        _select_adult_birthday(page)

        def _submit_ui() -> Dict[str, Any]:
            if norm_mode == "email":
                inp = page.locator("input[name='email'], input[type='email'], input[placeholder*='Email']").first
                inp.wait_for(timeout=15_000)
                inp.fill(destination.strip())
            else:
                local_digits = workflow.validate_destination(destination)["local_digits"]
                inp = page.locator("input[name='mobile'], input[placeholder='Phone number']").first
                inp.wait_for(timeout=15_000)
                inp.fill(local_digits)

            page.wait_for_timeout(500)
            send_btn = page.locator("button:has-text('Send code')").first
            send_btn.wait_for(state="visible", timeout=10_000)
            if send_btn.is_disabled():
                return {"outcome": "CLIENT_VALIDATION_ERROR", "message": "Send code button remained disabled"}
            send_btn.click(timeout=5000)
            return bm.inspect_verification_outcome(settle_ms=2500)

        result = workflow.run_submission(
            session_id=sess.session_id,
            account_key=account_key,
            destination=destination,
            submit_fn=_submit_ui,
            endpoint=f"tiktok_{norm_mode}_send_code",
        )

        save_sanitized_record({
            "mode": norm_mode,
            "status": result.state.value,
            "outcome": result.outcome,
            "destination": destination,
            "username": account_key,
            "network": {
                "provider": proxy_rep.provider,
                "sticky_session_id": proxy_rep.sticky_session_id,
                "exit_ip": proxy_rep.exit_ip,
                "org_asn": proxy_rep.org_asn,
                "country": proxy_rep.country,
                "asn_classification": proxy_rep.asn_classification,
            },
            "browser": {
                "engine": bm.telemetry.browser_engine,
                "version": bm.telemetry.browser_version,
                "actual_timezone": bm.telemetry.actual_timezone,
            },
        })

        if result.state == VerificationState.RESTRICTED:
            _print_manual_handoff(result)
        elif interactive_wait and not headless:
            print(f"\n[OK] State: {result.state.value} ({result.outcome}) — Complete OTP manually if prompted.")
            try:
                input("Press [ENTER] to close the browser cleanly: ")
            except (KeyboardInterrupt, EOFError):
                pass
        return result
    finally:
        bm.close()
        session_mgr.close_session(sess.session_id)


def run_manual_diagnostic_mode(
    browser_engine: str = shared_cfg.browser_engine,
    url: str = "https://www.tiktok.com/signup",
    port: int = 4960,
    use_proxy: bool = True,
) -> int:
    """Observation-only manual interactive mode with live local diagnostic dashboard."""
    import webbrowser

    ctrl = ManualDiagnosticController(cfg=shared_cfg)
    dash_url = ctrl.start_dashboard(port=port)
    print(f"\n[OK] Live TikTok Manual Diagnostic Dashboard: {dash_url}")
    print(f"[*] Launching isolated headed {browser_engine} -> {url} (Observation-Only)")
    print("[*] Enter phone/email, click Send code, and complete OTP manually in the browser.")
    ctrl.launch_manual_session(engine=browser_engine, url=url, headless=False, use_proxy=use_proxy)
    try:
        webbrowser.open(dash_url)
    except Exception:
        pass
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n[*] Stopping manual diagnostic dashboard cleanly...")
        ctrl.stop_dashboard()
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="TikTok Phone & Email Verification Runner (tiktok_shared)")
    parser.add_argument("--manual-diagnostic", action="store_true", help="Launch observation-only manual diagnostic browser + live dashboard (recommended)")
    parser.add_argument("--dashboard-port", type=int, default=4960, help="Port for manual diagnostic dashboard")
    parser.add_argument("--url", default="https://www.tiktok.com/signup", help="Target URL for manual diagnostic mode")
    parser.add_argument("--no-proxy", action="store_true", help="Disable proxy in manual diagnostic mode (local mock testing)")
    parser.add_argument("--mode", choices=["phone", "email"], default="phone", help="Verification flow mode")
    parser.add_argument("--phone", "-p", help="Phone number (when --mode phone)")
    parser.add_argument("--email", "-e", help="Email address (when --mode email)")
    parser.add_argument("--username", "-u", help="Test username identifier")
    parser.add_argument("--browser", choices=["chrome", "chromium"], default=shared_cfg.browser_engine, help="Browser engine")
    parser.add_argument("--headless", action="store_true", help="Run headless")
    args = parser.parse_args()

    if args.manual_diagnostic:
        return run_manual_diagnostic_mode(
            browser_engine=args.browser,
            url=args.url,
            port=args.dashboard_port,
            use_proxy=not args.no_proxy,
        )

    dest = args.email if args.mode == "email" else args.phone
    if not dest:
        prompt = "Email Address: " if args.mode == "email" else "Phone Number (+1...): "
        dest = input(prompt).strip()
    if not dest:
        print("[!] Destination phone or email is required.")
        return 1

    res = run_verification_flow(
        mode=args.mode,
        destination=dest,
        desired_username=args.username,
        browser_engine=args.browser,
        headless=args.headless,
    )
    print(telemetry.format_execution_summary())
    return 0 if res.state == VerificationState.SUCCESS else 2


if __name__ == "__main__":
    sys.exit(main())
