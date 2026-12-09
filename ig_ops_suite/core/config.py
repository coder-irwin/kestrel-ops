#!/usr/bin/env python3
"""Configuration management module for Standalone Instagram Suite.

OS-aware path resolution, environment variable validation, and clean template creation.
Zero hardcoded user paths.
"""

from __future__ import annotations

import os
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional


# Base directory dynamically resolved from file location
APP_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = APP_DIR / "config"
DATA_DIR = APP_DIR / "data"
LOGS_DIR = APP_DIR / "logs"
RUNTIME_DIR = APP_DIR / "runtime"


def load_env() -> Dict[str, str]:
    """Loads configuration from suite .env and workspace root .env if present."""
    loaded: Dict[str, str] = {}
    for env_file in (APP_DIR / ".env", APP_DIR.parent / ".env"):
        if env_file.is_file():
            try:
                with open(env_file, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith("#") and "=" in line:
                            k, v = line.split("=", 1)
                            k = k.strip()
                            v = v.strip().strip("'\"")
                            loaded.setdefault(k, v)
                            # Do not override explicitly passed OS environment variables
                            os.environ.setdefault(k, v)
            except Exception:
                pass
    return loaded


def _env_bool(key: str, default: bool = False) -> bool:
    raw = os.getenv(key)
    if raw is None:
        return default
    return raw.strip().lower() in ("true", "1", "yes", "on")


def _env_int(key: str, default: int, min_val: Optional[int] = None, max_val: Optional[int] = None) -> int:
    try:
        val = int(os.getenv(key, str(default)).strip())
    except (ValueError, TypeError):
        val = default
    if min_val is not None:
        val = max(min_val, val)
    if max_val is not None:
        val = min(max_val, val)
    return val


def _env_float(key: str, default: float, min_val: Optional[float] = None, max_val: Optional[float] = None) -> float:
    try:
        val = float(os.getenv(key, str(default)).strip())
    except (ValueError, TypeError):
        val = default
    if min_val is not None:
        val = max(min_val, val)
    if max_val is not None:
        val = min(max_val, val)
    return val


class InstagramConfig:
    """Central configuration class with strict validation."""

    def __init__(self):
        load_env()
        self.app_dir = APP_DIR
        self.config_dir = CONFIG_DIR
        self.data_dir = DATA_DIR
        self.logs_dir = LOGS_DIR
        self.runtime_dir = RUNTIME_DIR

        # Ensure all standard directories exist
        for d in [self.config_dir, self.data_dir, self.logs_dir, self.runtime_dir]:
            d.mkdir(parents=True, exist_ok=True)

        # Network & Server
        self.host = os.getenv("INSTAGRAM_HOST", "127.0.0.1")
        try:
            self.port = int(os.getenv("INSTAGRAM_PORT") or os.getenv("PORT", "5050"))
        except ValueError:
            self.port = 5050

        # Browser Profile
        custom_profile = os.getenv("INSTAGRAM_BROWSER_PROFILE")
        if custom_profile:
            self.browser_profile_dir = Path(custom_profile).expanduser().resolve()
        else:
            self.browser_profile_dir = self.data_dir / "browser_profile"
        self.browser_profile_dir.mkdir(parents=True, exist_ok=True)

        # Logging
        self.log_level = os.getenv("INSTAGRAM_LOG_LEVEL", "INFO").upper()

        # Proxy Configuration (Explicit and Configurable; falls back to root PROXY_SERVER/USER/PASS)
        self.proxy_url = (os.getenv("INSTAGRAM_PROXY") or os.getenv("DEFAULT_PROXY", "")).strip()
        if not self.proxy_url:
            _psrv = os.getenv("PROXY_SERVER", "").strip()
            _pusr = os.getenv("PROXY_USER", "").strip()
            _ppwd = os.getenv("PROXY_PASS", "").strip()
            if _psrv and _pusr and _pusr != "your_dataimpulse_username":
                if "@" in _psrv:
                    self.proxy_url = _psrv
                elif "://" in _psrv:
                    _scheme, _rest = _psrv.split("://", 1)
                    _auth = f"{_pusr}:{_ppwd}@" if _ppwd else f"{_pusr}@"
                    self.proxy_url = f"{_scheme}://{_auth}{_rest}"
        self.proxy_required = _env_bool("INSTAGRAM_PROXY_REQUIRED", False)
        self.proxy_sticky = _env_bool("INSTAGRAM_PROXY_STICKY", True)
        self.proxy_country = os.getenv("INSTAGRAM_PROXY_COUNTRY", "us").strip().lower()
        self.proxy_connect_timeout_sec = _env_int("PROXY_CONNECT_TIMEOUT_SEC", 8, min_val=2, max_val=60)
        self.proxy_max_retries = _env_int("PROXY_MAX_RETRIES", 2, min_val=0, max_val=5)

        # Browser Lifecycle & Performance (Operation-Specific Timeouts)
        self.browser_headless = _env_bool("BROWSER_HEADLESS", False)
        self.browser_startup_timeout_ms = _env_int("BROWSER_STARTUP_TIMEOUT_MS", 20000, min_val=3000, max_val=90000)
        self.browser_nav_timeout_ms = _env_int("BROWSER_NAVIGATION_TIMEOUT_MS", 30000, min_val=5000, max_val=120000)
        self.browser_dom_ready_timeout_ms = _env_int("BROWSER_DOM_READY_TIMEOUT_MS", 10000, min_val=1000, max_val=60000)
        self.browser_api_timeout_ms = _env_int("BROWSER_API_RESPONSE_TIMEOUT_MS", 15000, min_val=1000, max_val=60000)
        self.operation_deadline_sec = _env_float("OPERATION_DEADLINE_SEC", 120.0, min_val=10.0, max_val=600.0)
        self.browser_reuse_enabled = _env_bool("BROWSER_REUSE_ENABLED", True)
        self.browser_context_ttl_sec = _env_int("BROWSER_CONTEXT_TTL_SEC", 1800, min_val=60, max_val=86400)

        # Rate Limiting & Circuit Breaker
        self.rate_limit_max_concurrency = _env_int("RATE_LIMIT_MAX_CONCURRENCY", 4, min_val=1, max_val=32)
        self.rate_limit_retry_max = _env_int("RATE_LIMIT_RETRY_MAX", 3, min_val=0, max_val=10)
        self.rate_limit_base_backoff_sec = _env_float("RATE_LIMIT_BASE_BACKOFF_SEC", 1.0, min_val=0.1, max_val=30.0)
        self.rate_limit_max_backoff_sec = _env_float("RATE_LIMIT_MAX_BACKOFF_SEC", 30.0, min_val=1.0, max_val=300.0)
        self.rate_limit_circuit_threshold = _env_int("RATE_LIMIT_CIRCUIT_THRESHOLD", 5, min_val=1, max_val=50)
        self.rate_limit_circuit_reset_sec = _env_float("RATE_LIMIT_CIRCUIT_RESET_SEC", 30.0, min_val=1.0, max_val=600.0)
        self.rate_limit_account_per_min = _env_int("RATE_LIMIT_ACCOUNT_PER_MIN", 30, min_val=1, max_val=1000)
        self.rate_limit_endpoint_per_min = _env_int("RATE_LIMIT_ENDPOINT_PER_MIN", 60, min_val=1, max_val=2000)
        self.rate_limit_cache_ttl_sec = _env_float("RATE_LIMIT_CACHE_TTL_SEC", 15.0, min_val=0.0, max_val=600.0)

        # Operational Bounds & Safety
        self.safety_reassessment_interval = _env_int("INSTAGRAM_SAFETY_INTERVAL_SEC", 300, min_val=30, max_val=3600)

        # Secret / Identity bounds (strictly optional, non-automated)
        self.default_email = os.getenv("DEFAULT_EMAIL", "")

    def validate(self) -> List[str]:
        """Validates configuration sanity and returns a list of errors, if any."""
        errors: List[str] = []

        if not (1 <= self.port <= 65535):
            errors.append(f"Invalid port: {self.port}. Must be between 1 and 65535.")

        if self.proxy_required and not self.proxy_url:
            errors.append("Proxy is marked required (INSTAGRAM_PROXY_REQUIRED=true) but INSTAGRAM_PROXY is not configured.")

        # Verify filesystem permissions
        for d_name, d_path in [("data", self.data_dir), ("logs", self.logs_dir), ("runtime", self.runtime_dir)]:
            if not os.access(str(d_path), os.W_OK):
                errors.append(f"Directory {d_name} ({d_path}) is not writable by current user.")

        return errors

    def to_dict(self, mask_secrets: bool = True) -> Dict[str, Any]:
        """Returns safe serializable representation of configuration."""
        proxy_display = self.proxy_url
        if mask_secrets and proxy_display and "@" in proxy_display:
            # Mask user:pass in proxy URL
            proto, rest = proxy_display.split("://", 1) if "://" in proxy_display else ("http", proxy_display)
            if "@" in rest:
                auth, host_port = rest.split("@", 1)
                user = auth.split(":", 1)[0]
                proxy_display = f"{proto}://{user}:****@{host_port}"

        return {
            "app_dir": str(self.app_dir),
            "host": self.host,
            "port": self.port,
            "browser_profile_dir": str(self.browser_profile_dir),
            "log_level": self.log_level,
            "proxy_configured": bool(self.proxy_url),
            "proxy_display": proxy_display if proxy_display else "None (Direct Connection)",
            "safety_reassessment_interval": self.safety_reassessment_interval,
            "os": sys.platform,
        }


# Global configuration singleton
config = InstagramConfig()
