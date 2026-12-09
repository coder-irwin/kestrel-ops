#!/usr/bin/env python3
"""Dedicated multi-browser profile controller for Kestrel Ops Suite.

Supports launching Instagram, TikTok, or any URL via strict proxy isolation using:
  - Playwright Chromium (bundled default)
  - Google Chrome (system installed)
  - Microsoft Edge (system installed)
  - Brave Browser (system installed)
  - Playwright Firefox / WebKit (when installed)

Guarantees:
  - Isolated per-browser profile directories in data/browser_profile/<browser>.
  - Strict proxy verification before launch when INSTAGRAM_PROXY_REQUIRED=true.
"""

from __future__ import annotations

import asyncio
import atexit
from dataclasses import dataclass, field
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from core.config import config
from core.logger import get_logger
from core.network import NetworkValidator, build_session_proxy, network_validator
from core.rate_limiter import rate_limiter
from core.state import state_mgr
from core.telemetry import telemetry

logger = get_logger("browser_manager")

_BROWSER_THREAD: Optional[threading.Thread] = None
_STOP_EVENT = threading.Event()

PLATFORM_PRESETS: Dict[str, Dict[str, str]] = {
    "instagram": {"label": "Instagram", "url": "https://www.instagram.com/"},
    "instagram_signup": {"label": "Instagram Signup", "url": "https://www.instagram.com/accounts/emailsignup/"},
    "tiktok": {"label": "TikTok", "url": "https://www.tiktok.com/"},
    "tiktok_signup": {"label": "TikTok Signup", "url": "https://www.tiktok.com/signup"},
    "ip_check": {"label": "Verify Proxy IP", "url": "https://api.ipify.org/"},
}

BROWSER_CATALOG: Dict[str, Dict[str, Any]] = {
    "chromium": {
        "id": "chromium",
        "name": "Playwright Chromium (Bundled)",
        "engine": "chromium",
        "channel": None,
        "darwin_paths": [],
        "win_paths": [],
        "linux_bins": [],
    },
    "chrome": {
        "id": "chrome",
        "name": "Google Chrome",
        "engine": "chromium",
        "channel": "chrome",
        "darwin_paths": ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"],
        "win_paths": [
            r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
            r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
            r"%LocalAppData%\Google\Chrome\Application\chrome.exe",
        ],
        "linux_bins": ["google-chrome", "google-chrome-stable"],
    },
    "msedge": {
        "id": "msedge",
        "name": "Microsoft Edge",
        "engine": "chromium",
        "channel": "msedge",
        "darwin_paths": ["/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"],
        "win_paths": [
            r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
            r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
            r"%LocalAppData%\Microsoft\Edge\Application\msedge.exe",
        ],
        "linux_bins": ["microsoft-edge", "microsoft-edge-stable"],
    },
    "brave": {
        "id": "brave",
        "name": "Brave Browser",
        "engine": "chromium",
        "channel": None,
        "darwin_paths": ["/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"],
        "win_paths": [
            r"%ProgramFiles%\BraveSoftware\Brave-Browser\Application\brave.exe",
            r"%ProgramFiles(x86)%\BraveSoftware\Brave-Browser\Application\brave.exe",
            r"%LocalAppData%\BraveSoftware\Brave-Browser\Application\brave.exe",
        ],
        "linux_bins": ["brave-browser", "brave"],
    },
    "firefox": {
        "id": "firefox",
        "name": "Firefox (Playwright)",
        "engine": "firefox",
        "channel": None,
        "darwin_paths": ["/Applications/Firefox.app/Contents/MacOS/firefox"],
        "win_paths": [
            r"%ProgramFiles%\Mozilla Firefox\firefox.exe",
            r"%ProgramFiles(x86)%\Mozilla Firefox\firefox.exe",
            r"%LocalAppData%\Mozilla Firefox\firefox.exe",
        ],
        "linux_bins": ["firefox", "firefox-esr"],
    },
}


_ACTIVE_TIKTOK_OBSERVER: Any = None
_LATEST_REDACTED_HAR_PATH: Optional[Path] = None


def get_latest_redacted_har() -> Dict[str, Any]:
    """Returns latest sanitized HAR capture if present; never returns raw cookies/tokens."""
    if _LATEST_REDACTED_HAR_PATH and _LATEST_REDACTED_HAR_PATH.is_file():
        try:
            import json as _json
            return {"available": True, "har": _json.loads(_LATEST_REDACTED_HAR_PATH.read_text(encoding="utf-8"))}
        except Exception:
            pass
    return {"available": False, "har": None}


def is_tiktok_target(url: str) -> bool:
    return "tiktok.com" in (url or "").lower()


def get_tiktok_diagnostic_snapshot() -> Dict[str, Any]:
    """Returns latest sanitized manual TikTok diagnostic snapshot if observer is active."""
    if _ACTIVE_TIKTOK_OBSERVER is not None:
        return _ACTIVE_TIKTOK_OBSERVER.get_snapshot()
    return {
        "schema_version": "2.0.0",
        "project_name": "ig_ops_suite",
        "signup_mode": "manual",
        "current_state": "INITIALIZED",
        "operation_correlation_id": "",
        "security_redaction_status": "ACTIVE_ALLOWLIST_AND_RECURSIVE_SCRUB",
        "browser": {"connected": False, "engine": "", "version": "", "actual_timezone": "", "crashed": False},
        "proxy": {"provider": "DataImpulse", "connected": False, "error_category": "IDLE"},
        "page_state": {"current_url": "", "send_code_button": "absent", "captcha_visible": False, "validation_messages": [], "restriction_active": False},
        "http_status_counts": {},
        "recent_network_events": [],
        "console_errors": [],
        "failed_requests": [],
        "restriction_events": [],
        "auxiliary_events": [],
        "timeline": [],
    }


def get_unified_diagnostic_report(
    *,
    cooldown_active: bool = False,
    circuit_breaker_state: str = "CLOSED",
    retry_eligible: bool = False,
) -> Dict[str, Any]:
    """Returns Section 10 Unified Diagnostic Report across standardized health statuses."""
    if _ACTIVE_TIKTOK_OBSERVER is not None and hasattr(_ACTIVE_TIKTOK_OBSERVER, "build_unified_diagnostic_report"):
        return _ACTIVE_TIKTOK_OBSERVER.build_unified_diagnostic_report(
            cooldown_active=cooldown_active,
            circuit_breaker_state=circuit_breaker_state,
            retry_eligible=retry_eligible,
        )
    snap = get_tiktok_diagnostic_snapshot()
    return {
        "schema_version": snap.get("schema_version", "2.0.0"),
        "project_name": "ig_ops_suite",
        "overall_status": "HEALTHY",
        "browser_engine": snap["browser"]["engine"],
        "browser_version": snap["browser"]["version"],
        "signup_mode": "manual",
        "current_state": snap["current_state"],
        "operation_correlation_id": snap["operation_correlation_id"],
        "browser_lifecycle_status": "IDLE",
        "network_health": "IDLE",
        "proxy_health": snap["proxy"],
        "request_response_timing_ms": None,
        "error_category": "NONE",
        "application_error_code": None,
        "retry_eligibility": retry_eligible,
        "cooldown_status": "ACTIVE" if cooldown_active else "CLEAR",
        "circuit_breaker_status": circuit_breaker_state,
        "diagnostic_capture_status": "STANDBY",
        "security_redaction_status": snap["security_redaction_status"],
    }


def attach_tiktok_diagnostics(
    page: Any,
    browser: Any = None,
    engine: str = "",
    version: str = "",
    actual_timezone: str = "",
    proxy_info: Optional[Dict[str, Any]] = None,
) -> bool:
    """Attaches sanitized Phase 4 ManualDiagnosticObserver when `tiktok_shared` is present."""
    global _ACTIVE_TIKTOK_OBSERVER
    try:
        pkg_root = Path(__file__).resolve().parent.parent
        for candidate in (pkg_root, pkg_root.parent):
            if (candidate / "tiktok_shared" / "__init__.py").is_file() and str(candidate) not in sys.path:
                sys.path.append(str(candidate))
        from tiktok_shared.manual_observer import ManualDiagnosticObserver
        from tiktok_shared.structured_logger import structured_logger as tt_slogger
    except Exception:
        return False

    obs = ManualDiagnosticObserver(logger_inst=tt_slogger, project_name="ig_ops_suite", signup_mode="manual")
    obs.set_state("BROWSER_READY")
    if proxy_info:
        obs.set_proxy_status(proxy_info)
    obs.attach(browser=browser, page=page, engine=engine or "browser", version=version or "unknown", actual_timezone=actual_timezone)
    _ACTIVE_TIKTOK_OBSERVER = obs

    def _sync_suite_telemetry(resp: Any) -> None:
        try:
            st = int(resp.status)
            if st in (403, 429) or st >= 500:
                telemetry.record_status_only(st, endpoint=(resp.url or "").split("?")[0][:120])
        except Exception:
            pass

    page.on("response", _sync_suite_telemetry)
    return True


def find_system_executable(browser_id: str) -> Optional[str]:
    """Finds local system binary for Chrome, Edge, or Brave across macOS/Windows/Linux."""
    meta = BROWSER_CATALOG.get(browser_id)
    if not meta:
        return None

    if sys.platform.startswith("win"):
        for raw_path in meta["win_paths"]:
            expanded = os.path.expandvars(raw_path)
            if os.path.isfile(expanded):
                return expanded
    elif sys.platform == "darwin":
        for p in meta["darwin_paths"]:
            if os.path.isfile(p) and os.access(p, os.X_OK):
                return p
    else:
        for b in meta["linux_bins"]:
            found = shutil.which(b)
            if found:
                return found
    return None


def resolve_playwright_target(
    pw: Any,
    browser_choice: str = "chromium",
) -> Tuple[Any, Dict[str, Any], str]:
    """Resolves (playwright_browser_type, launch_kwargs, display_name) for any supported browser."""
    choice = (browser_choice or "chromium").strip().lower()
    if choice not in BROWSER_CATALOG:
        choice = "chromium"

    meta = BROWSER_CATALOG[choice]
    engine = meta["engine"]
    pw_type = getattr(pw, engine)
    kwargs: Dict[str, Any] = {}

    if engine == "chromium":
        kwargs["args"] = [
            "--no-default-browser-check",
            "--no-first-run",
            "--start-maximized",
        ]
        if choice == "brave":
            exe = find_system_executable("brave")
            if not exe:
                raise RuntimeError("Brave Browser is not installed on this machine.")
            kwargs["executable_path"] = exe
        elif meta["channel"]:
            exe = find_system_executable(choice)
            if exe:
                kwargs["executable_path"] = exe
            else:
                kwargs["channel"] = meta["channel"]

    elif engine == "firefox":
        exe_path = getattr(pw.firefox, "executable_path", "")
        if not exe_path or not os.path.exists(exe_path):
            raise RuntimeError(
                "Playwright Firefox is not installed yet. Run 'playwright install firefox' or select Chromium / Chrome / Edge."
            )

    return pw_type, kwargs, meta["name"]


COUNTRY_DEFAULT_TIMEZONES: Dict[str, str] = {
    "us": "America/New_York",
    "ca": "America/Toronto",
    "gb": "Europe/London",
    "uk": "Europe/London",
    "de": "Europe/Berlin",
    "fr": "Europe/Paris",
    "au": "Australia/Sydney",
}


def _resolve_proxy_timezone(exit_ip: Optional[str], country: str) -> tuple[Optional[str], Dict[str, Any]]:
    """Resolves actual IANA timezone & geo metadata for a verified proxy exit IP without blocking tests."""
    fallback_tz = COUNTRY_DEFAULT_TIMEZONES.get((country or "").strip().lower())
    geo: Dict[str, Any] = {"country": (country or "").upper() or None, "timezone": fallback_tz, "org": None}
    if not exit_ip or exit_ip in ("Unknown", "127.0.0.1") or exit_ip.startswith(("203.0.113.", "198.51.100.", "192.0.2.")) or "unittest" in sys.modules:
        return fallback_tz, geo
    try:
        import json as _json
        import urllib.request as _ureq
        opener = _ureq.build_opener(_ureq.ProxyHandler({}))
        req = _ureq.Request(f"https://ipinfo.io/{exit_ip}/json", headers={"User-Agent": "Kestrel OpsSuite/2.0"})
        with opener.open(req, timeout=2.5) as resp:
            data = _json.loads(resp.read().decode("utf-8", errors="replace"))
            tz = data.get("timezone") or fallback_tz
            geo["timezone"] = tz
            geo["country"] = data.get("country") or geo["country"]
            geo["org"] = data.get("org")
            return tz, geo
    except Exception:
        return fallback_tz, geo


class BrowserManager:
    """Manages dedicated browser profiles and manual user launch sessions."""

    def __init__(self, profile_dir: Optional[Path] = None):
        self.profile_dir = profile_dir or config.browser_profile_dir
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        self._active_browser_type: str = os.getenv("INSTAGRAM_DEFAULT_BROWSER", "chromium").strip().lower()
        self._browsers_cache: Optional[List[Dict[str, Any]]] = None
        self._browsers_cache_ts: float = 0.0
        self._browsers_cache_lock = threading.Lock()

    def get_available_browsers(self, force_refresh: bool = False, cache_ttl_sec: int = 60) -> List[Dict[str, Any]]:
        """Detects which browsers are installed and ready on this system (cached to avoid Playwright spawn lag)."""
        with self._browsers_cache_lock:
            if not force_refresh and self._browsers_cache is not None and (time.time() - self._browsers_cache_ts) < cache_ttl_sec:
                return [dict(item) for item in self._browsers_cache]

        pw_chromium_ok = False
        pw_firefox_ok = False
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as pw:
                try:
                    c_exe = getattr(pw.chromium, "executable_path", "")
                    pw_chromium_ok = bool(c_exe and os.path.exists(c_exe))
                except Exception:
                    pw_chromium_ok = False
                try:
                    f_exe = getattr(pw.firefox, "executable_path", "")
                    pw_firefox_ok = bool(f_exe and os.path.exists(f_exe))
                except Exception:
                    pw_firefox_ok = False
        except Exception:
            pass

        results: List[Dict[str, Any]] = []
        for bid, meta in BROWSER_CATALOG.items():
            available = False
            system_detected = False
            path_hint = ""
            if bid == "chromium":
                available = pw_chromium_ok
                system_detected = pw_chromium_ok
                path_hint = "Bundled Playwright Chromium" if available else "Needs install: playwright install chromium"
            elif bid == "firefox":
                sys_ff = find_system_executable("firefox")
                system_detected = bool(sys_ff)
                available = pw_firefox_ok
                if available:
                    path_hint = "Playwright Firefox Ready"
                elif sys_ff:
                    path_hint = f"System Firefox detected ({sys_ff}); click Install Deps for Playwright Firefox"
                else:
                    path_hint = "Optional: Install Firefox Engine"
            else:
                exe = find_system_executable(bid)
                system_detected = bool(exe)
                available = bool(exe)
                path_hint = exe or "Not detected on system"

            results.append({
                "id": bid,
                "name": meta["name"],
                "engine": meta["engine"],
                "available": available,
                "system_detected": system_detected,
                "path_hint": path_hint,
            })
        with self._browsers_cache_lock:
            self._browsers_cache = [dict(item) for item in results]
            self._browsers_cache_ts = time.time()
        return results

    def install_browser_dependencies(
        self,
        browser_ids: Optional[List[str]] = None,
        include_missing_firefox: bool = False,
    ) -> Dict[str, Any]:
        """Scans system browsers and installs missing Playwright engines & OS dependencies."""
        before = self.get_available_browsers()
        by_id = {b["id"]: b for b in before}

        engines_to_install: List[str] = []
        # Always ensure Chromium Playwright engine + deps are present
        if not by_id.get("chromium", {}).get("available") or (browser_ids and any(x in ("chromium", "chrome", "msedge", "brave") for x in browser_ids)):
            engines_to_install.append("chromium")

        # Install Firefox Playwright runtime if system Firefox exists, requested explicitly, or include_missing_firefox
        sys_ff_detected = by_id.get("firefox", {}).get("system_detected", False)
        pw_ff_ready = by_id.get("firefox", {}).get("available", False)
        if not pw_ff_ready and (sys_ff_detected or include_missing_firefox or (browser_ids and "firefox" in browser_ids)):
            engines_to_install.append("firefox")

        # Deduplicate preserving order
        seen = set()
        engines_to_install = [e for e in engines_to_install if not (e in seen or seen.add(e))]

        messages: List[str] = []
        success = True

        detected_names = [b["name"] for b in before if b.get("system_detected")]
        messages.append(f"Detected browsers on system: {', '.join(detected_names) if detected_names else 'None (will use Playwright Chromium)'}")

        if not engines_to_install:
            messages.append("All required Playwright browser dependencies are already installed.")
            return {
                "success": True,
                "installed": [],
                "messages": messages,
                "browsers": before,
            }

        installed: List[str] = []
        for engine in engines_to_install:
            cmd = [sys.executable, "-m", "playwright", "install"]
            if sys.platform.startswith("linux"):
                cmd.append("--with-deps")
            cmd.append(engine)

            logger.info("Installing browser dependencies via: %s", " ".join(cmd))
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
                if proc.returncode == 0:
                    installed.append(engine)
                    messages.append(f"[OK] Installed Playwright {engine} & runtime dependencies.")
                else:
                    success = False
                    err_txt = (proc.stderr or proc.stdout or f"exit code {proc.returncode}").strip()
                    messages.append(f"[ERROR] Failed installing {engine}: {err_txt[:220]}")
                    logger.warning("Playwright install %s failed: %s", engine, err_txt)
            except Exception as e:
                success = False
                messages.append(f"[ERROR] Exception installing {engine}: {e}")
                logger.warning("Playwright install %s error: %s", engine, e)

        after = self.get_available_browsers(force_refresh=True)
        return {
            "success": success,
            "installed": installed,
            "messages": messages,
            "browsers": after,
        }

    def is_browser_available(self) -> Tuple[bool, str]:
        """Checks if Playwright Chromium or any supported browser binary is available."""
        browsers = self.get_available_browsers()
        for b in browsers:
            if b["id"] == "chromium" and b["available"]:
                return True, "Playwright Chromium Installed"
        for b in browsers:
            if b["available"]:
                return True, f"{b['name']} Available ({b['path_hint']})"
        return False, "Neither Playwright Chromium nor a supported System Browser is available."

    def _is_thread_active(self) -> bool:
        return bool(_BROWSER_THREAD is not None and _BROWSER_THREAD.is_alive())

    def clear_browser_profiles(self) -> Dict[str, Any]:
        """Removes all saved cookies, caches, and profile folders for a fresh start."""
        if self._is_thread_active():
            return {
                "success": False,
                "message": "Close the active browser session first before clearing browser data.",
            }
        removed = 0
        try:
            if self.profile_dir.exists():
                for child in list(self.profile_dir.iterdir()):
                    try:
                        if child.is_dir():
                            shutil.rmtree(child)
                        else:
                            child.unlink()
                        removed += 1
                    except Exception as e:
                        logger.warning("Could not remove %s: %s", child, e)
            self.profile_dir.mkdir(parents=True, exist_ok=True)
            logger.info("Cleared %d browser profile folder(s) / entries for clean startup.", removed)
            return {
                "success": True,
                "removed_count": removed,
                "message": f"Cleared saved cookies, cache, and {removed} browser profile item(s).",
            }
        except Exception as e:
            logger.error("Failed clearing browser profiles: %s", e)
            return {"success": False, "message": f"Failed clearing profiles: {e}"}

    def launch_manual_browser(
        self,
        target_url: str = "https://www.instagram.com/",
        browser_type: str = "chromium",
        fresh_session: bool = True,
        replace_active: bool = False,
        capture_har: bool = False,
    ) -> Dict[str, Any]:
        """Launches isolated visible browser on Instagram, TikTok, or any URL via strict proxy."""
        global _BROWSER_THREAD, _LATEST_REDACTED_HAR_PATH

        if self._is_thread_active():
            if replace_active:
                self.close_browser()
                if _BROWSER_THREAD is not None:
                    _BROWSER_THREAD.join(timeout=5.0)
                if self._is_thread_active():
                    return {
                        "success": False,
                        "message": "Previous browser session is still closing; try again in a moment.",
                        "status": self.get_status(),
                    }
            else:
                return {
                    "success": True,
                    "message": f"Browser ({self._active_browser_type}) is already active on screen. Close it first to open a new session.",
                    "status": self.get_status(),
                }

        choice = (browser_type or "chromium").strip().lower()
        if choice not in BROWSER_CATALOG:
            return {
                "success": False,
                "message": f"Unsupported browser choice: {browser_type}",
            }

        # Validate target URL safely
        url = (target_url or "https://www.instagram.com/").strip()
        if url in PLATFORM_PRESETS:
            url = PLATFORM_PRESETS[url]["url"]
        if not url.startswith(("http://", "https://")):
            url = "https://" + url

        # Pre-validate selected browser availability
        avail_map = {b["id"]: b for b in self.get_available_browsers()}
        selected_info = avail_map.get(choice, {})
        if not selected_info.get("available"):
            return {
                "success": False,
                "message": f"{BROWSER_CATALOG[choice]['name']} is not installed on this system ({selected_info.get('path_hint', '')}). Choose another browser.",
            }

        # Check proxy if configured
        proxy_opts: Optional[Dict[str, str]] = None
        proxy_diag_info: Dict[str, Any] = {"provider": "DataImpulse", "configured": False, "connected": False, "error_category": "NONE"}
        resolved_tz: Optional[str] = None
        if config.proxy_url:
            valid, msg, creds = network_validator.parse_proxy()
            if valid and creds:
                sticky_url = build_session_proxy(config.proxy_url)
                sticky_nv = NetworkValidator(sticky_url) if sticky_url != config.proxy_url else network_validator
                net_check = sticky_nv.check_connectivity(timeout_sec=8)
                if net_check["status"] == "online":
                    _, _, sticky_creds = sticky_nv.parse_proxy()
                    proxy_opts = sticky_creds or creds
                    resolved_tz, geo_meta = _resolve_proxy_timezone(net_check.get("exit_ip"), config.proxy_country)
                    sess_id = ""
                    if proxy_opts and "sessid." in proxy_opts.get("username", ""):
                        sess_id = proxy_opts["username"].split("sessid.", 1)[1].split(";", 1)[0]
                    proxy_diag_info = {
                        "provider": "DataImpulse",
                        "configured": True,
                        "connected": True,
                        "exit_ip": net_check.get("exit_ip"),
                        "country": geo_meta.get("country"),
                        "org_asn": geo_meta.get("org"),
                        "latency_ms": net_check.get("latency_ms"),
                        "sticky_session_id": sess_id or None,
                        "error_category": "NONE",
                    }
                else:
                    if config.proxy_required:
                        logger.error("Cannot launch browser: %s", net_check.get("error"))
                        return {
                            "success": False,
                            "message": f"NETWORK CONFIGURATION ERROR: {net_check.get('error')}",
                        }
                    else:
                        logger.warning("Configured proxy unreachable (%s). Launching browser with direct connection.", net_check.get("error"))
                        proxy_opts = None
            elif config.proxy_required:
                logger.error("Cannot launch browser: %s", msg)
                return {
                    "success": False,
                    "message": f"NETWORK CONFIGURATION ERROR: {msg}",
                }

        profile_subdir = self.profile_dir / choice
        profile_subdir.mkdir(parents=True, exist_ok=True)
        self._active_browser_type = choice
        _STOP_EVENT.clear()

        def _worker():
            try:
                from playwright.sync_api import sync_playwright
                with sync_playwright() as p:
                    pw_type, base_kwargs, display_name = resolve_playwright_target(p, choice)
                    launch_kwargs: Dict[str, Any] = {
                        "headless": False,
                        "args": ["--no-default-browser-check", "--no-first-run"],
                        "timeout": config.browser_startup_timeout_ms,
                    }
                    launch_kwargs.update(base_kwargs)
                    if proxy_opts:
                        launch_kwargs["proxy"] = {
                            "server": proxy_opts["server"],
                            "username": proxy_opts["username"],
                            "password": proxy_opts["password"],
                        }

                    raw_har_path: Optional[Path] = None
                    clean_har_path: Optional[Path] = None
                    if capture_har:
                        import tempfile
                        fd, tmp_har = tempfile.mkstemp(prefix="_raw_har_", suffix=".har")
                        os.close(fd)
                        raw_har_path = Path(tmp_har)
                        clean_har_path = config.logs_dir / "latest_manual_session.redacted.har"

                    browser_instance = None
                    if fresh_session:
                        logger.info("Launching FRESH clean window %s (%s, tz=%s) -> %s", display_name, choice, resolved_tz or "host", url)
                        browser_instance = pw_type.launch(**launch_kwargs)
                        ctx_kwargs: Dict[str, Any] = {"locale": "en-US"}
                        if resolved_tz:
                            ctx_kwargs["timezone_id"] = resolved_tz
                        if choice != "firefox":
                            ctx_kwargs["no_viewport"] = True
                        if raw_har_path is not None:
                            ctx_kwargs["record_har_path"] = str(raw_har_path)
                            ctx_kwargs["record_har_mode"] = "full"
                        context = browser_instance.new_context(**ctx_kwargs)
                        context.clear_cookies()
                        page = context.new_page()
                    else:
                        launch_kwargs["user_data_dir"] = str(profile_subdir)
                        if resolved_tz:
                            launch_kwargs["timezone_id"] = resolved_tz
                        if raw_har_path is not None:
                            launch_kwargs["record_har_path"] = str(raw_har_path)
                            launch_kwargs["record_har_mode"] = "full"
                        logger.info("Launching persistent %s (%s, tz=%s) at: %s -> %s", display_name, choice, resolved_tz or "host", profile_subdir, url)
                        context = pw_type.launch_persistent_context(**launch_kwargs)
                        page = context.pages[0] if context.pages else context.new_page()

                    state_mgr.record_browser_launch(os.getpid())
                    try:
                        page.set_default_timeout(config.browser_api_timeout_ms)
                        page.set_default_navigation_timeout(config.browser_nav_timeout_ms)
                    except Exception:
                        pass
                    if is_tiktok_target(url):
                        attach_tiktok_diagnostics(
                            page,
                            browser=browser_instance,
                            engine=choice,
                            version=display_name,
                            actual_timezone=resolved_tz or "",
                            proxy_info=proxy_diag_info,
                        )
                    logger.info("Browser active (%s). Navigating to %s...", display_name, url)

                    try:
                        for nav_attempt in range(2):
                            try:
                                page.goto(url, wait_until="domcontentloaded", timeout=config.browser_nav_timeout_ms)
                                telemetry.record_request(True, status_code=200, endpoint=url)
                                break
                            except Exception as nav_e:
                                telemetry.record_request(False, endpoint=url)
                                if nav_attempt == 0:
                                    telemetry.record_retry(f"manual_browser goto: {nav_e}")
                                    page.wait_for_timeout(1000)
                                else:
                                    logger.warning("Initial navigation notice: %s", nav_e)

                        while (
                            not page.is_closed()
                            and not _STOP_EVENT.is_set()
                            and (browser_instance is None or browser_instance.is_connected())
                        ):
                            if is_tiktok_target(url) and _ACTIVE_TIKTOK_OBSERVER is not None:
                                _ACTIVE_TIKTOK_OBSERVER.poll_dom_state(page)
                            page.wait_for_timeout(800)
                    except Exception:
                        pass
                    finally:
                        try:
                            context.close()
                        except Exception:
                            pass
                        if browser_instance is not None:
                            try:
                                browser_instance.close()
                            except Exception:
                                pass
                        if raw_har_path is not None and clean_har_path is not None:
                            try:
                                pkg_root = Path(__file__).resolve().parent.parent
                                for cand in (pkg_root, pkg_root.parent):
                                    if (cand / "tiktok_shared" / "__init__.py").is_file() and str(cand) not in sys.path:
                                        sys.path.append(str(cand))
                                from tiktok_shared.structured_logger import sanitize_har_file
                                sanitize_har_file(raw_har_path, clean_har_path)
                                _LATEST_REDACTED_HAR_PATH = clean_har_path
                            except Exception:
                                try:
                                    raw_har_path.unlink(missing_ok=True)
                                except Exception:
                                    pass
                        state_mgr.record_browser_close()
                        logger.info("Browser session (%s) closed.", display_name)
            except Exception as ex:
                logger.error("Browser launch failed via Playwright (%s): %s", choice, ex)
                telemetry.record_browser_init_failure(f"{choice}: {ex}")
                state_mgr.record_browser_close()
                state_mgr.record_crash(f"Browser runtime error: {ex}")

        _BROWSER_THREAD = threading.Thread(target=_worker, daemon=True)
        _BROWSER_THREAD.start()

        browser_name = BROWSER_CATALOG[choice]["name"]
        mode_desc = "Fresh Clean Window (zero cookies)" if fresh_session else "Saved Profile"
        return {
            "success": True,
            "message": f"Launched {browser_name} [{mode_desc}] -> {url}" + (" (via Sticky DataImpulse Proxy)" if proxy_opts else ""),
            "browser": choice,
            "fresh_session": fresh_session,
            "url": url,
            "profile_dir": str(profile_subdir),
        }

    def close_browser(self) -> Dict[str, Any]:
        """Requests closure of active browser sessions."""
        _STOP_EVENT.set()
        state_mgr.record_browser_close()
        return {"success": True, "message": "Close signal sent to active browser session."}

    def get_status(self) -> Dict[str, Any]:
        """Returns live browser status."""
        state = state_mgr.get_all().get("browser", {})
        available, desc = self.is_browser_available()
        running = self._is_thread_active()
        if not running and state.get("is_running"):
            state_mgr.record_browser_close()
        return {
            "is_running": running,
            "active_browser": self._active_browser_type,
            "last_opened_at": state.get("last_opened_at"),
            "profile_dir": str(self.profile_dir),
            "runtime_available": available,
            "runtime_desc": desc,
        }


@dataclass
class BrowserSessionHandle:
    """Managed handle wrapping a Playwright Browser + Context + Page with crash/disconnect flags."""

    browser: Any
    context: Any
    page: Any
    browser_type: str
    pool_key: str
    owns_browser: bool = False
    crashed: bool = False
    disconnected: bool = False
    created_at: float = field(default_factory=time.time)

    def is_healthy(self) -> bool:
        try:
            if self.crashed or self.disconnected:
                return False
            if self.browser is not None and not self.browser.is_connected():
                return False
            if self.page is not None and self.page.is_closed():
                return False
            return True
        except Exception:
            return False


async def goto_with_retry(
    page: Any,
    url: str,
    max_retries: int = 2,
    timeout_ms: Optional[int] = None,
    wait_until: str = "domcontentloaded",
) -> Any:
    """Navigates cleanly with timeout handling, backoff + jitter, and telemetry tracking."""
    t_ms = timeout_ms or config.browser_nav_timeout_ms
    last_exc: Optional[Exception] = None
    for attempt in range(max_retries + 1):
        t0 = time.time()
        try:
            resp = await page.goto(url, wait_until=wait_until, timeout=t_ms)
            latency_ms = round((time.time() - t0) * 1000, 2)
            status = resp.status if resp else 200
            ok = status < 400
            telemetry.record_request(ok, status_code=status, latency_ms=latency_ms, endpoint=url)
            return resp
        except Exception as exc:
            latency_ms = round((time.time() - t0) * 1000, 2)
            telemetry.record_request(False, latency_ms=latency_ms, endpoint=url)
            last_exc = exc
            if attempt < max_retries:
                delay_s = min(8.0, 0.8 * (2 ** attempt) + random.uniform(0.1, 0.5))
                telemetry.record_retry(f"goto_with_retry({url}): {exc}")
                logger.warning("Navigation attempt %d/%d failed (%s). Retrying in %.2fs...", attempt + 1, max_retries + 1, exc, delay_s)
                await asyncio.sleep(delay_s)
                continue
            raise
    if last_exc:
        raise last_exc


class AsyncBrowserPool:
    """Manages reusable Playwright browser instances & clean isolated contexts for automation."""

    def __init__(self, context_ttl_sec: Optional[int] = None):
        self.context_ttl_sec = context_ttl_sec if context_ttl_sec is not None else config.browser_context_ttl_sec
        self._browsers: Dict[Tuple[int, str], Tuple[Any, float]] = {}
        self._pw_drivers: Dict[int, Any] = {}
        self._lock = threading.Lock()

    def _pool_key(self, browser_choice: str, headless: bool, proxy_cfg: Optional[Dict[str, str]]) -> str:
        proxy_part = ""
        if proxy_cfg:
            proxy_part = f"{proxy_cfg.get('server', '')}|{proxy_cfg.get('username', '')}"
        return f"{browser_choice}|{headless}|{proxy_part}"

    def _attach_observers(self, handle: BrowserSessionHandle) -> None:
        """Attaches crash, disconnect, and HTTP response telemetry hooks without altering browser identity."""
        def _on_disconnected(*_args):
            handle.disconnected = True
            telemetry.record_session_expiration(f"Browser disconnected ({handle.browser_type})")
            logger.warning("Browser disconnected unexpectedly (%s).", handle.browser_type)

        def _on_crash(*_args):
            handle.crashed = True
            telemetry.record_session_expiration(f"Page crashed ({handle.browser_type})")
            logger.error("Browser page crashed (%s).", handle.browser_type)

        def _on_response(resp):
            try:
                st = resp.status
                if st in (403, 429) or (500 <= st < 600):
                    url = resp.url or ""
                    # Track sub-resource/API status anomalies in centralized telemetry
                    telemetry.record_status_only(st, endpoint=url[:120])
                    if st == 429:
                        logger.warning("Target returned HTTP 429 Rate Limit on %s", url[:120])
            except Exception:
                pass

        try:
            if handle.browser is not None:
                handle.browser.on("disconnected", _on_disconnected)
        except Exception:
            pass
        try:
            if handle.page is not None:
                handle.page.on("crash", _on_crash)
                handle.page.on("response", _on_response)
        except Exception:
            pass

    async def acquire(
        self,
        browser_choice: str = "chromium",
        headless: bool = False,
        proxy_cfg: Optional[Dict[str, str]] = None,
        context_kwargs: Optional[Dict[str, Any]] = None,
        reuse_browser: Optional[bool] = None,
    ) -> BrowserSessionHandle:
        """Acquires a fresh isolated BrowserContext + Page, optionally reusing a healthy pooled Browser."""
        from playwright.async_api import async_playwright

        allow_reuse = config.browser_reuse_enabled if reuse_browser is None else reuse_browser
        loop_id = id(asyncio.get_running_loop())
        pkey = self._pool_key(browser_choice, headless, proxy_cfg)

        pw = self._pw_drivers.get(loop_id)
        if pw is None:
            pw = await async_playwright().start()
            self._pw_drivers[loop_id] = pw

        browser = None
        owns_browser = not allow_reuse

        if allow_reuse:
            entry = self._browsers.get((loop_id, pkey))
            if entry is not None:
                cached_browser, born_at = entry
                age = time.time() - born_at
                try:
                    if cached_browser.is_connected() and age < self.context_ttl_sec:
                        browser = cached_browser
                        owns_browser = False
                    else:
                        self._browsers.pop((loop_id, pkey), None)
                        if age >= self.context_ttl_sec:
                            telemetry.record_session_expiration(f"Pooled browser TTL reached ({int(age)}s)")
                        try:
                            await cached_browser.close()
                        except Exception:
                            pass
                except Exception:
                    self._browsers.pop((loop_id, pkey), None)

        if browser is None:
            try:
                pw_type, base_kwargs, _ = resolve_playwright_target(pw, browser_choice)
                launch_kwargs: Dict[str, Any] = {"headless": headless}
                launch_kwargs.update(base_kwargs)
                if "args" in launch_kwargs and "--no-sandbox" not in launch_kwargs["args"]:
                    launch_kwargs["args"] = list(launch_kwargs["args"]) + ["--no-sandbox"]
                if proxy_cfg:
                    launch_kwargs["proxy"] = proxy_cfg
                browser = await pw_type.launch(**launch_kwargs)
                if allow_reuse:
                    self._browsers[(loop_id, pkey)] = (browser, time.time())
            except Exception as exc:
                telemetry.record_browser_init_failure(f"{browser_choice}: {exc}")
                raise

        ctx_opts = dict(context_kwargs or {"viewport": {"width": 1280, "height": 800}, "locale": "en-US"})
        context = await browser.new_context(**ctx_opts)
        await context.clear_cookies()
        page = await context.new_page()

        handle = BrowserSessionHandle(
            browser=browser,
            context=context,
            page=page,
            browser_type=browser_choice,
            pool_key=pkey,
            owns_browser=owns_browser,
        )
        self._attach_observers(handle)
        return handle

    async def release(self, handle: Optional[BrowserSessionHandle], force_close_browser: bool = False) -> None:
        """Closes context/page cleanly; closes underlying browser only if non-reusable, crashed, or forced."""
        if handle is None:
            return
        try:
            await handle.context.close()
        except Exception:
            pass

        should_close_browser = force_close_browser or handle.owns_browser or handle.crashed or handle.disconnected
        if should_close_browser and handle.browser is not None:
            loop_id = id(asyncio.get_running_loop())
            self._browsers.pop((loop_id, handle.pool_key), None)
            try:
                await handle.browser.close()
            except Exception:
                pass

    async def close_loop_resources(self) -> None:
        """Gracefully closes all pooled browsers and Playwright drivers for the current asyncio loop."""
        loop_id = id(asyncio.get_running_loop())
        keys = [k for k in list(self._browsers.keys()) if k[0] == loop_id]
        for k in keys:
            browser, _ = self._browsers.pop(k, (None, 0.0))
            if browser is not None:
                try:
                    await browser.close()
                except Exception:
                    pass
        pw = self._pw_drivers.pop(loop_id, None)
        if pw is not None:
            try:
                await pw.stop()
            except Exception:
                pass


# Global browser manager & async pool singletons
browser_manager = BrowserManager()
async_browser_pool = AsyncBrowserPool()
atexit.register(browser_manager.close_browser)
