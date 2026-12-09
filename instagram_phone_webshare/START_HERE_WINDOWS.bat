@echo off
chcp 65001 >nul
title Instagram Phone Verification Runner (DataImpulse Proxy)
cd /d "%~dp0"

echo ======================================================================
echo   INSTAGRAM PHONE VERIFICATION RUNNER (DATAIMPULSE PROXY)
echo   1-Click Setup for Windows
echo ======================================================================
echo.

set PY_CMD=
where py >nul 2>nul
if %errorlevel% equ 0 (
    set PY_CMD=py -3
    goto :found
)
where python >nul 2>nul
if %errorlevel% equ 0 (
    set PY_CMD=python
    goto :found
)
where python3 >nul 2>nul
if %errorlevel% equ 0 (
    set PY_CMD=python3
    goto :found
)

echo [ERROR] Python 3 was not detected on your system.
pause
exit /b 1

:found
if not exist ".venv\Scripts\python.exe" (
    echo [*] Creating virtual environment...
    %PY_CMD% -m venv .venv
)

call .venv\Scripts\activate.bat

python -c "import playwright" >nul 2>nul
if %errorlevel% neq 0 (
    echo [*] Installing dependencies...
    python -m pip install -r requirements.txt --quiet
    python -m playwright install chromium
)

python app.py

if %errorlevel% neq 0 (
    pause
)
