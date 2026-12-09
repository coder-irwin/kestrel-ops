@echo off
chcp 65001 >nul
title TikTok Manual Controller - 1-Click Windows Setup (DataImpulse Only)
cd /d "%~dp0"

echo ======================================================================
echo   TIKTOK MANUAL CONTROLLER ^& DIAGNOSTIC UI (DATAIMPULSE ONLY)
echo   1-Click Setup for Windows (10/11)
echo ======================================================================
echo.

:: 1. Detect Python 3
set PY_CMD=
where py >nul 2>nul
if %errorlevel% equ 0 (
    set PY_CMD=py -3
    goto :python_found
)
where python >nul 2>nul
if %errorlevel% equ 0 (
    set PY_CMD=python
    goto :python_found
)
where python3 >nul 2>nul
if %errorlevel% equ 0 (
    set PY_CMD=python3
    goto :python_found
)

echo [ERROR] Python 3 was not detected on your system.
echo Please install Python 3.10+ from https://www.python.org/downloads/
echo (Important: Check "Add Python to PATH" during installation)
echo.
pause
exit /b 1

:python_found
echo [*] Detected Python environment: %PY_CMD%

:: 2. Create isolated virtual environment if missing
if not exist ".venv\Scripts\python.exe" (
    echo [*] Creating isolated virtual environment in .venv...
    %PY_CMD% -m venv .venv
    if %errorlevel% neq 0 (
        echo [ERROR] Failed to create virtual environment.
        pause
        exit /b 1
    )
)

:: 3. Activate Virtualenv
call .venv\Scripts\activate.bat

:: 4. Verify / Install Dependencies
python -c "import playwright" >nul 2>nul
if %errorlevel% neq 0 (
    echo [*] Installing required components (Playwright)...
    python -m pip install --upgrade pip --quiet --no-warn-script-location
    python -m pip install -r requirements.txt --quiet --no-warn-script-location
)

:: 5. Verify / Install Chromium binary
python -c "import os, sys; from playwright.sync_api import sync_playwright; p=sync_playwright().start(); ex=p.chromium.executable_path; p.stop(); sys.exit(0 if os.path.exists(ex) else 1)" >nul 2>nul
if %errorlevel% neq 0 (
    echo [*] Installing Chromium browser binary for Playwright (~130MB)...
    python -m playwright install chromium
)

echo.
echo [*] Launching TikTok Manual Controller & Diagnostic UI...
python app.py

if %errorlevel% neq 0 (
    echo.
    echo [!] Application stopped with an exit code.
    pause
)
