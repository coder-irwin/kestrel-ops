#!/usr/bin/env python3
"""YouTube Adapter bridging `yt_watch_engine` into the Unified Control Plane."""

from __future__ import annotations

import asyncio
import csv
from datetime import datetime
import json
import os
from pathlib import Path
import sys
import threading
from typing import Any, Callable, Dict, List, Optional
import urllib.request

from unified_suite.proxy_bridge import WORKSPACE_ROOT, redact_proxy_url

YT_DIR = WORKSPACE_ROOT / "yt_watch_engine"
YT_RESULTS_DIR = YT_DIR / "results"


class YouTubeAdapter:
    """Manages YouTube campaign state, history, and execution without module path collisions."""

    def __init__(self, emit_event: Callable[[str, str, str, str, Optional[Dict[str, Any]]], None]):
        self.emit_event = emit_event
        self.is_running = False
        self.stop_requested = threading.Event()
        self.worker_thread: Optional[threading.Thread] = None
        self.stats: Dict[str, Any] = {
            "status": "idle",
            "target_url": os.getenv("TARGET_URL", "https://youtu.be/DwRt5d-3AWc"),
            "target_views": int(os.getenv("TARGET_VIEWS", "10")),
            "completed_views": 0,
            "successful_views": 0,
            "failed_views": 0,
            "bandwidth_saved_mb": 0.0,
            "playback_rate": float(os.getenv("PLAYBACK_RATE", "2.0")),
            "start_time": None,
        }

    def _probe_standalone_daemon(self) -> Optional[Dict[str, Any]]:
        """Checks if standalone yt_watch_engine on :5055 is active."""
        try:
            with urllib.request.urlopen("http://127.0.0.1:5055/api/status", timeout=0.6) as resp:
                if resp.status == 200:
                    return json.loads(resp.read().decode("utf-8"))
        except Exception:
            return None
        return None

    def get_history_summary(self) -> Dict[str, Any]:
        summary_file = YT_RESULTS_DIR / "session_summary.json"
        if summary_file.is_file():
            try:
                return json.loads(summary_file.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {
            "total_attempts": 0,
            "successful_views": 0,
            "failed_attempts": 0,
            "success_rate_percent": 0.0,
            "average_watch_seconds": 0.0,
            "total_watch_seconds": 0.0,
            "estimated_bandwidth_saved_mb": 0.0,
        }

    def get_recent_sessions(self, limit: int = 20) -> List[Dict[str, str]]:
        csv_file = YT_RESULTS_DIR / "view_sessions_log.csv"
        if not csv_file.is_file():
            return []
        try:
            with open(csv_file, "r", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            sanitized = []
            for r in rows[-limit:]:
                sanitized.append({
                    "session_id": r.get("session_id", "-"),
                    "timestamp": r.get("timestamp", ""),
                    "target_url": r.get("target_url", ""),
                    "proxy": redact_proxy_url(r.get("proxy_server", "")),
                    "watch_seconds": r.get("watch_seconds", "0"),
                    "quality": r.get("video_quality", "unknown"),
                    "bandwidth_saved_mb": r.get("bandwidth_saved_mb", "0"),
                    "status": r.get("status", "UNKNOWN"),
                })
            return list(reversed(sanitized))
        except Exception:
            return []

    def get_status(self) -> Dict[str, Any]:
        standalone = self._probe_standalone_daemon()
        return {
            "platform": "youtube",
            "healthy": True,
            "is_running": self.is_running or bool(standalone and standalone.get("is_running")),
            "standalone_daemon": {
                "active": bool(standalone),
                "url": "http://127.0.0.1:5055" if standalone else None,
            },
            "stats": standalone.get("stats", self.stats) if (standalone and standalone.get("is_running")) else self.stats,
            "history_summary": self.get_history_summary(),
            "recent_sessions": self.get_recent_sessions(limit=12),
            "defaults": {
                "target_url": os.getenv("TARGET_URL", "https://youtu.be/DwRt5d-3AWc"),
                "target_views": int(os.getenv("TARGET_VIEWS", "10")),
                "concurrency": int(os.getenv("CONCURRENCY", "4")),
                "min_watch": int(os.getenv("MIN_WATCH_SECONDS", "120")),
                "max_watch": int(os.getenv("MAX_WATCH_SECONDS", "122")),
                "playback_rate": float(os.getenv("PLAYBACK_RATE", "2.0")),
                "force_144p": True,
            },
        }

    def start_campaign(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        if self.is_running:
            return {"success": False, "message": "A YouTube campaign is already running inside Unified Suite."}

        # Delegate to running standalone daemon on :5055 if active
        standalone = self._probe_standalone_daemon()
        if standalone is not None:
            try:
                req = urllib.request.Request(
                    "http://127.0.0.1:5055/api/campaign/start",
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=4.0) as resp:
                    res = json.loads(resp.read().decode("utf-8"))
                    self.emit_event("youtube", "info", "Campaign Delegated", "Forwarded start request to active YouTube engine (:5055).")
                    return res
            except Exception as exc:
                return {"success": False, "message": f"Failed to forward campaign to YouTube daemon: {exc}"}

        url = str(payload.get("url", "")).strip() or "https://youtu.be/DwRt5d-3AWc"
        try:
            target_views = max(1, int(payload.get("target_views", 4)))
            concurrency = max(1, min(20, int(payload.get("concurrency", 2))))
            min_watch = max(30, int(payload.get("min_watch", 60)))
            max_watch = max(min_watch, int(payload.get("max_watch", 65)))
            playback_rate = float(payload.get("playback_rate", 2.0))
        except (TypeError, ValueError):
            return {"success": False, "message": "Invalid numeric campaign parameters."}

        gateway = str(payload.get("gateway", "")).strip()
        headless = bool(payload.get("headless", False))
        force_144p = bool(payload.get("force_144p", True))

        self.stop_requested.clear()
        self.stats = {
            "status": "running",
            "target_url": url,
            "target_views": target_views,
            "completed_views": 0,
            "successful_views": 0,
            "failed_views": 0,
            "bandwidth_saved_mb": 0.0,
            "playback_rate": playback_rate,
            "start_time": datetime.now().strftime("%H:%M:%S"),
        }

        def _worker():
            self.is_running = True
            self.emit_event("youtube", "info", "YouTube Campaign Started", f"{target_views} views @ {playback_rate}x (144p={force_144p})")
            prev_sys_path = list(sys.path)
            try:
                if str(YT_DIR) not in sys.path:
                    sys.path.insert(0, str(YT_DIR))
                # Import YT modules in scoped path (after clearing conflicting cached generic names if any)
                from yt_watch_engine.config import BotConfig
                from yt_watch_engine.proxy_manager import ProxyManager
                from yt_watch_engine.session_tracker import SessionTracker
                from yt_watch_engine.view_worker import run_single_view

                cfg = BotConfig(
                    target_url=url,
                    target_views=target_views,
                    concurrency=concurrency,
                    min_watch_seconds=min_watch,
                    max_watch_seconds=max_watch,
                    headless=headless,
                    force_low_quality=force_144p,
                    rotating_gateway=gateway,
                    playback_rate=playback_rate,
                )
                proxy_mgr = ProxyManager(proxy_file=cfg.proxy_file, rotating_gateway=cfg.rotating_gateway)
                tracker = SessionTracker()

                async def _run_all():
                    sem = asyncio.Semaphore(concurrency)

                    async def _one(idx: int):
                        if self.stop_requested.is_set():
                            return
                        sid = f"YT-{idx:03d}"
                        prx = proxy_mgr.get_proxy(rotate=True)
                        watch_s = min_watch if min_watch == max_watch else int(min_watch + (idx % (max_watch - min_watch + 1)))
                        async with sem:
                            if self.stop_requested.is_set():
                                return
                            self.emit_event("youtube", "worker_start", "YT Worker Active", f"[{sid}] Watch {watch_s}s via {redact_proxy_url(prx.get('server', '') if prx else '')}")
                            ok = await run_single_view(
                                session_id=sid,
                                target_url=url,
                                proxy_config=prx,
                                watch_seconds=watch_s,
                                headless=headless,
                                tracker=tracker,
                                user_agent=cfg.user_agents[idx % len(cfg.user_agents)],
                                viewport=cfg.viewports[idx % len(cfg.viewports)],
                                force_144p=force_144p,
                                mute_audio=True,
                                playback_rate=playback_rate,
                            )
                            self.stats["completed_views"] += 1
                            if ok:
                                self.stats["successful_views"] += 1
                                self.stats["bandwidth_saved_mb"] += round((watch_s / 45.0) * 2.2, 2)
                                self.emit_event("youtube", "worker_success", "YT View Verified", f"[{sid}] Completed {watch_s}s")
                            else:
                                self.stats["failed_views"] += 1
                                self.emit_event("youtube", "worker_fail", "YT View Stopped", f"[{sid}] Interrupted or challenge encountered")

                    await asyncio.gather(*[_one(i + 1) for i in range(target_views)], return_exceptions=True)

                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                try:
                    loop.run_until_complete(_run_all())
                finally:
                    loop.close()
            except Exception as exc:
                self.emit_event("youtube", "error", "YT Campaign Error", str(exc))
            finally:
                sys.path[:] = prev_sys_path
                self.is_running = False
                self.stats["status"] = "stopped" if self.stop_requested.is_set() else "completed"
                self.emit_event("youtube", "complete", "YT Campaign Finished", f"{self.stats['successful_views']}/{target_views} succeeded")

        self.worker_thread = threading.Thread(target=_worker, daemon=True)
        self.worker_thread.start()
        return {"success": True, "message": "YouTube campaign launched."}

    def stop_campaign(self) -> Dict[str, Any]:
        standalone = self._probe_standalone_daemon()
        if standalone and standalone.get("is_running"):
            try:
                req = urllib.request.Request("http://127.0.0.1:5055/api/campaign/stop", data=b"{}", headers={"Content-Type": "application/json"}, method="POST")
                with urllib.request.urlopen(req, timeout=3.0) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except Exception as exc:
                return {"success": False, "message": str(exc)}

        if not self.is_running:
            return {"success": False, "message": "No YouTube campaign is currently active."}
        self.stop_requested.set()
        self.emit_event("youtube", "warning", "Stop Requested", "Stopping active YouTube workers cleanly.")
        return {"success": True, "message": "YouTube stop signal sent."}
