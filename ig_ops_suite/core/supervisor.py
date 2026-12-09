#!/usr/bin/env python3
"""Automatic recovery supervisor for Standalone Instagram Suite.

Guarantees:
  - Crash detection and structured reason recording in logs/error.log.
  - Exponential backoff retry logic (2s, 4s, 8s).
  - Maximum retry threshold (default: 3 attempts).
  - Infinite crash loop prevention.
  - Clear alerting when repeated failures occur:
    'WARNING: Instagram service repeatedly failed. Check logs before attempting further restarts.'
"""

from __future__ import annotations

import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from typing import Callable, Optional

for _stream in (sys.stdout, sys.stderr):
    if _stream and hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

from core.config import APP_DIR, RUNTIME_DIR
from core.logger import get_logger
from core.state import state_mgr

logger = get_logger("supervisor")

MAX_RETRIES = 3
BASE_BACKOFF_SECONDS = 2
PID_FILE = RUNTIME_DIR / "instagram.pid"
SUPERVISOR_PID_FILE = RUNTIME_DIR / "supervisor.pid"


def get_python_executable() -> str:
    """Finds the virtualenv python if present, falling back to sys.executable."""
    if sys.platform.startswith("win"):
        venv_py = APP_DIR / ".venv" / "Scripts" / "python.exe"
    else:
        venv_py = APP_DIR / ".venv" / "bin" / "python"
    if venv_py.is_file():
        return str(venv_py)
    return sys.executable


class ProcessSupervisor:
    """Supervises the Instagram backend server with exponential backoff recovery."""

    def __init__(self, target_cmd: Optional[list] = None):
        self.target_cmd = target_cmd or [
            get_python_executable(),
            "-m",
            "server",
        ]
        self.max_retries = MAX_RETRIES
        self.current_proc: Optional[subprocess.Popen] = None
        self._terminated = False

    def _handle_signal(self, signum: int, frame) -> None:
        self._terminated = True
        logger.info("Supervisor received signal %d; shutting down backend child process...", signum)
        if self.current_proc and self.current_proc.poll() is None:
            try:
                self.current_proc.terminate()
                self.current_proc.wait(timeout=2)
            except Exception:
                try:
                    self.current_proc.kill()
                except Exception:
                    pass
        for pfile in [PID_FILE, SUPERVISOR_PID_FILE]:
            if pfile.exists():
                try:
                    pfile.unlink()
                except Exception:
                    pass
        state_mgr.record_stop()
        sys.exit(0)

    def run(self) -> None:
        """Main supervision loop."""
        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)

        # Prevent duplicate supervisor instances
        if SUPERVISOR_PID_FILE.is_file():
            try:
                existing_pid = int(SUPERVISOR_PID_FILE.read_text().strip())
                if existing_pid != os.getpid():
                    try:
                        os.kill(existing_pid, 0)
                        logger.warning("Supervisor PID %d is already active. Exiting duplicate.", existing_pid)
                        return
                    except OSError:
                        pass
            except Exception:
                pass

        try:
            signal.signal(signal.SIGTERM, self._handle_signal)
            signal.signal(signal.SIGINT, self._handle_signal)
        except Exception:
            pass
        # Record supervisor PID
        try:
            with open(SUPERVISOR_PID_FILE, "w", encoding="utf-8") as f:
                f.write(str(os.getpid()))
        except Exception:
            pass

        logger.info("Supervisor initialized for command: %s", " ".join(self.target_cmd))
        retry_count = 0

        while True:
            # Check consecutive crashes from state
            state = state_mgr.get_all()
            consecutive = state.get("recovery", {}).get("consecutive_crashes", 0)

            if consecutive >= self.max_retries:
                alert_msg = (
                    f"WARNING: Instagram service repeatedly failed ({consecutive}/{self.max_retries} attempts). "
                    "Halting automatic restarts to prevent crash loop. Check logs/error.log before attempting further restarts."
                )
                logger.critical(alert_msg)
                print(f"\n[CRITICAL] {alert_msg}\n", file=sys.stderr)
                break

            logger.info("Spawning Instagram backend server process...")
            start_time = time.time()

            try:
                # Launch target process
                child_env = os.environ.copy()
                child_env["PYTHONUTF8"] = "1"
                child_env["PYTHONIOENCODING"] = "utf-8"
                child_env["PYTHONUNBUFFERED"] = "1"
                proc = subprocess.Popen(
                    self.target_cmd,
                    cwd=str(APP_DIR),
                    env=child_env,
                )
                self.current_proc = proc

                # Save backend server PID
                with open(PID_FILE, "w", encoding="utf-8") as f:
                    f.write(str(proc.pid))

                state_mgr.record_start(proc.pid)
                logger.info("Instagram backend process running with PID: %d", proc.pid)

                # Wait for process termination
                exit_code = proc.wait()
                uptime = time.time() - start_time

                if self._terminated:
                    break

                # Clean exit (SIGTERM / SIGINT)
                if exit_code in (0, -15, -2, 130, 143):
                    logger.info("Instagram backend terminated normally with exit code %d (uptime: %.1fs).", exit_code, uptime)
                    state_mgr.record_stop()
                    break

                # Process crashed or aborted
                reason = f"Process crashed with exit code {exit_code} after {round(uptime, 1)}s"
                logger.warning("Application crashed: %s", reason)
                crashes = state_mgr.record_crash(reason)

                if crashes >= self.max_retries:
                    alert_msg = (
                        f"WARNING: Instagram service repeatedly failed ({crashes}/{self.max_retries} attempts). "
                        "Check logs/error.log before attempting further restarts."
                    )
                    logger.critical(alert_msg)
                    print(f"\n[CRITICAL] {alert_msg}\n", file=sys.stderr)
                    break

                # Calculate exponential backoff
                backoff = BASE_BACKOFF_SECONDS ** crashes
                logger.info(
                    "Automatic Recovery: Application crashed. Restart attempt %d/%d in %ds...",
                    crashes,
                    self.max_retries,
                    backoff,
                )
                time.sleep(backoff)

            except Exception as e:
                logger.error("Supervisor encountered unexpected error spawning process: %s", e)
                state_mgr.record_crash(str(e))
                time.sleep(BASE_BACKOFF_SECONDS)

        # Cleanup PID files upon supervisor exit
        for pfile in [PID_FILE, SUPERVISOR_PID_FILE]:
            if pfile.exists():
                try:
                    pfile.unlink()
                except Exception:
                    pass


def start_supervised_daemon() -> None:
    """Entry point for standalone supervisor process."""
    supervisor = ProcessSupervisor()
    supervisor.run()


if __name__ == "__main__":
    start_supervised_daemon()
