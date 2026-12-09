#!/usr/bin/env python3
"""Centralized Configuration for Shared TikTok Automation Core.

Loads environment variables without polluting urllib's environment proxy globals
and enforces DataImpulse as the sole residential proxy provider.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
from typing import Dict, List, Optional
import urllib.parse

PACKAGE_DIR = Path(__file__).resolve().parent
WORKSPACE_DIR = PACKAGE_DIR.parent


def load_env_map(search_dirs: Optional[List[Path]] = None) -> Dict[str, str]:
    """Reads .env files cleanly without mutating os.environ with urllib *_PROXY keys."""
    dirs = search_dirs or [PACKAGE_DIR, WORKSPACE_DIR]
    values: Dict[str, str] = {}
    for directory in dirs:
        env_path = Path(directory) / ".env"
        if env_path.is_file():
            try:
                for raw_line in env_path.read_text(encoding="utf-8").splitlines():
                    line = raw_line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        k, v = line.split("=", 1)
                        values[k.strip()] = v.strip().strip("'\"")
            except Exception:
                pass
    # Process environment overrides .env file when explicitly set
    for key in (
        "PROXY_SERVER",
        "PROXY_HOST",
        "PROXY_PORT",
        "PROXY_USER",
        "PROXY_PASS",
        "PROXY_COUNTRY",
        "PROXY_STICKY_TTL_MIN",
        "PROXY_TIMEOUT_SEC",
        "PROXY_MAX_RETRIES",
        "TIKTOK_BROWSER_ENGINE",
        "TIKTOK_HEADLESS",
        "TIKTOK_LOCALE",
        "TIKTOK_TIMEZONE_ID",
        "TIKTOK_NAV_TIMEOUT_MS",
        "TIKTOK_STARTUP_TIMEOUT_MS",
        "TIKTOK_DOM_READY_TIMEOUT_MS",
        "TIKTOK_USER_INTERACTION_TIMEOUT_MS",
        "TIKTOK_API_RESPONSE_TIMEOUT_MS",
        "TIKTOK_OPERATION_DEADLINE_SEC",
        "TIKTOK_SESSION_TTL_SEC",
        "TIKTOK_ACCOUNT_QUOTA_PER_HOUR",
        "TIKTOK_DEST_QUOTA_PER_HOUR",
        "TIKTOK_ATTEMPT_COOLDOWN_SEC",
        "TIKTOK_CIRCUIT_THRESHOLD",
        "TIKTOK_CIRCUIT_RESET_SEC",
        "TIKTOK_LOG_DIR",
        "TIKTOK_DATA_DIR",
    ):
        val = os.getenv(key)
        if val is not None and val != "":
            values[key] = val
    return values


def _parse_bool(val: Optional[str], default: bool) -> bool:
    if val is None or val == "":
        return default
    return str(val).strip().lower() in ("1", "true", "yes", "on")


def _parse_int(val: Optional[str], default: int, min_val: int, max_val: int) -> int:
    try:
        num = int(str(val).strip())
    except (TypeError, ValueError):
        num = default
    return max(min_val, min(max_val, num))


def _parse_float(val: Optional[str], default: float, min_val: float, max_val: float) -> float:
    try:
        num = float(str(val).strip())
    except (TypeError, ValueError):
        num = default
    return max(min_val, min(max_val, num))


@dataclass
class TimeoutPolicy:
    """Operation-specific bounded timeout policy replacing arbitrary short defaults."""

    browser_startup_timeout_ms: int = 20_000
    navigation_timeout_ms: int = 30_000
    dom_ready_timeout_ms: int = 10_000
    user_interaction_timeout_ms: int = 15_000
    api_response_timeout_ms: int = 15_000
    overall_operation_deadline_sec: float = 120.0


@dataclass
class TikTokSharedConfig:
    """Validated runtime settings for shared TikTok automation components."""

    proxy_server: str = ""
    proxy_host: str = ""
    proxy_port: int = 823
    proxy_user: str = ""
    proxy_pass: str = ""
    proxy_country: str = "us"
    proxy_sticky_ttl_min: int = 30
    proxy_timeout_sec: float = 8.0
    proxy_max_retries: int = 2

    browser_engine: str = "chrome"  # "chrome" | "chromium"
    headless: bool = False
    locale: str = "en-US"
    timezone_id: Optional[str] = None
    nav_timeout_ms: int = 30_000
    timeouts: TimeoutPolicy = field(default_factory=TimeoutPolicy)
    session_ttl_sec: int = 1800

    account_quota_per_hour: int = 3
    dest_quota_per_hour: int = 2
    attempt_cooldown_sec: float = 1800.0
    circuit_threshold: int = 3
    circuit_reset_sec: float = 60.0

    log_dir: Path = field(default_factory=lambda: PACKAGE_DIR / "logs")
    data_dir: Path = field(default_factory=lambda: PACKAGE_DIR / "data")

    @classmethod
    def from_env(cls, search_dirs: Optional[List[Path]] = None) -> "TikTokSharedConfig":
        env = load_env_map(search_dirs=search_dirs)

        raw_server = (env.get("PROXY_SERVER") or "").strip()
        raw_host = (env.get("PROXY_HOST") or "").strip()
        raw_port = env.get("PROXY_PORT")

        if raw_server:
            normalized = raw_server if "://" in raw_server else f"http://{raw_server}"
            parsed = urllib.parse.urlparse(normalized)
            host = parsed.hostname or raw_host
            port = parsed.port or _parse_int(raw_port, 823, 1, 65535)
            server = f"{parsed.scheme}://{host}:{port}" if host else ""
        elif raw_host:
            port = _parse_int(raw_port, 823, 1, 65535)
            host = raw_host
            server = f"http://{host}:{port}"
        else:
            host = ""
            port = 823
            server = ""

        engine = (env.get("TIKTOK_BROWSER_ENGINE") or "chrome").strip().lower()
        if engine not in ("chrome", "chromium"):
            engine = "chrome"

        tz_raw = (env.get("TIKTOK_TIMEZONE_ID") or "").strip() or None

        log_dir = Path(env["TIKTOK_LOG_DIR"]).expanduser().resolve() if env.get("TIKTOK_LOG_DIR") else PACKAGE_DIR / "logs"
        data_dir = Path(env["TIKTOK_DATA_DIR"]).expanduser().resolve() if env.get("TIKTOK_DATA_DIR") else PACKAGE_DIR / "data"
        log_dir.mkdir(parents=True, exist_ok=True)
        data_dir.mkdir(parents=True, exist_ok=True)

        nav_ms = _parse_int(env.get("TIKTOK_NAV_TIMEOUT_MS"), 30000, 3000, 120000)
        timeouts = TimeoutPolicy(
            browser_startup_timeout_ms=_parse_int(env.get("TIKTOK_STARTUP_TIMEOUT_MS"), 20000, 3000, 90000),
            navigation_timeout_ms=nav_ms,
            dom_ready_timeout_ms=_parse_int(env.get("TIKTOK_DOM_READY_TIMEOUT_MS"), 10000, 1000, 60000),
            user_interaction_timeout_ms=_parse_int(env.get("TIKTOK_USER_INTERACTION_TIMEOUT_MS"), 15000, 1000, 120000),
            api_response_timeout_ms=_parse_int(env.get("TIKTOK_API_RESPONSE_TIMEOUT_MS"), 15000, 1000, 60000),
            overall_operation_deadline_sec=_parse_float(env.get("TIKTOK_OPERATION_DEADLINE_SEC"), 120.0, 10.0, 600.0),
        )

        return cls(
            proxy_server=server,
            proxy_host=host,
            proxy_port=port,
            proxy_user=(env.get("PROXY_USER") or "").strip(),
            proxy_pass=(env.get("PROXY_PASS") or "").strip(),
            proxy_country=(env.get("PROXY_COUNTRY") or "us").strip().lower(),
            proxy_sticky_ttl_min=_parse_int(env.get("PROXY_STICKY_TTL_MIN"), 30, 1, 1440),
            proxy_timeout_sec=_parse_float(env.get("PROXY_TIMEOUT_SEC"), 8.0, 1.0, 60.0),
            proxy_max_retries=_parse_int(env.get("PROXY_MAX_RETRIES"), 2, 0, 5),
            browser_engine=engine,
            headless=_parse_bool(env.get("TIKTOK_HEADLESS"), False),
            locale=(env.get("TIKTOK_LOCALE") or "en-US").strip(),
            timezone_id=tz_raw,
            nav_timeout_ms=nav_ms,
            timeouts=timeouts,
            session_ttl_sec=_parse_int(env.get("TIKTOK_SESSION_TTL_SEC"), 1800, 60, 86400),
            account_quota_per_hour=_parse_int(env.get("TIKTOK_ACCOUNT_QUOTA_PER_HOUR"), 3, 1, 50),
            dest_quota_per_hour=_parse_int(env.get("TIKTOK_DEST_QUOTA_PER_HOUR"), 2, 1, 20),
            attempt_cooldown_sec=_parse_float(env.get("TIKTOK_ATTEMPT_COOLDOWN_SEC"), 1800.0, 1.0, 86400.0),
            circuit_threshold=_parse_int(env.get("TIKTOK_CIRCUIT_THRESHOLD"), 3, 1, 20),
            circuit_reset_sec=_parse_float(env.get("TIKTOK_CIRCUIT_RESET_SEC"), 60.0, 1.0, 3600.0),
            log_dir=log_dir,
            data_dir=data_dir,
        )


shared_config = TikTokSharedConfig.from_env()
