#!/usr/bin/env python3
"""Automated Account Creation Engine for Kestrel Instagram Suite.

Capabilities:
  - Automated form submission: Email, Full Name, Username, Password, Birthday.
  - Auto-resolves username collisions: Generates unique alternatives if requested handle is taken.
  - Automated Email OTP retrieval via IMAP (MXroute).
  - Compliant Human Challenge handling: Pauses for manual human completion on CAPTCHA / checkpoints.
  - Persists successfully registered accounts in data/created_accounts.json.
  - Real-time event streaming for dashboard visualization.
"""

from __future__ import annotations

import asyncio
import csv
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import queue
import random
import re
import threading
import time
from typing import Any, Callable, Dict, List, Optional

from core.config import APP_DIR, DATA_DIR, config
from core.logger import get_logger
from core.network import build_session_proxy, network_validator
from core.state import state_mgr
from instagram_engine import (
    AccountData,
    AutomationSession,
    DEFAULT_BIRTHDAY,
    MXROUTE_DEFAULT_SERVER,
    generate_random_credentials,
)

logger = get_logger("account_creator")
CREATED_ACCOUNTS_FILE = DATA_DIR / "created_accounts.json"
CREATED_ACCOUNTS_CSV = DATA_DIR / "created_accounts.csv"


@dataclass
class AccountCreationRequest:
    email: str
    email_password: str
    username: str
    password: str
    full_name: str = ""
    birthday: str = DEFAULT_BIRTHDAY
    imap_server: str = MXROUTE_DEFAULT_SERVER
    imap_port: int = 993
    auto_resolve_username: bool = True
    headless: bool = False
    proxy: str = ""
    slow_mode: bool = True
    step_delay_ms: int = 1800
    browser_type: str = "chromium"


class AccountCreationManager:
    """Manages background account registration sessions."""

    def __init__(self):
        self.active_lock = threading.Lock()
        self._storage_lock = threading.Lock()
        self.is_running = False
        self.current_task: Dict[str, Any] = {"status": "idle", "target": None, "start_time": None}
        self.event_queue: queue.Queue = queue.Queue(maxsize=1000)
        self.human_signal = threading.Event()
        self._ensure_storage()

    def _ensure_storage(self) -> None:
        CREATED_ACCOUNTS_FILE.parent.mkdir(parents=True, exist_ok=True)
        if not CREATED_ACCOUNTS_FILE.is_file():
            CREATED_ACCOUNTS_FILE.write_text("[]", encoding="utf-8")

    def publish_event(self, event_dict: Dict[str, Any]) -> None:
        """Pushes event to queue for frontend SSE streaming and logs."""
        try:
            self.event_queue.put_nowait(event_dict)
        except queue.Full:
            pass
        title = event_dict.get("title", "Event")
        msg = event_dict.get("message", "")
        logger.info("[AccountCreator] %s: %s", title, msg)

    def get_status(self) -> Dict[str, Any]:
        with self.active_lock:
            return {
                "is_running": self.is_running,
                "current_task": self.current_task.copy(),
            }

    def get_saved_accounts(self) -> List[Dict[str, Any]]:
        """Loads all persisted created/attempted account records."""
        with self._storage_lock:
            return self._read_accounts_unlocked()

    def _read_accounts_unlocked(self) -> List[Dict[str, Any]]:
        if not CREATED_ACCOUNTS_FILE.is_file():
            return []
        try:
            data = json.loads(CREATED_ACCOUNTS_FILE.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def save_created_account(self, account_info: Dict[str, Any]) -> None:
        """Upserts account credentials (email, email_password, username, password) to JSON & CSV."""
        with self._storage_lock:
            try:
                records = self._read_accounts_unlocked()
                now_iso = datetime.now(timezone.utc).isoformat()
                email_val = (account_info.get("email") or "").strip()
                user_val = (account_info.get("username") or "").strip()

                entry = {
                    "email": email_val,
                    "email_password": account_info.get("email_password", ""),
                    "username": user_val,
                    "password": account_info.get("password", ""),
                    "full_name": account_info.get("full_name", ""),
                    "birthday": account_info.get("birthday", DEFAULT_BIRTHDAY),
                    "otp": account_info.get("otp", ""),
                    "browser": account_info.get("browser", "chromium"),
                    "exit_ip": account_info.get("exit_ip", ""),
                    "status": account_info.get("status", "ACTIVE"),
                    "details": account_info.get("details", ""),
                    "created_at": account_info.get("created_at") or now_iso,
                    "updated_at": now_iso,
                }

                # Upsert existing row matching email so resolved username / OTP / final status updates cleanly
                updated = False
                for idx, existing in enumerate(records):
                    if (existing.get("email") or "").lower() == email_val.lower() and email_val:
                        entry["created_at"] = existing.get("created_at") or now_iso
                        if not entry["otp"] and existing.get("otp"):
                            entry["otp"] = existing["otp"]
                        if not entry["exit_ip"] and existing.get("exit_ip"):
                            entry["exit_ip"] = existing["exit_ip"]
                        records[idx] = entry
                        updated = True
                        break
                if not updated:
                    records.append(entry)

                CREATED_ACCOUNTS_FILE.write_text(json.dumps(records, indent=2), encoding="utf-8")

                # Sync CSV for instant Excel / Google Sheets export
                fieldnames = [
                    "email",
                    "email_password",
                    "username",
                    "password",
                    "full_name",
                    "birthday",
                    "otp",
                    "browser",
                    "exit_ip",
                    "status",
                    "details",
                    "created_at",
                    "updated_at",
                ]
                with open(CREATED_ACCOUNTS_CSV, "w", newline="", encoding="utf-8") as f:
                    writer = csv.DictWriter(f, fieldnames=fieldnames)
                    writer.writeheader()
                    for r in records:
                        writer.writerow({k: r.get(k, "") for k in fieldnames})
            except Exception as e:
                logger.error("Failed persisting created account: %s", e)

    def start_creation(self, req: AccountCreationRequest) -> Dict[str, Any]:
        """Launches account creation in an isolated background thread."""
        with self.active_lock:
            if self.is_running:
                return {
                    "success": False,
                    "message": "Another account creation session is already running. Please wait for it to complete.",
                }
            self.is_running = True
            self.current_task = {
                "status": "running",
                "email": req.email,
                "username": req.username,
                "start_time": datetime.now(timezone.utc).isoformat(),
            }
            while not self.event_queue.empty():
                try:
                    self.event_queue.get_nowait()
                except queue.Empty:
                    break

        def _runner():
            try:
                # If proxy is configured, verify connectivity before passing
                proxy_to_use = req.proxy or config.proxy_url
                verified_exit_ip = ""
                if proxy_to_use:
                    net_check = network_validator.check_connectivity(timeout_sec=8)
                    if net_check["status"] == "online":
                        verified_exit_ip = net_check.get("exit_ip", "")
                    else:
                        if net_check.get("topup_required"):
                            self.publish_event({
                                "step": "topup_required",
                                "title": "Proxy Quota Exhausted",
                                "message": f"DataImpulse bandwidth is exhausted! Immediate top-up required: {net_check.get('topup_url')}",
                                "level": "error",
                            })
                        if config.proxy_required:
                            self.publish_event({
                                "step": "proxy_error",
                                "title": "Proxy Error",
                                "message": f"Proxy required but failed: {net_check.get('error')}",
                                "level": "error",
                            })
                            return
                        else:
                            self.publish_event({
                                "step": "proxy_fallback",
                                "title": "Proxy Offline",
                                "message": "Configured proxy unreachable. Falling back to direct connection.",
                                "level": "warning",
                            })
                            proxy_to_use = ""

                if proxy_to_use:
                    sticky_proxy = build_session_proxy(proxy_to_use)
                    if sticky_proxy != proxy_to_use:
                        proxy_to_use = sticky_proxy
                        self.publish_event({
                            "step": "proxy_sticky",
                            "title": "Sticky IP Session",
                            "message": "Assigned dedicated 30-min sticky DataImpulse residential IP for this session.",
                            "level": "info",
                        })

                account = AccountData(
                    email=req.email,
                    password=req.password,
                    username=req.username,
                    full_name=req.full_name or f"User {random.randint(100, 999)}",
                    email_password=req.email_password,
                    imap_server=req.imap_server,
                    imap_port=req.imap_port,
                    birthday=req.birthday or DEFAULT_BIRTHDAY,
                    proxy=proxy_to_use,
                    slow_mode=req.slow_mode,
                    step_delay_ms=req.step_delay_ms,
                    browser_type=req.browser_type,
                )

                # Save initial credentials immediately so nothing is lost if session pauses at checkpoint
                self.save_created_account({
                    "email": req.email,
                    "email_password": req.email_password,
                    "username": req.username,
                    "password": req.password,
                    "full_name": account.full_name,
                    "birthday": account.birthday,
                    "browser": req.browser_type,
                    "exit_ip": verified_exit_ip,
                    "status": "IN_PROGRESS",
                    "details": "Registration started",
                })

                def _track_event(evt: Dict[str, Any]) -> None:
                    self.publish_event(evt)
                    step = evt.get("step", "")
                    if step in ("form_submit", "otp_received", "human_needed"):
                        self.save_created_account({
                            "email": account.email,
                            "email_password": req.email_password,
                            "username": account.username,
                            "password": req.password,
                            "full_name": account.full_name,
                            "birthday": account.birthday,
                            "otp": (evt.get("data") or {}).get("otp", ""),
                            "browser": req.browser_type,
                            "exit_ip": verified_exit_ip,
                            "status": "CHECKPOINT" if step == "human_needed" else "VERIFYING",
                            "details": evt.get("message", ""),
                        })

                session = AutomationSession(
                    base_dir=APP_DIR,
                    callback=_track_event,
                    human_signal=self.human_signal,
                )

                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                try:
                    res = loop.run_until_complete(
                        session.register_account(account, headless=req.headless)
                    )
                finally:
                    try:
                        from core.browser_manager import async_browser_pool
                        loop.run_until_complete(async_browser_pool.close_loop_resources())
                    except Exception:
                        pass
                    loop.close()

                final_record = {
                    "email": res.get("email", req.email),
                    "email_password": req.email_password,
                    "username": res.get("username", req.username),
                    "password": req.password,
                    "full_name": account.full_name,
                    "birthday": account.birthday,
                    "otp": res.get("otp", ""),
                    "browser": req.browser_type,
                    "exit_ip": verified_exit_ip,
                    "status": "ACTIVE" if res.get("success") else (res.get("status") or "INCOMPLETE"),
                    "details": res.get("details", ""),
                }
                self.save_created_account(final_record)

                if res.get("success"):
                    self.publish_event({
                        "step": "complete",
                        "title": "Account Created!",
                        "message": f"Successfully registered @{res.get('username')} ({req.email}) — credentials saved to JSON/CSV.",
                        "level": "success",
                    })
                else:
                    self.publish_event({
                        "step": "failed",
                        "title": "Registration Incomplete",
                        "message": f"Result: {res.get('status')} - {res.get('details')} (Credentials preserved in vault)",
                        "level": "error",
                    })

            except Exception as e:
                logger.error("Account creation unhandled exception: %s", e)
                self.publish_event({
                    "step": "error",
                    "title": "Execution Error",
                    "message": str(e),
                    "level": "error",
                })
            finally:
                with self.active_lock:
                    self.is_running = False
                    self.current_task = {"status": "idle", "target": None, "start_time": None}

        thread = threading.Thread(target=_runner, daemon=True)
        thread.start()

        return {
            "success": True,
            "message": f"Account creation task started for {req.email} (@{req.username}).",
            "initial_username": req.username,
        }


# Global account creation singleton
account_creator = AccountCreationManager()
