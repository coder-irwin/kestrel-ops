@echo off
setlocal enabledelayedexpansion

cd /d "%~dp0\.."
echo ======================================================================
echo   Kestrel Ops - Windows Setup and Launch
echo ======================================================================

set "SYS_PY="
where py >nul 2>&1
if %errorlevel%==0 (
    py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
    if !errorlevel!==0 set "SYS_PY=py -3"
)
if not defined SYS_PY (
    where python >nul 2>&1
    if %errorlevel%==0 (
        python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
        if !errorlevel!==0 set "SYS_PY=python"
    )
)

if not exist ".venv\Scripts\python.exe" (
    if not defined SYS_PY (
        echo [ERROR] Python 3.10 or newer is required. Install from https://www.python.org/downloads/ and check "Add Python to PATH".
        pause
        exit /b 1
    )
    echo [1/4] Creating virtual environment at .venv ...
    %SYS_PY% -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
        pause
        exit /b 1
    )
) else (
    echo [1/4] Using existing virtual environment ^(.venv^).
)

set "VENV_PY=.venv\Scripts\python.exe"

"%VENV_PY%" -c "import flask, playwright, pandas, openpyxl, requests, dotenv" >nul 2>&1
if errorlevel 1 (
    echo [2/4] Installing Python dependencies from requirements.txt ...
    "%VENV_PY%" -m pip install --upgrade pip --quiet
    "%VENV_PY%" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] Failed to install dependencies.
        pause
        exit /b 1
    )
) else (
    echo [2/4] Python dependencies already installed.
)

"%VENV_PY%" -c "from pathlib import Path; from playwright.sync_api import sync_playwright; pw = sync_playwright().start(); exe = Path(pw.chromium.executable_path); pw.stop(); raise SystemExit(0 if exe.exists() else 1)" >nul 2>&1
if errorlevel 1 (
    echo [3/4] Installing Playwright Chromium browser runtime ...
    "%VENV_PY%" -m playwright install chromium
    if errorlevel 1 (
        echo [ERROR] Failed to install Playwright Chromium.
        pause
        exit /b 1
    )
) else (
    echo [3/4] Playwright Chromium runtime already installed.
)

if not exist ".env" (
    if exist ".env.example" (
        copy /Y ".env.example" ".env" >nul
        echo [4/4] Created .env from .env.example.
        echo       IMPORTANT: Edit .env and set PROXY_USER / PROXY_PASS for DataImpulse before running live probes.
    )
) else (
    echo [4/4] Configuration file ^(.env^) detected.
)

if not defined UNIFIED_PORT set "UNIFIED_PORT=5080"
if not defined UNIFIED_HOST set "UNIFIED_HOST=127.0.0.1"
echo Starting Kestrel Ops Control Plane on http://%UNIFIED_HOST%:%UNIFIED_PORT% ...

if not "%KESTREL_NO_BROWSER%"=="1" (
    start "" cmd /c "timeout /t 2 >nul && start http://%UNIFIED_HOST%:%UNIFIED_PORT%"
)

"%VENV_PY%" "unified_suite\app.py"
pause
