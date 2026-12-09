#!/usr/bin/env python3
"""Persistent state manager for Standalone Instagram Suite.

Saves and restores operational state to data/instagram_state.json.
Guarantees survival across application restarts, service restarts, and reboots.
Strictly zero storage of sensitive credentials, passwords, or OTPs.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import threading
from typing import Any, Dict, List, Optional

from core.config import DATA_DIR

STATE_FILE = DATA_DIR / "instagram_state.json"
_LOCK = threading.Lock()


class StateManager:
    """Thread-safe persistent state controller."""

    def __init__(self, state_path: Path = STATE_FILE):
        self.state_path = state_path
        self._state: Dict[str, Any] = self._load()

    def _default_state(self) -> Dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        return {
            "version": "2.0.0",
            "installed_at": now,
            "last_started_at": None,
            "total_starts": 0,
            "recent_errors_count": 0,
            "recovery": {
                "consecutive_crashes": 0,
                "last_crash_time": None,
                "last_crash_reason": None,
                "last_recovery_attempt": None,
            },
            "safety_gate": {
                "tier": "LOW_RISK",
                "label": "LOW RISK",
                "score": 95,
                "last_assessed_at": now,
                "next_reassessment_at": None,
                "observable_factors": [
                    "Manual operating mode active",
                    "No automation loops detected",
                    "Network connectivity normal",
                ],
            },
            "browser": {
                "is_running": False,
                "last_pid": None,
                "last_opened_at": None,
            },
            "service": {
                "pid": None,
                "status": "stopped",
                "last_health_check": None,
            },
        }

    def _load(self) -> Dict[str, Any]:
        """Loads state from disk, initializing with safe defaults if missing or corrupted."""
        if self.state_path.is_file():
            try:
                with open(self.state_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    defaults = self._default_state()
                    # Deep merge defaults for forward compatibility
                    for k, v in defaults.items():
                        if k not in data:
                            data[k] = v
                        elif isinstance(v, dict) and isinstance(data[k], dict):
                            for sub_k, sub_v in v.items():
                                data[k].setdefault(sub_k, sub_v)
                    return data
            except Exception:
                pass
        return self._default_state()

    def _save_unlocked(self) -> None:
        """Flushes in-memory state atomically to disk (caller holds _LOCK)."""
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_file = self.state_path.with_suffix(".tmp")
        try:
            with open(tmp_file, "w", encoding="utf-8") as f:
                json.dump(self._state, f, indent=2)
            tmp_file.replace(self.state_path)
        except Exception:
            if tmp_file.exists():
                try:
                    tmp_file.unlink()
                except Exception:
                    pass

    def save(self) -> None:
        """Flushes in-memory state atomically to disk."""
        with _LOCK:
            self._save_unlocked()

    def _mutate(self, updater) -> Any:
        """Reloads latest disk state under lock, applies updater(state), and persists."""
        with _LOCK:
            self._state = self._load()
            ret = updater(self._state)
            self._save_unlocked()
            return ret

    def get_all(self) -> Dict[str, Any]:
        """Returns deep copy of latest disk state."""
        with _LOCK:
            self._state = self._load()
            return json.loads(json.dumps(self._state))

    def reset_crashes(self) -> None:
        """Resets consecutive crashes counter."""
        self._mutate(lambda s: s["recovery"].__setitem__("consecutive_crashes", 0))

    def reset_error_telemetry(self) -> None:
        """Clears historical error count and consecutive crashes."""
        def _upd(s):
            s["recent_errors_count"] = 0
            s["recovery"]["consecutive_crashes"] = 0
        self._mutate(_upd)

    def record_start(self, pid: int) -> None:
        """Records an application service start."""
        def _upd(s):
            s["last_started_at"] = datetime.now(timezone.utc).isoformat()
            s["total_starts"] = s.get("total_starts", 0) + 1
            s["service"]["pid"] = pid
            s["service"]["status"] = "running"
            s["recovery"]["consecutive_crashes"] = 0
        self._mutate(_upd)

    def record_stop(self) -> None:
        """Records graceful service shutdown."""
        def _upd(s):
            s["service"]["pid"] = None
            s["service"]["status"] = "stopped"
        self._mutate(_upd)

    def record_crash(self, reason: str) -> int:
        """Records unexpected termination and increments crash counter. Returns consecutive crashes."""
        def _upd(s):
            s["recovery"]["consecutive_crashes"] = s["recovery"].get("consecutive_crashes", 0) + 1
            s["recovery"]["last_crash_time"] = datetime.now(timezone.utc).isoformat()
            s["recovery"]["last_crash_reason"] = reason
            s["recent_errors_count"] = s.get("recent_errors_count", 0) + 1
            return s["recovery"]["consecutive_crashes"]
        return self._mutate(_upd)

    def record_browser_launch(self, pid: Optional[int] = None) -> None:
        def _upd(s):
            s["browser"]["is_running"] = True
            s["browser"]["last_pid"] = pid
            s["browser"]["last_opened_at"] = datetime.now(timezone.utc).isoformat()
        self._mutate(_upd)

    def record_browser_close(self) -> None:
        def _upd(s):
            s["browser"]["is_running"] = False
            s["browser"]["last_pid"] = None
        self._mutate(_upd)

    def update_safety_gate(
        self,
        tier: str,
        score: int,
        factors: List[str],
        next_reassessment_iso: Optional[str] = None,
    ) -> None:
        """Persists Safety Gate assessment results across reboots."""
        label_map = {
            "LOW_RISK": "LOW RISK",
            "CAUTION": "CAUTION",
            "STOP": "STOP",
        }
        def _upd(s):
            s["safety_gate"] = {
                "tier": tier,
                "label": label_map.get(tier, "LOW RISK"),
                "score": max(0, min(100, score)),
                "last_assessed_at": datetime.now(timezone.utc).isoformat(),
                "next_reassessment_at": next_reassessment_iso,
                "observable_factors": factors,
            }
        self._mutate(_upd)

    def record_health_check(self, is_healthy: bool, details: Optional[Dict[str, Any]] = None) -> None:
        def _upd(s):
            s["service"]["last_health_check"] = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "healthy": is_healthy,
                "details": details or {},
            }
        self._mutate(_upd)


# Global state singleton
state_mgr = StateManager()
