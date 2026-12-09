#!/usr/bin/env python3
"""Structured and rotating logging system for Standalone Instagram Suite.

Logs are segregated into:
  - logs/application.log
  - logs/error.log
  - logs/safety.log
  - logs/installation.log

Guarantees log rotation and automatic sanitization of passwords, OTPs, and authentication headers.
"""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import sys
from typing import List

from core.config import LOGS_DIR

MAX_LOG_BYTES = 5 * 1024 * 1024  # 5 MB per file
BACKUP_COUNT = 3

# Regex patterns for sensitive data sanitization
SENSITIVE_PATTERNS = [
    (re.compile(r'(password[\'"\s:=]+)[\'"]?[^\'",\s]+[\'"]?', re.IGNORECASE), r'\1[REDACTED]'),
    (re.compile(r'(pass[\'"\s:=]+)[\'"]?[^\'",\s]+[\'"]?', re.IGNORECASE), r'\1[REDACTED]'),
    (re.compile(r'(token[\'"\s:=]+)[\'"]?[^\'",\s]+[\'"]?', re.IGNORECASE), r'\1[REDACTED]'),
    (re.compile(r'(otp[\'"\s:=]+)[\'"]?\d{4,8}[\'"]?', re.IGNORECASE), r'\1[REDACTED]'),
    (re.compile(r'(authorization[\'"\s:=]+Bearer\s+)[^\'",\s]+', re.IGNORECASE), r'\1[REDACTED]'),
    (re.compile(r'(sessionid[\'"\s:=]+)[\'"]?[^\'",\s]+[\'"]?', re.IGNORECASE), r'\1[REDACTED]'),
]


class SanitizingFormatter(logging.Formatter):
    """Custom logging formatter that strips sensitive credentials, tokens, and OTPs."""

    def format(self, record: logging.LogRecord) -> str:
        msg = super().format(record)
        for pattern, repl in SENSITIVE_PATTERNS:
            msg = pattern.sub(repl, msg)
        return msg


def setup_loggers() -> None:
    """Configures centralized handlers for the entire application."""
    LOGS_DIR.mkdir(parents=True, exist_ok=True)

    fmt = SanitizingFormatter(
        fmt="%(asctime)s | %(levelname)-7s | [%(name)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # 1. Application log (INFO+)
    app_handler = RotatingFileHandler(
        str(LOGS_DIR / "application.log"),
        maxBytes=MAX_LOG_BYTES,
        backupCount=BACKUP_COUNT,
        encoding="utf-8",
    )
    app_handler.setLevel(logging.INFO)
    app_handler.setFormatter(fmt)

    # 2. Error log (WARNING+)
    err_handler = RotatingFileHandler(
        str(LOGS_DIR / "error.log"),
        maxBytes=MAX_LOG_BYTES,
        backupCount=BACKUP_COUNT,
        encoding="utf-8",
    )
    err_handler.setLevel(logging.WARNING)
    err_handler.setFormatter(fmt)

    # 3. Console output
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(fmt)

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)

    # Avoid duplicate handlers on reload
    if not root_logger.handlers:
        root_logger.addHandler(app_handler)
        root_logger.addHandler(err_handler)
        root_logger.addHandler(console_handler)

    # 4. Dedicated Safety log
    safety_logger = logging.getLogger("safety")
    safety_handler = RotatingFileHandler(
        str(LOGS_DIR / "safety.log"),
        maxBytes=MAX_LOG_BYTES,
        backupCount=BACKUP_COUNT,
        encoding="utf-8",
    )
    safety_handler.setLevel(logging.INFO)
    safety_handler.setFormatter(fmt)
    if not safety_logger.handlers:
        safety_logger.addHandler(safety_handler)
        safety_logger.propagate = True


def get_logger(component: str = "instagram") -> logging.Logger:
    """Returns a named logger configured with safe formatting."""
    return logging.getLogger(component)


def log_installation(message: str, level: str = "INFO") -> None:
    """Records diagnostic and bootstrap steps to logs/installation.log."""
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    inst_log = LOGS_DIR / "installation.log"
    import time
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    clean_msg = message
    for pattern, repl in SENSITIVE_PATTERNS:
        clean_msg = pattern.sub(repl, clean_msg)
    try:
        with open(inst_log, "a", encoding="utf-8") as f:
            f.write(f"{ts} | {level.upper():-7s} | [installer] {clean_msg}\n")
    except Exception:
        pass


def get_recent_logs(log_type: str = "application", max_lines: int = 50) -> List[str]:
    """Reads sanitized lines from a designated log file."""
    log_map = {
        "application": LOGS_DIR / "application.log",
        "error": LOGS_DIR / "error.log",
        "safety": LOGS_DIR / "safety.log",
        "installation": LOGS_DIR / "installation.log",
    }
    target = log_map.get(log_type, LOGS_DIR / "application.log")
    if not target.is_file():
        return [f"[INFO] No entries in {target.name} yet."]

    try:
        with open(target, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
            return [line.rstrip() for line in lines[-max_lines:]]
    except Exception as e:
        return [f"[ERROR] Failed reading {target.name}: {e}"]


# Initialize logging upon import
setup_loggers()
