#!/usr/bin/env python3
"""Cross-platform installer and bootstrap engine for Standalone Instagram Suite.

Idempotent:
  - Preserves existing data/ and .env configuration.
  - Safely installs Python dependencies into dedicated .venv/.
  - Installs Playwright browser binaries (Chromium).
  - Configures OS-level persistence service (launchd on macOS, systemd on Linux, Windows runner).
  - Configures the 'instagram' CLI executable.
  - Runs self-validation diagnostic ('instagram doctor').
"""

from __future__ import annotations

import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time

for _stream in (sys.stdout, sys.stderr):
    if _stream and hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

from core.config import APP_DIR, CONFIG_DIR, DATA_DIR, LOGS_DIR, RUNTIME_DIR
from core.logger import log_installation
from service_manager import service_mgr


def print_step(step_num: int, total: int, title: str) -> None:
    print(f"\n[{step_num}/{total}] {title}...")
    log_installation(f"Step {step_num}/{total}: {title}")


def run_cmd(cmd: list, check: bool = True, desc: str = "") -> subprocess.CompletedProcess:
    log_installation(f"Executing: {' '.join(cmd)} ({desc})")
    return subprocess.run(cmd, check=check, capture_output=True, text=True)


def main() -> int:
    total_steps = 10
    print("=" * 70)
    print("  KESTREL INSTAGRAM SUITE - CROSS-PLATFORM INSTALLER")
    print("  Target: Reproducible, Independent, Persistent System")
    print("=" * 70)

    # 1. OS & Architecture Detection
    print_step(1, total_steps, "Detecting Operating System and Architecture")
    os_name = platform.system()
    arch = platform.machine()
    print(f"    -> OS:           {os_name} {platform.release()}")
    print(f"    -> Architecture: {arch}")
    print(f"    -> Python Host:  {sys.executable} ({platform.python_version()})")

    # 2. Runtime Version Verification
    print_step(2, total_steps, "Verifying Runtime Requirements")
    if sys.version_info < (3, 9):
        err = f"Python {platform.python_version()} is not supported. Please install Python 3.9 or higher."
        print(f"    [ERROR] {err}", file=sys.stderr)
        log_installation(err, level="ERROR")
        return 1
    print(f"    [OK] Python version {platform.python_version()} meets requirements (3.9+).")

    # 3. Directory Creation
    print_step(3, total_steps, "Creating Required Persistent Directories")
    for d_name, d_path in [("data", DATA_DIR), ("logs", LOGS_DIR), ("runtime", RUNTIME_DIR), ("config", CONFIG_DIR)]:
        d_path.mkdir(parents=True, exist_ok=True)
        print(f"    [OK] Verified {d_name}/ directory at {d_path}")

    # 4. Environment Configuration
    print_step(4, total_steps, "Verifying Configuration (.env)")
    env_file = APP_DIR / ".env"
    env_example = APP_DIR / ".env.example"

    if env_file.is_file():
        print(f"    [OK] Existing configuration detected: {env_file} (Preserved)")
        log_installation("Existing .env preserved (idempotent)")
    else:
        if env_example.is_file():
            shutil.copy(env_example, env_file)
            print(f"    [OK] Created fresh .env from template: {env_file}")
            log_installation("Created .env from .env.example")
        else:
            # Generate safe default template
            default_env_content = """# Kestrel Instagram Suite - Configuration
INSTAGRAM_HOST=127.0.0.1
INSTAGRAM_PORT=5050
INSTAGRAM_LOG_LEVEL=INFO
INSTAGRAM_PROXY_REQUIRED=false
INSTAGRAM_PROXY=
INSTAGRAM_BROWSER_PROFILE=data/browser_profile
"""
            env_file.write_text(default_env_content, encoding="utf-8")
            print(f"    [OK] Generated default .env at {env_file}")

    # 5. Virtual Environment Bootstrap
    print_step(5, total_steps, "Bootstrapping Isolated Python Virtual Environment")
    venv_dir = APP_DIR / ".venv"
    if sys.platform.startswith("win"):
        venv_py = venv_dir / "Scripts" / "python.exe"
        venv_pip = venv_dir / "Scripts" / "pip.exe"
    else:
        venv_py = venv_dir / "bin" / "python"
        venv_pip = venv_dir / "bin" / "pip"

    if not venv_py.is_file():
        print(f"    [*] Creating virtual environment in {venv_dir}...")
        try:
            import venv
            venv.create(venv_dir, with_pip=True)
            print("    [OK] Virtual environment created successfully.")
            log_installation("Created isolated .venv/")
        except Exception as e:
            print(f"    [!] Error creating venv: {e}. Using current runtime.", file=sys.stderr)
            venv_py = Path(sys.executable)
            venv_pip = None
    else:
        print("    [OK] Existing isolated virtual environment detected (Preserved).")

    # 6. Install Dependencies
    print_step(6, total_steps, "Installing Required Python Dependencies")
    pip_cmd = [str(venv_py), "-m", "pip", "install", "-q", "--upgrade", "pip", "setuptools", "wheel"]
    subprocess.run(pip_cmd, check=False)

    req_file = APP_DIR / "requirements.txt"
    if req_file.is_file():
        print("    [*] Installing packages from requirements.txt (this may take 1-2 minutes on first run)...")
        inst_cmd = [str(venv_py), "-m", "pip", "install", "-r", str(req_file)]
        res = subprocess.run(inst_cmd, check=False)
        if res.returncode == 0:
            print("    [OK] All Python dependencies installed successfully.")
            log_installation("Python dependencies installed successfully.")
        else:
            print(f"    [!] Warning: pip exited with code {res.returncode}")
            log_installation(f"Dependency install warning: exit code {res.returncode}", level="WARNING")

    # 7. Scan Installed Browsers & Install Required Browser Dependencies
    print_step(7, total_steps, "Scanning Browsers & Installing Browser Dependencies")
    try:
        from core.browser_manager import BROWSER_CATALOG, find_system_executable
        detected_browsers = []
        for bid, meta in BROWSER_CATALOG.items():
            if bid == "chromium":
                continue
            if find_system_executable(bid):
                detected_browsers.append((bid, meta["name"]))

        if detected_browsers:
            print("    [OK] Detected system browsers: " + ", ".join(name for _, name in detected_browsers))
        else:
            print("    [*] No external Chrome/Edge/Brave/Firefox detected; setting up bundled Chromium.")

        engines_needed = ["chromium"]
        if any(bid == "firefox" for bid, _ in detected_browsers):
            engines_needed.append("firefox")

        for eng in engines_needed:
            pw_install_cmd = [str(venv_py), "-m", "playwright", "install"]
            if sys.platform.startswith("linux"):
                pw_install_cmd.append("--with-deps")
            pw_install_cmd.append(eng)
            print(f"    [*] Installing Playwright {eng} & runtime dependencies (if missing)...")
            res = subprocess.run(pw_install_cmd, check=False)
            if res.returncode == 0:
                print(f"    [OK] Playwright {eng} dependencies ready.")
                log_installation(f"Playwright {eng} browser ready.")
            else:
                print(f"    [!] Notice: Playwright {eng} check returned non-zero; system browser fallback remains active.")
    except Exception as e:
        print(f"    [!] Browser binary setup notice: {e}")

    # 8. Service Persistence Registration
    print_step(8, total_steps, "Configuring Persistent OS Background Service")
    svc_ok, svc_msg = service_mgr.install_system_service()
    if svc_ok:
        print(f"    [OK] {svc_msg}")
        log_installation(svc_msg)
    else:
        print(f"    [!] {svc_msg}")
        log_installation(svc_msg, level="WARNING")

    # 9. Create OS-Aware Launcher Scripts
    print_step(9, total_steps, "Configuring Unified CLI Wrappers")
    # Unix executable wrapper: ./instagram and ./start-instagram
    cli_wrapper = APP_DIR / "instagram"
    cli_content = f"""#!/usr/bin/env bash
SCRIPT_DIR="$(cd "$(dirname "${{BASH_SOURCE[0]}}")" && pwd)"
if [ -x "$SCRIPT_DIR/.venv/bin/python" ]; then
    PYTHON_EXEC="$SCRIPT_DIR/.venv/bin/python"
else
    PYTHON_EXEC="$(command -v python3 || command -v python)"
fi
exec "$PYTHON_EXEC" "$SCRIPT_DIR/cli.py" "$@"
"""
    cli_wrapper.write_text(cli_content, encoding="utf-8")
    try:
        os.chmod(cli_wrapper, 0o755)
    except Exception:
        pass

    # Start script wrapper: ./start-instagram
    start_wrapper = APP_DIR / "start-instagram"
    start_content = f"""#!/usr/bin/env bash
SCRIPT_DIR="$(cd "$(dirname "${{BASH_SOURCE[0]}}")" && pwd)"
exec "$SCRIPT_DIR/instagram" start "$@"
"""
    start_wrapper.write_text(start_content, encoding="utf-8")
    try:
        os.chmod(start_wrapper, 0o755)
    except Exception:
        pass

    # Windows batch wrappers: preserve upgraded launchers if already present
    win_cli = APP_DIR / "instagram.bat"
    if not win_cli.is_file():
        win_cli_content = """@echo off
chcp 65001 >nul 2>&1
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set "SCRIPT_DIR=%~dp0"
if exist "%SCRIPT_DIR%.venv\\Scripts\\python.exe" (
    set "PY_CMD=%SCRIPT_DIR%.venv\\Scripts\\python.exe"
) else (
    set "PY_CMD=python"
)
"%PY_CMD%" "%SCRIPT_DIR%cli.py" %*
"""
        win_cli.write_text(win_cli_content, encoding="utf-8")

    win_start = APP_DIR / "start-instagram.bat"
    if not win_start.is_file():
        win_start_content = """@echo off
chcp 65001 >nul 2>&1
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
call "%~dp0instagram.bat" start %*
"""
        win_start.write_text(win_start_content, encoding="utf-8")

    print(f"    [OK] Installed local command executable: {cli_wrapper}")
    print(f"    [OK] Installed one-command startup runner: {start_wrapper}")
    log_installation("CLI and startup wrappers generated.")

    # 10. Run Health Check & Self-Validation (Doctor)
    print_step(10, total_steps, "Running System Self-Validation (instagram doctor)")
    doc_res = subprocess.run([str(venv_py), str(APP_DIR / "cli.py"), "doctor"], check=False)

    print("\n" + "=" * 70)
    print("  INSTALLATION COMPLETE")
    print("=" * 70)
    print("  You can now control the Instagram Suite using the simple commands:")
    print("    ./start-instagram         -> One-command start")
    print("    ./instagram status        -> View status & Safety Gate tier")
    print("    ./instagram stop          -> Stop the background service")
    print("    ./instagram restart       -> Restart the service cleanly")
    print("    ./instagram doctor        -> Run full diagnostic checks")
    print("    ./instagram logs          -> View live sanitized application logs")
    print("=" * 70 + "\n")
    log_installation("Installation procedure completed successfully.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
