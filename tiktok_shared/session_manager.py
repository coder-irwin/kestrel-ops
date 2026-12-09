#!/usr/bin/env python3
"""Controlled Session & Context Lifecycle Manager (`tiktok_shared`)."""

from __future__ import annotations

from dataclasses import dataclass, field
import secrets
import threading
import time
from typing import Dict, Optional

try:
    from .config import shared_config
    from .structured_logger import structured_logger
    from .telemetry import telemetry
except ImportError:
    from config import shared_config
    from structured_logger import structured_logger
    from telemetry import telemetry


@dataclass
class BrowserSessionRecord:
    session_id: str
    browser_engine: str
    sticky_proxy_session: Optional[str] = None
    persistent_profile_dir: Optional[str] = None
    created_at: float = field(default_factory=time.time)
    ttl_sec: int = shared_config.session_ttl_sec
    expired: bool = False
    active: bool = True

    def is_expired(self) -> bool:
        if self.expired:
            return True
        if (time.time() - self.created_at) >= self.ttl_sec:
            self.expired = True
            return True
        return False


class SessionManager:
    """Tracks isolated or persistent session lifecycles and records session expirations."""

    def __init__(self, default_ttl_sec: Optional[int] = None):
        self.default_ttl_sec = default_ttl_sec if default_ttl_sec is not None else shared_config.session_ttl_sec
        self._lock = threading.Lock()
        self._sessions: Dict[str, BrowserSessionRecord] = {}

    def create_session(
        self,
        browser_engine: str,
        sticky_proxy_session: Optional[str] = None,
        persistent_profile_dir: Optional[str] = None,
        session_id: Optional[str] = None,
        ttl_sec: Optional[int] = None,
    ) -> BrowserSessionRecord:
        sid = session_id or secrets.token_hex(4)
        rec = BrowserSessionRecord(
            session_id=sid,
            browser_engine=browser_engine,
            sticky_proxy_session=sticky_proxy_session,
            persistent_profile_dir=persistent_profile_dir,
            ttl_sec=ttl_sec if ttl_sec is not None else self.default_ttl_sec,
        )
        with self._lock:
            self._sessions[sid] = rec
        structured_logger.emit(
            "session_created",
            message=f"Initialized session {sid}",
            session_id=sid,
            browser_engine=browser_engine,
            sticky_proxy_session=sticky_proxy_session,
            persistent=bool(persistent_profile_dir),
        )
        return rec

    def validate_session(self, session_id: str) -> bool:
        with self._lock:
            rec = self._sessions.get(session_id)
            if not rec or not rec.active:
                return False
            was_expired = rec.expired
            now_expired = rec.is_expired()
        if now_expired and not was_expired:
            telemetry.record_session_expiration()
            structured_logger.emit("session_expired", level="WARNING", message=f"Session {session_id} exceeded TTL", session_id=session_id)
            return False
        return not now_expired

    def close_session(self, session_id: str, reason: str = "clean_shutdown") -> None:
        with self._lock:
            rec = self._sessions.get(session_id)
            if rec:
                rec.active = False
        structured_logger.emit("session_closed", message=f"Closed session {session_id} ({reason})", session_id=session_id)

    def active_count(self) -> int:
        with self._lock:
            return sum(1 for r in self._sessions.values() if r.active and not r.is_expired())
