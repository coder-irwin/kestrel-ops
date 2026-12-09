@echo off
chcp 65001 >nul 2>&1
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set PYTHONUNBUFFERED=1
setlocal enabledelayedexpansion

set "SCRIPT_DIR=%~dp0"
cd /d "%SCRIPT_DIR%"
title Kestrel Instagram Suite - Launcher

echo =================================================================
echo   STARTING INSTAGRAM SUITE (WINDOWS)
echo =================================================================
echo.

if not exist "%SCRIPT_DIR%.venv\Scripts\python.exe" (
    echo [*] First-time setup needed. Running installer automatically...
    echo.
    call "%SCRIPT_DIR%install-instagram.bat" --no-pause
    if !errorlevel! neq 0 (
        echo.
        echo [X] Installation did not complete. Please check the message above.
        pause
        exit /b 1
    )
    echo.
)

call "%SCRIPT_DIR%instagram.bat" start %*
if !errorlevel! equ 0 (
    echo.
    echo Opening dashboard in your default browser: http://127.0.0.1:5050
    start "" "http://127.0.0.1:5050"
    echo.
    echo [OK] Instagram Suite is now running in the background.
    echo      You can close this window at any time.
    echo.
    timeout /t 4 >nul 2>nul
    exit /b 0
) else (
    echo.
    echo [X] Failed to start service.
    echo     Check logs\supervisor_boot.log or logs\error.log for details.
    echo.
    pause
    exit /b 1
)
