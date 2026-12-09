#!/usr/bin/env python3
"""Instagram Adapter bridging `ig_ops_suite` and sanitized runner records."""

from __future__ import annotations

import json
import os
from pathlib import Path
import queue
import sys
import threading
import time
from typing import Any, Callable, Dict, List, Optional

from unified_suite.proxy_bridge import WORKSPACE_ROOT, redact_proxy_url, sanitize_account_record

IG_SUITE_DIR = WORKSPACE_ROOT / "ig_ops_suite"
IG_PHONE_DATA = WORKSPACE_ROOT / "instagram_phone_webshare" / "data" / "instagram_phone_accounts.json"


def _ensure_ig_imports():
    """Ensures `core.*` and `instagram_engine` from ig_ops_suite resolve cleanly."""
    if str(IG_SUITE_DIR) not in sys.path:
        sys.path.insert(0, str(IG_SUITE_DIR))
    from core.config import config
    from core.browser_manager import PLATFORM_PRESETS, browser_manager
    from core.network import network_validator
    from core.notifier import proxy_quota_mgr
    from core.rate_limiter import rate_limiter
    from core.safety_gate import safety_gate
    from core.state import state_mgr
    from core.telemetry import telemetry
    from core.account_creator import AccountCreationRequest, CREATED_ACCOUNTS_FILE, account_creator
    from instagram_engine import DEFAULT_BIRTHDAY, MXROUTE_DEFAULT_SERVER, generate_random_credentials
    return {
        "config": config,
        "PLATFORM_PRESETS": PLATFORM_PRESETS,
        "browser_manager": browser_manager,
        "network_validator": network_validator,
        "proxy_quota_mgr": proxy_quota_mgr,
        "rate_limiter": rate_limiter,
        "safety_gate": safety_gate,
        "state_mgr": state_mgr,
        "telemetry": telemetry,
        "CREATED_ACCOUNTS_FILE": CREATED_ACCOUNTS_FILE,
        "account_creator": account_creator,
        "AccountCreationRequest": AccountCreationRequest,
        "generate_random_credentials": generate_random_credentials,
        "DEFAULT_BIRTHDAY": DEFAULT_BIRTHDAY,
        "MXROUTE_DEFAULT_SERVER": MXROUTE_DEFAULT_SERVER,
    }


class InstagramAdapter:
    """Unified operational view and manual controls for Instagram & shared browser suite."""

    def __init__(self, emit_event: Callable[[str, str, str, str, Optional[Dict[str, Any]]], None]):
        self.emit_event = emit_event
        self._mods = _ensure_ig_imports()
        self._relay_active = False

    def _start_creation_event_relay(self) -> None:
        if self._relay_active:
            return
        self._relay_active = True
        creator = self._mods["account_creator"]

        def _relay():
            try:
                while creator.get_status().get("is_running") or not creator.event_queue.empty():
                    try:
                        evt = creator.event_queue.get(timeout=0.5)
                        level = evt.get("level", "info")
                        if level == "success":
                            level = "info"
                        self.emit_event(
                            "instagram",
                            level,
                            str(evt.get("title", "Account Creation")),
                            str(evt.get("message", "")),
                            {"step": evt.get("step", "")},
                        )
                    except queue.Empty:
                        continue
            finally:
                self._relay_active = False

        threading.Thread(target=_relay, daemon=True).start()

    def get_status(self, use_cache: bool = True) -> Dict[str, Any]:
        m = self._mods
        net = m["network_validator"].check_connectivity(timeout_sec=6, use_cache=use_cache)
        safety = m["safety_gate"].get_status()
        browser_st = m["browser_manager"].get_status()
        rl_st = m["rate_limiter"].get_status()
        state = m["state_mgr"].get_all()
        proxy_disp = m["config"].to_dict().get("proxy_display") or redact_proxy_url(m["config"].proxy_url)

        return {
            "platform": "instagram",
            "healthy": safety.get("tier") != "STOP" and browser_st.get("runtime_available", False),
            "safety_gate": safety,
            "network": net,
            "proxy_display": proxy_disp,
            "proxy_quota": m["proxy_quota_mgr"].get_status(),
            "browser": {
                "runtime_available": browser_st.get("runtime_available", False),
                "is_running": browser_st.get("is_running", False),
                "active_browser": browser_st.get("active_browser"),
                "desc": browser_st.get("runtime_desc", ""),
                "available_browsers": m["browser_manager"].get_available_browsers(),
            },
            "rate_limiter": rl_st,
            "telemetry": m["telemetry"].get_summary(),
            "recent_errors_count": state.get("recent_errors_count", 0),
            "account_creation": m["account_creator"].get_status(),
        }

    def run_safety_check(self) -> Dict[str, Any]:
        m = self._mods
        net = m["network_validator"].check_connectivity(timeout_sec=8, use_cache=False)
        updated = m["safety_gate"].evaluate({"proxy_error": net.get("status") == "error"})
        self.emit_event("instagram", "info", "Safety Gate Evaluated", f"{updated.get('label')} (Score {updated.get('score')}/100)")
        return {"success": True, "safety_gate": updated, "network": net}

    def open_browser(self, platform_key: str = "instagram_signup", browser_type: str = "chromium", capture_har: bool = False) -> Dict[str, Any]:
        m = self._mods
        presets = m["PLATFORM_PRESETS"]
        target = presets.get(platform_key, presets["instagram_signup"])["url"]
        res = m["browser_manager"].launch_manual_browser(
            target_url=target,
            browser_type=browser_type,
            fresh_session=True,
            replace_active=True,
            capture_har=capture_har,
        )
        kind = "info" if res.get("success") else "error"
        self.emit_event("instagram" if "instagram" in platform_key else "tiktok", kind, "Browser Launch", res.get("message", ""))
        return res

    def close_browser(self) -> Dict[str, Any]:
        res = self._mods["browser_manager"].close_browser()
        self.emit_event("system", "info", "Browser Closed", res.get("message", "Close requested"))
        return res

    def clear_profiles(self) -> Dict[str, Any]:
        m = self._mods
        res = m["browser_manager"].clear_browser_profiles()
        m["state_mgr"].reset_error_telemetry()
        net = m["network_validator"].check_connectivity(timeout_sec=6, use_cache=True)
        res["safety_gate"] = m["safety_gate"].evaluate({"proxy_error": net.get("status") == "error"})
        self.emit_event("instagram", "warning", "Browser Profiles Cleared", res.get("message", ""))
        return res

    def get_sanitized_accounts(self) -> List[Dict[str, Any]]:
        """Reads created_accounts.json + phone records with all secrets masked/stripped."""
        rows: List[Dict[str, Any]] = []
        created_file = Path(self._mods["CREATED_ACCOUNTS_FILE"])
        if created_file.is_file():
            try:
                data = json.loads(created_file.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    for item in data[-50:]:
                        if isinstance(item, dict):
                            rows.append(sanitize_account_record(item, "Instagram"))
            except Exception:
                pass

        if IG_PHONE_DATA.is_file():
            try:
                data = json.loads(IG_PHONE_DATA.read_text(encoding="utf-8"))
                accts = data.get("accounts", []) if isinstance(data, dict) else []
                for item in accts[-50:]:
                    if isinstance(item, dict):
                        rows.append(sanitize_account_record(item, "Instagram"))
            except Exception:
                pass

        return list(reversed(rows))

    def test_mailbox(self, email: str, password: str, server: Optional[str] = None, port: int = 993) -> Dict[str, Any]:
        if str(IG_SUITE_DIR) not in sys.path:
            sys.path.insert(0, str(IG_SUITE_DIR))
        from mxroute_client import DEFAULT_SERVER, MXRouteIMAPReader

        srv = (server or DEFAULT_SERVER).strip()
        if not email or not password:
            return {"success": False, "message": "Mailbox email and password are required."}
        t0 = time.time()
        reader = MXRouteIMAPReader(email_address=email.strip(), password=password, server=srv, port=port)
        try:
            reader.connect()
            cnt = reader.get_message_count()
            reader.disconnect()
            elapsed = round(time.time() - t0, 2)
            self.emit_event("instagram", "info", "MXroute IMAP Verified", f"Connected to {srv}:{port} ({cnt} messages, {elapsed}s)")
            return {"success": True, "message": f"Connected to {srv}:{port}. Messages: {cnt} ({elapsed}s)."}
        except Exception as exc:
            return {"success": False, "message": f"IMAP connection failed: {exc}"}

    def randomize_account_profile(self, prefix: str = "kestrel") -> Dict[str, Any]:
        return self._mods["generate_random_credentials"](prefix=prefix)

    def get_account_creation_status(self) -> Dict[str, Any]:
        return self._mods["account_creator"].get_status()

    def start_account_creation(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        m = self._mods
        email = str(payload.get("email", "")).strip()
        email_password = str(payload.get("email_password", "")).strip()
        username = str(payload.get("username", "")).strip()
        password = str(payload.get("password", "")).strip()
        if not email or not email_password or not username or not password:
            return {
                "success": False,
                "message": "Email, Email Password, Username, and Account Password are all required.",
            }
        try:
            step_delay_ms = max(400, min(8000, int(payload.get("step_delay_ms", 1800) or 1800)))
        except (TypeError, ValueError):
            step_delay_ms = 1800
        try:
            imap_port = int(payload.get("imap_port", 993) or 993)
        except (TypeError, ValueError):
            imap_port = 993

        req = m["AccountCreationRequest"](
            email=email,
            email_password=email_password,
            username=username,
            password=password,
            full_name=str(payload.get("full_name", "")).strip() or "Kestrel Operator",
            birthday=str(payload.get("birthday", "")).strip() or m["DEFAULT_BIRTHDAY"],
            imap_server=str(payload.get("imap_server", "")).strip() or m["MXROUTE_DEFAULT_SERVER"],
            imap_port=imap_port,
            auto_resolve_username=bool(payload.get("auto_resolve_username", True)),
            headless=bool(payload.get("headless", False)),
            slow_mode=bool(payload.get("slow_mode", True)),
            step_delay_ms=step_delay_ms,
            browser_type=(str(payload.get("browser_type") or payload.get("browser") or "chromium")).strip().lower(),
        )
        res = m["account_creator"].start_creation(req)
        if res.get("success"):
            self._start_creation_event_relay()
            self.emit_event("instagram", "info", "Account Creation Started", f"Started creation flow for @{username}")
        return res

    def resume_account_checkpoint(self) -> Dict[str, Any]:
        creator = self._mods["account_creator"]
        creator.human_signal.set()
        self.emit_event("instagram", "info", "Checkpoint Resume", "Operator signaled verification complete.")
        return {"success": True, "message": "Verification resume signal sent to active browser session."}
