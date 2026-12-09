#!/usr/bin/env python3
"""Unified Suite Coordinator aggregating YouTube, Instagram, and TikTok engines."""

from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import queue
import sys
import time
from typing import Any, Dict, List, Optional

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from unified_suite.adapters.instagram_adapter import InstagramAdapter
from unified_suite.adapters.tiktok_adapter import TikTokAdapter
from unified_suite.adapters.youtube_adapter import YouTubeAdapter
from unified_suite.proxy_bridge import validate_dataimpulse_proxy


def _load_workspace_env() -> None:
    """Loads root and suite .env defaults without overriding explicit OS env vars."""
    candidates = [
        WORKSPACE_ROOT / ".env",
        WORKSPACE_ROOT / "ig_ops_suite" / ".env",
        WORKSPACE_ROOT / "yt_watch_engine" / ".env",
    ]
    for path in candidates:
        if path.is_file():
            try:
                for raw in path.read_text(encoding="utf-8").splitlines():
                    line = raw.strip()
                    if line and not line.startswith("#") and "=" in line:
                        k, v = line.split("=", 1)
                        os.environ.setdefault(k.strip(), v.strip().strip("'\""))
            except Exception:
                pass


_load_workspace_env()


class SuiteCoordinator:
    """Single-interface control plane orchestrator across YT, Instagram, and TikTok."""

    def __init__(self):
        self.started_at = time.time()
        self.event_queue: queue.Queue = queue.Queue(maxsize=1000)
        self.instagram = InstagramAdapter(self.publish_event)
        self.tiktok = TikTokAdapter(self.publish_event)
        self.youtube = YouTubeAdapter(self.publish_event)

    def publish_event(
        self,
        platform: str,
        level: str,
        title: str,
        message: str,
        data: Optional[Dict[str, Any]] = None,
    ) -> None:
        payload = {
            "timestamp": datetime.now(timezone.utc).strftime("%H:%M:%S UTC"),
            "platform": platform,
            "level": level,
            "title": title,
            "message": message,
            "data": data or {},
        }
        try:
            self.event_queue.put_nowait(payload)
        except queue.Full:
            try:
                self.event_queue.get_nowait()
                self.event_queue.put_nowait(payload)
            except Exception:
                pass

    def uptime_str(self) -> str:
        secs = int(time.time() - self.started_at)
        hrs, rem = divmod(secs, 3600)
        mins, sec = divmod(rem, 60)
        if hrs:
            return f"{hrs}h {mins}m {sec}s"
        if mins:
            return f"{mins}m {sec}s"
        return f"{sec}s"

    def get_overview(self, refresh_network: bool = False) -> Dict[str, Any]:
        ig_st = self.instagram.get_status(use_cache=not refresh_network)
        tt_st = self.tiktok.get_status()
        yt_st = self.youtube.get_status()

        ig_accts = self.instagram.get_sanitized_accounts()
        tt_accts = self.tiktok.get_sanitized_records()

        return {
            "service": {
                "name": "Kestrel Ops Control Plane",
                "version": "1.0.0",
                "uptime": self.uptime_str(),
                "pid": os.getpid(),
                "timestamp": datetime.now(timezone.utc).isoformat(),
            },
            "youtube": yt_st,
            "instagram": ig_st,
            "tiktok": tt_st,
            "registry_totals": {
                "youtube_attempts": yt_st.get("history_summary", {}).get("total_attempts", 0),
                "instagram_records": len(ig_accts),
                "tiktok_records": len(tt_accts),
            },
        }

    def get_unified_accounts(self, platform: Optional[str] = None) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        target = (platform or "all").strip().lower()
        if target in ("all", "instagram"):
            rows.extend(self.instagram.get_sanitized_accounts())
        if target in ("all", "tiktok"):
            rows.extend(self.tiktok.get_sanitized_records())
        if target in ("all", "youtube"):
            for s in self.youtube.get_recent_sessions(limit=25):
                rows.append({
                    "platform": "YouTube",
                    "timestamp": s.get("timestamp", ""),
                    "mode": f"view ({s.get('quality', '144p')})",
                    "username": s.get("session_id", "-"),
                    "contact_masked": s.get("target_url", "-"),
                    "status": s.get("status", "UNKNOWN"),
                    "outcome": f"{s.get('watch_seconds', 0)}s | saved {s.get('bandwidth_saved_mb', 0)} MB",
                    "browser": "chromium",
                    "exit_ip": s.get("proxy", "-"),
                })
        rows.sort(key=lambda x: str(x.get("timestamp", "")), reverse=True)
        return rows[:100]

    def probe_proxy(self, custom_proxy: Optional[str] = None, country: str = "us") -> Dict[str, Any]:
        proxy_url = (custom_proxy or "").strip()
        if not proxy_url:
            for candidate in (
                self.instagram._mods["config"].proxy_url,
                os.getenv("INSTAGRAM_PROXY"),
                os.getenv("DEFAULT_PROXY"),
                os.getenv("PROXY_GATEWAY"),
            ):
                if candidate and "@" in candidate:
                    proxy_url = candidate.strip()
                    break

        if not proxy_url:
            base_server = os.getenv("PROXY_SERVER", "").strip()
            user = os.getenv("PROXY_USER", "").strip()
            pwd = os.getenv("PROXY_PASS", "").strip()
            if base_server and "@" in base_server:
                proxy_url = base_server
            elif base_server and user and "://" in base_server:
                scheme, rest = base_server.split("://", 1)
                auth = f"{user}:{pwd}@" if pwd else f"{user}@"
                proxy_url = f"{scheme}://{auth}{rest}"
            elif os.getenv("PROXY_HOST") and user:
                host = os.getenv("PROXY_HOST")
                port = os.getenv("PROXY_PORT", "823")
                auth = f"{user}:{pwd}@" if pwd else f"{user}@"
                proxy_url = f"http://{auth}{host}:{port}"
            else:
                proxy_url = base_server

        res = validate_dataimpulse_proxy(proxy_url, country=country)
        level = "info" if res.get("connected") else "error"
        self.publish_event("proxy", level, "DataImpulse Probe", res.get("message", ""))
        return res
