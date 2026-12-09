@echo off
chcp 65001 >nul 2>&1
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set PYTHONUNBUFFERED=1
setlocal enabledelayedexpansion

set "SCRIPT_DIR=%~dp0"
cd /d "%SCRIPT_DIR%"
title Kestrel Instagram Operations Suite

echo ==================================================================
echo   KESTREL INSTAGRAM SUITE - ONE-CLICK SETUP AND LAUNCH
echo ==================================================================
echo Folder: %SCRIPT_DIR%
echo.

call "%SCRIPT_DIR%install-instagram.bat" --no-pause
if !errorlevel! neq 0 (
    echo.
    echo [ERROR] Setup failed with exit code !errorlevel!.
    pause
    exit /b !errorlevel!
)

echo.
call "%SCRIPT_DIR%start-instagram.bat"
exit /b !errorlevel!
