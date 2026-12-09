@echo off
:: Windows 1-Click Double-Clickable Launcher
cd /d "%~dp0"
title TikTok Verification Runner (DataImpulse Residential Proxy)

echo ======================================================================
echo   TIKTOK VERIFICATION RUNNER (DATAIMPULSE RESIDENTIAL PROXY)
echo   1-Click Runner for Windows
echo ======================================================================
echo.

where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] Python was not found in your PATH.
    echo Please install Python 3.10+ from python.org and check "Add Python to PATH".
    pause
    exit /b 1
)

if not exist ".venv" (
    echo [*] Creating isolated virtual environment...
    python -m venv .venv
)

call .venv\Scripts\activate.bat

python -c "import playwright" >nul 2>nul
if %errorlevel% neq 0 (
    echo [*] Installing dependencies (Playwright)...
    pip install -r requirements.txt --quiet
    python -m playwright install chromium
)

python app.py
if %errorlevel% neq 0 (
    echo.
    echo [!] Process paused.
)
pause
