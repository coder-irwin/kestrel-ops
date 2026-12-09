#!/usr/bin/env python3
"""TikTok Adapter bridging `tiktok_shared` diagnostics and sanitized account logs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from unified_suite.proxy_bridge import WORKSPACE_ROOT, sanitize_account_record
from unified_suite.adapters.instagram_adapter import _ensure_ig_imports

TT_SHARED_DIR = WORKSPACE_ROOT / "tiktok_shared"
TT_PHONE_DATA = WORKSPACE_ROOT / "tiktok_phone_webshare" / "data" / "tiktok_phone_accounts.json"
TT_POC_DATA = WORKSPACE_ROOT / "poc_script_tiktok" / "data" / "tiktok_accounts_record.json"


class TikTokAdapter:
    """Exposes unified TikTok reliability diagnostics, error taxonomy, and sanitized records."""

    def __init__(self, emit_event: Callable[[str, str, str, str, Optional[Dict[str, Any]]], None]):
        self.emit_event = emit_event
        self._ig_mods = _ensure_ig_imports()

        from tiktok_shared.config import TikTokSharedConfig
        from tiktok_shared.error_classifier import DIAGNOSTIC_SCHEMA_VERSION, ERROR_TAXONOMY
        from tiktok_shared.proxy_manager import DataImpulseProxyManager
        from tiktok_shared.rate_limiter import SharedRateLimiter
        from tiktok_shared.session_manager import SessionManager
        from tiktok_shared.telemetry import telemetry as tt_telemetry

        self.shared_cfg = TikTokSharedConfig.from_env(search_dirs=[TT_SHARED_DIR, WORKSPACE_ROOT])
        self.proxy_mgr = DataImpulseProxyManager(self.shared_cfg)
        self.rate_limiter = SharedRateLimiter()
        self.session_mgr = SessionManager(default_ttl_sec=self.shared_cfg.session_ttl_sec)
        self.tt_telemetry = tt_telemetry
        self.schema_version = DIAGNOSTIC_SCHEMA_VERSION
        self.error_taxonomy = ERROR_TAXONOMY

    def get_status(self) -> Dict[str, Any]:
        # Re-use live snapshot & unified report already collected by ig_ops_suite.browser_manager
        from core.browser_manager import (
            get_latest_redacted_har,
            get_tiktok_diagnostic_snapshot,
            get_unified_diagnostic_report,
        )

        rl_snap = self._ig_mods["rate_limiter"].get_status()
        cb_open = any(v.get("state") == "OPEN" for v in rl_snap.get("circuit_breakers", {}).values())
        diag_snap = get_tiktok_diagnostic_snapshot()
        unified_report = get_unified_diagnostic_report(
            cooldown_active=bool(rl_snap.get("suspended_scopes")),
            circuit_breaker_state="OPEN" if cb_open else "CLOSED",
        )
        har_summary = get_latest_redacted_har()

        return {
            "platform": "tiktok",
            "schema_version": self.schema_version,
            "config": {
                "browser_engine": self.shared_cfg.browser_engine,
                "country": self.shared_cfg.proxy_country.upper(),
                "sticky_ttl_min": self.shared_cfg.proxy_sticky_ttl_min,
                "timezone": self.shared_cfg.timezone_id or "host-default",
                "locale": self.shared_cfg.locale,
            },
            "shared_telemetry": self.tt_telemetry.get_summary(),
            "rate_limiter": rl_snap,
            "diagnostic_snapshot": diag_snap,
            "unified_report": unified_report,
            "har_summary": {
                "available": bool(har_summary.get("entries")),
                "entry_count": len(har_summary.get("entries", [])) if isinstance(har_summary, dict) else 0,
                "note": har_summary.get("note", ""),
            },
        }

    def get_taxonomy(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "categories": self.error_taxonomy,
        }

    def get_sanitized_records(self) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for path in (TT_PHONE_DATA, TT_POC_DATA):
            if path.is_file():
                try:
                    loaded = json.loads(path.read_text(encoding="utf-8"))
                    accts = loaded.get("accounts", []) if isinstance(loaded, dict) else loaded
                    if isinstance(accts, list):
                        for item in accts[-50:]:
                            if isinstance(item, dict):
                                rows.append(sanitize_account_record(item, "TikTok"))
                except Exception:
                    pass
        return list(reversed(rows))
