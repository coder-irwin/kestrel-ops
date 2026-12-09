#!/usr/bin/env python3
"""Cross-platform persistent service manager for Standalone Instagram Suite.

Supports:
  - macOS: launchd User Agent (~/Library/LaunchAgents/com.kestrel.igsuite.plist)
  - Linux: systemd User Service (~/.config/systemd/user/instagram.service)
  - Windows: Windows Background Task / Daemon runner via pythonw / VBS
  - Cross-platform Fallback: Background Supervisor Daemon with runtime/instagram.pid tracking

Implements operations:
  START | STOP | RESTART | STATUS | LOGS
"""

from __future__ import annotations

import os
from pathlib import Path
import platform
import signal
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

from core.config import APP_DIR, LOGS_DIR, RUNTIME_DIR, config
from core.logger import get_logger, get_recent_logs
from core.state import state_mgr

logger = get_logger("service_manager")

PID_FILE = RUNTIME_DIR / "instagram.pid"
SUPERVISOR_PID_FILE = RUNTIME_DIR / "supervisor.pid"

SERVICE_NAME = "com.kestrel.igsuite"
MAC_PLIST_PATH = Path.home() / "Library" / "LaunchAgents" / f"{SERVICE_NAME}.plist"
LINUX_SERVICE_PATH = Path.home() / ".config" / "systemd" / "user" / "instagram.service"


def get_python_executable() -> str:
    """Finds the virtualenv python if present, falling back to sys.executable."""
    if sys.platform.startswith("win"):
        venv_py = APP_DIR / ".venv" / "Scripts" / "python.exe"
    else:
        venv_py = APP_DIR / ".venv" / "bin" / "python"
    if venv_py.is_file():
        return str(venv_py)
    return sys.executable


def is_pid_alive(pid: int) -> bool:
    """Checks if a process with given PID is actively running."""
    if pid <= 0:
        return False
    try:
        if sys.platform.startswith("win"):
            # Windows tasklist check without popping a console window
            out = subprocess.check_output(
                ["tasklist", "/FI", f"PID eq {pid}"],
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
            ).decode("utf-8", errors="replace")
            return str(pid) in out
        else:
            # Unix kill -0 check
            os.kill(pid, 0)
            return True
    except Exception:
        return False


def get_active_pid() -> Optional[int]:
    """Reads PID from file and verifies process vitality."""
    if PID_FILE.is_file():
        try:
            pid = int(PID_FILE.read_text().strip())
            if is_pid_alive(pid):
                return pid
        except Exception:
            pass
    return None


class ServiceManager:
    """Controls background lifecycle across operating systems."""

    def __init__(self):
        self.os_type = platform.system().lower()
        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _build_darwin_plist(py_bin: str) -> str:
        """Builds the macOS launchd plist with Interactive priority to prevent Background QoS throttling."""
        return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>{SERVICE_NAME}</string>
    <key>ProgramArguments</key>
    <array>
        <string>{py_bin}</string>
        <string>-m</string>
        <string>core.supervisor</string>
    </array>
    <key>WorkingDirectory</key>
    <string>{APP_DIR}</string>
    <key>ProcessType</key>
    <string>Interactive</string>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <dict>
        <key>SuccessfulExit</key>
        <false/>
    </dict>
    <key>StandardOutPath</key>
    <string>{LOGS_DIR}/launchd_stdout.log</string>
    <key>StandardErrorPath</key>
    <string>{LOGS_DIR}/launchd_stderr.log</string>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PYTHONUNBUFFERED</key>
        <string>1</string>
    </dict>
</dict>
</plist>
"""

    def install_system_service(self) -> Tuple[bool, str]:
        """Installs OS-level persistence service (launchd / systemd / Windows Task)."""
        py_bin = get_python_executable()

        if self.os_type == "darwin":
            # macOS launchd User Agent
            MAC_PLIST_PATH.parent.mkdir(parents=True, exist_ok=True)
            plist_content = self._build_darwin_plist(py_bin)
            try:
                MAC_PLIST_PATH.write_text(plist_content, encoding="utf-8")
                # Reload launchd configuration
                subprocess.run(["launchctl", "unload", str(MAC_PLIST_PATH)], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                subprocess.run(["launchctl", "load", str(MAC_PLIST_PATH)], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return True, f"macOS launchd service registered at {MAC_PLIST_PATH}"
            except Exception as e:
                return False, f"Failed writing launchd plist: {e}"

        elif self.os_type == "linux":
            # Linux systemd user service
            LINUX_SERVICE_PATH.parent.mkdir(parents=True, exist_ok=True)
            service_content = f"""[Unit]
Description=Kestrel Ops Instagram Standalone Application
After=network.target

[Service]
Type=simple
WorkingDirectory={APP_DIR}
ExecStart={py_bin} -m core.supervisor
Restart=on-failure
RestartSec=3
StandardOutput=append:{LOGS_DIR}/application.log
StandardError=append:{LOGS_DIR}/error.log

[Install]
WantedBy=default.target
"""
            try:
                LINUX_SERVICE_PATH.write_text(service_content, encoding="utf-8")
                subprocess.run(["systemctl", "--user", "daemon-reload"], check=False)
                subprocess.run(["systemctl", "--user", "enable", "instagram"], check=False)
                return True, f"Linux systemd user service registered at {LINUX_SERVICE_PATH}"
            except Exception as e:
                return False, f"Failed configuring systemd unit: {e}"

        elif self.os_type == "windows":
            # Windows startup script (supports spaces in user profile / OneDrive paths)
            win_startup_dir = Path(os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"))
            if win_startup_dir.is_dir():
                vbs_path = win_startup_dir / "KestrelIGSuite.vbs"
                app_dir_escaped = str(APP_DIR).replace('"', '""')
                py_bin_escaped = str(py_bin).replace('"', '""')
                vbs_content = (
                    'Set WshShell = CreateObject("WScript.Shell")\n'
                    f'WshShell.CurrentDirectory = "{app_dir_escaped}"\n'
                    f'WshShell.Run """{py_bin_escaped}"" -m core.supervisor", 0, False\n'
                )
                try:
                    vbs_path.write_text(vbs_content, encoding="utf-8")
                    return True, f"Windows persistent startup task installed at {vbs_path}"
                except Exception as e:
                    return False, f"Failed creating Windows startup runner: {e}"
            return True, "Windows background runner configured."

        return True, "Persistent process supervisor configured."

    def start(self) -> Tuple[bool, str]:
        """Starts the background application service."""
        # Reset crash counter for user-initiated start
        state_mgr.reset_crashes()

        active_pid = get_active_pid()
        if active_pid:
            return True, f"Instagram service is already running (PID: {active_pid}). Dashboard: http://{config.host}:{config.port}"

        # If macOS launchd is available, refresh outdated plist and reload it
        if self.os_type == "darwin" and MAC_PLIST_PATH.is_file():
            try:
                expected_plist = self._build_darwin_plist(get_python_executable())
                try:
                    current_plist = MAC_PLIST_PATH.read_text(encoding="utf-8", errors="ignore")
                except Exception:
                    current_plist = ""
                if "<key>ProcessType</key>" not in current_plist:
                    MAC_PLIST_PATH.write_text(expected_plist, encoding="utf-8")
                subprocess.run(["launchctl", "unload", str(MAC_PLIST_PATH)], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                time.sleep(0.5)
                subprocess.run(["launchctl", "load", str(MAC_PLIST_PATH)], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                for _ in range(40):
                    time.sleep(0.5)
                    active_pid = get_active_pid()
                    if active_pid:
                        return True, f"INSTAGRAM SYSTEM ONLINE (PID: {active_pid}) | Dashboard: http://{config.host}:{config.port}"
                return False, "Timed out waiting for macOS launchd to initialize Instagram service. Check logs/error.log."
            except Exception as e:
                logger.error("launchd start failed: %s", e)

        # If Linux systemd is available
        if self.os_type == "linux" and LINUX_SERVICE_PATH.is_file():
            try:
                subprocess.run(["systemctl", "--user", "start", "instagram"], check=False)
                for _ in range(12):
                    time.sleep(0.5)
                    active_pid = get_active_pid()
                    if active_pid:
                        return True, f"INSTAGRAM SYSTEM ONLINE (PID: {active_pid}) | Dashboard: http://{config.host}:{config.port}"
                return False, "Timed out waiting for systemd to initialize Instagram service. Check logs/error.log."
            except Exception as e:
                logger.error("systemd start failed: %s", e)

        # Universal background supervisor launch
        cmd = [get_python_executable(), "-m", "core.supervisor"]
        launch_env = os.environ.copy()
        launch_env["PYTHONUTF8"] = "1"
        launch_env["PYTHONIOENCODING"] = "utf-8"
        launch_env["PYTHONUNBUFFERED"] = "1"

        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        boot_log_path = LOGS_DIR / "supervisor_boot.log"
        boot_log_file = open(boot_log_path, "a", encoding="utf-8", errors="replace")

        kwargs: Dict[str, Any] = {
            "cwd": str(APP_DIR),
            "env": launch_env,
            "stdout": boot_log_file,
            "stderr": subprocess.STDOUT,
        }

        if sys.platform.startswith("win"):
            # Windows background process without console window (never combine DETACHED_PROCESS with CREATE_NO_WINDOW)
            CREATE_NEW_PROCESS_GROUP = 0x00000200
            CREATE_NO_WINDOW = 0x08000000
            kwargs["creationflags"] = CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
        else:
            kwargs["start_new_session"] = True

        try:
            proc = subprocess.Popen(cmd, **kwargs)
        finally:
            boot_log_file.close()

        # Wait up to 20 seconds for backend to start and write PID
        for _ in range(40):
            time.sleep(0.5)
            active_pid = get_active_pid()
            if active_pid:
                return True, f"INSTAGRAM SYSTEM ONLINE (PID: {active_pid}) | Dashboard: http://{config.host}:{config.port}"
            if proc.poll() is not None:
                return False, f"Instagram service exited early (code {proc.returncode}). Check {boot_log_path} and logs/error.log."

        return False, f"Timed out waiting for Instagram backend service to initialize. Check {boot_log_path} and logs/error.log."

    def stop(self) -> Tuple[bool, str]:
        """Stops the active application service and supervisor."""
        active_pid = get_active_pid()

        # Stop via OS service manager if installed
        if self.os_type == "darwin" and MAC_PLIST_PATH.is_file():
            try:
                subprocess.run(["launchctl", "unload", str(MAC_PLIST_PATH)], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                pass
        elif self.os_type == "linux" and LINUX_SERVICE_PATH.is_file():
            try:
                subprocess.run(["systemctl", "--user", "stop", "instagram"], check=False)
            except Exception:
                pass

        # Terminate any running core.supervisor processes
        if not sys.platform.startswith("win"):
            try:
                out = subprocess.check_output(["pgrep", "-f", "core.supervisor"], text=True)
                for p in out.strip().splitlines():
                    pid_num = int(p)
                    if pid_num != os.getpid():
                        try:
                            os.kill(pid_num, signal.SIGTERM)
                        except Exception:
                            pass
            except Exception:
                pass
        elif SUPERVISOR_PID_FILE.is_file():
            try:
                spid = int(SUPERVISOR_PID_FILE.read_text().strip())
                if is_pid_alive(spid):
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(spid)], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                SUPERVISOR_PID_FILE.unlink()
            except Exception:
                pass

        if active_pid:
            try:
                if sys.platform.startswith("win"):
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(active_pid)], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                else:
                    os.kill(active_pid, signal.SIGTERM)
                    time.sleep(0.5)
                    if is_pid_alive(active_pid):
                        os.kill(active_pid, signal.SIGKILL)
            except Exception:
                pass

        for pfile in [PID_FILE, SUPERVISOR_PID_FILE]:
            if pfile.exists():
                try:
                    pfile.unlink()
                except Exception:
                    pass

        # Ensure port is completely freed
        try:
            import socket
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                if s.connect_ex((config.host, config.port)) == 0 and not sys.platform.startswith("win"):
                    out = subprocess.check_output(["lsof", "-t", f"-i:{config.port}"], text=True)
                    for p in out.strip().splitlines():
                        try:
                            os.kill(int(p), signal.SIGTERM)
                        except Exception:
                            pass
        except Exception:
            pass

        state_mgr.record_stop()
        return True, "Instagram service stopped cleanly."

    def restart(self) -> Tuple[bool, str]:
        """Restarts the application service cleanly."""
        self.stop()
        time.sleep(1.5)
        return self.start()

    def status(self) -> Dict[str, Any]:
        """Queries full service and subsystem status."""
        active_pid = get_active_pid()
        state = state_mgr.get_all()
        safety = state.get("safety_gate", {})
        is_running = bool(active_pid)

        return {
            "is_running": is_running,
            "pid": active_pid,
            "dashboard_url": f"http://{config.host}:{config.port}",
            "health_url": f"http://{config.host}:{config.port}/health",
            "safety_gate": safety.get("label", "LOW RISK"),
            "safety_score": safety.get("score", 95),
            "uptime": state.get("service", {}).get("uptime", "0s"),
            "recent_errors": state.get("recent_errors_count", 0),
            "consecutive_crashes": state.get("recovery", {}).get("consecutive_crashes", 0),
            "os": platform.system(),
        }

    def logs(self, log_type: str = "application", lines: int = 40) -> List[str]:
        """Retrieves structured logs for inspection."""
        return get_recent_logs(log_type=log_type, max_lines=lines)

    def uninstall_system_service(self) -> Tuple[bool, str]:
        """Removes OS-level service registrations."""
        self.stop()
        removed = []
        if MAC_PLIST_PATH.is_file():
            try:
                subprocess.run(["launchctl", "unload", str(MAC_PLIST_PATH)], check=False)
                MAC_PLIST_PATH.unlink()
                removed.append("macOS launchd plist")
            except Exception:
                pass

        if LINUX_SERVICE_PATH.is_file():
            try:
                subprocess.run(["systemctl", "--user", "disable", "instagram"], check=False)
                LINUX_SERVICE_PATH.unlink()
                subprocess.run(["systemctl", "--user", "daemon-reload"], check=False)
                removed.append("Linux systemd unit")
            except Exception:
                pass

        if self.os_type == "windows":
            win_startup_vbs = Path(os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\KestrelIGSuite.vbs"))
            if win_startup_vbs.is_file():
                try:
                    win_startup_vbs.unlink()
                    removed.append("Windows startup script")
                except Exception:
                    pass

        return True, f"Uninstalled persistent services: {', '.join(removed) if removed else 'None'}"


# Global service manager singleton
service_mgr = ServiceManager()
